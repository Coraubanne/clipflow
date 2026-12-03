import io
import json
import os
import struct
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from native_host import (
    active_premiere_project,
    handle_message,
    is_public_web_url,
    is_supported_video_request_url,
    launch_app_for_job,
    read_message,
    resolve_destination,
    validated_download_job,
    write_message,
)


class NativeHostTests(unittest.TestCase):
    def test_chrome_profiles_share_the_queue_without_sharing_job_controls(self):
        from app import extension_inbox

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("pathlib.Path.home", return_value=Path(directory)),
            patch("native_host.launch_app_for_job"),
        ):
            clients = ["1" * 32, "2" * 32]
            scopes = [{ "clientId": client } for client in clients]
            requests = [
                {**scope, "action": "download", "url": "https://example.org/shared.mp4",
                 "chromeProfile": profile, "destination": "downloads"}
                for scope, profile in zip(scopes, ["Default", "Profile 1"])
            ]
            with ThreadPoolExecutor(max_workers=2) as executor:
                jobs = [result["jobId"] for result in executor.map(handle_message, requests)]
            self.assertNotEqual(*jobs)
            self.assertEqual({path.stem for path in extension_inbox().glob("*.json")}, set(jobs))
            for index, job in enumerate(jobs):
                payload = json.loads((extension_inbox() / f"{job}.json").read_bytes())
                self.assertEqual(payload["chromeProfile"], requests[index]["chromeProfile"])
                request = {**scopes[index], "action": "status", "jobId": job}
                self.assertEqual(handle_message(request)["state"], "queued")
                with self.assertRaisesRegex(ValueError, "autre profil"):
                    handle_message({**request, **scopes[1 - index]})
                with self.assertRaisesRegex(ValueError, "autre profil"):
                    handle_message({**request, **scopes[1 - index], "action": "cancel"})
            self.assertTrue(handle_message({**scopes[0], "action": "cancel", "jobId": jobs[0]})["requested"])

    @patch("native_host.subprocess.run")
    def test_chrome_profiles_keep_separate_creator_bridge_preferences(self, run):
        run.return_value.stdout = '{"ok":true,"available":true}'
        with tempfile.TemporaryDirectory() as directory, patch("native_host.inbox_directory", return_value=Path(directory) / "inbox"):
            first = {"clientId": "1" * 32}
            second = {"clientId": "2" * 32}
            handle_message({**first, "action": "sync_bridge_destination", "destination": "premiere"})
            handle_message({**second, "action": "sync_bridge_destination", "destination": "downloads"})
            self.assertFalse(handle_message({**second, "action": "check_bridge_update"})["available"])
            self.assertTrue(handle_message({**first, "action": "check_bridge_update"})["available"])
            self.assertTrue(Path(run.call_args.args[0][-1]).name.endswith(f'{first["clientId"]}.json'))
            run.assert_called_once()

    def test_cancel_request_can_target_a_queued_job_but_not_a_premiere_import(self):
        from app import cancel_request_path, write_extension_status

        with tempfile.TemporaryDirectory() as directory, patch("pathlib.Path.home", return_value=Path(directory)):
            write_extension_status("queued", "queued", 1, "Préparation…")
            write_extension_status("import", "running", 99, "Import Premiere", phase="import")
            self.assertTrue(handle_message({"action": "cancel", "jobId": "queued"})["requested"])
            self.assertTrue(cancel_request_path("queued").is_file())
            self.assertFalse(handle_message({"action": "cancel", "jobId": "import"})["requested"])
            self.assertFalse(cancel_request_path("import").exists())
            with self.assertRaises(ValueError):
                handle_message({"action": "cancel", "jobId": "../queued"})

    def test_agent_removes_only_the_cancelled_queued_request(self):
        from types import SimpleNamespace
        from app import TubeSaveApp, extension_inbox, write_extension_status

        with tempfile.TemporaryDirectory() as directory, patch("pathlib.Path.home", return_value=Path(directory)):
            inbox = extension_inbox()
            inbox.mkdir(parents=True)
            for job in ("queued", "other"):
                (inbox / f"{job}.json").write_text("{}")
                write_extension_status(job, "queued", 1, "Préparation…")
            handle_message({"action": "cancel", "jobId": "queued"})
            active = SimpleNamespace(worker=object(), active_job_id="running", extension_inbox=inbox,
                                     after=lambda *_: None, _poll_extension_requests=lambda: None)
            TubeSaveApp._poll_extension_requests(active)
            self.assertEqual(handle_message({"action": "status", "jobId": "queued"})["state"], "cancelled")
            self.assertEqual(handle_message({"action": "status", "jobId": "other"})["state"], "queued")
            self.assertTrue((inbox / "other.json").is_file())

    def test_agent_downloads_in_order_and_skips_a_cancelled_video(self):
        from app import TubeSaveApp

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("pathlib.Path.home", return_value=Path(directory)),
            patch("native_host.launch_app_for_job"),
            patch("app.ensure_chrome_native_host"),
            patch("app.ensure_native_host"),
            patch("app.yt_dlp_prefix", return_value=["yt-dlp"]),
            patch("app.ca_bundle", return_value="cert.pem"),
            patch("app.ffmpeg_executable", return_value=Path("/usr/bin/ffmpeg")),
            patch("app.chromium_browser", return_value=None),
            patch("app.DownloadWorker") as worker,
        ):
            (Path(directory) / "Downloads").mkdir()
            agent = TubeSaveApp()
            agent.log_file = Path(directory) / "download.log"
            agent.after = lambda delay, callback: callback() if delay == 120 else None
            urls = [f"https://example.org/{number}.mp4" for number in range(3)]
            jobs = [
                handle_message({
                    "action": "download", "url": url, "quality": "best",
                    "destination": "downloads", "completionSound": False,
                })["jobId"]
                for url in urls
            ]

            def state(job):
                return handle_message({"action": "status", "jobId": job})["state"]

            agent._poll_extension_requests()
            self.assertEqual(list(map(state, jobs)), ["running", "queued", "queued"])
            handle_message({"action": "cancel", "jobId": jobs[1]})
            agent._poll_extension_requests()
            self.assertEqual(list(map(state, jobs)), ["running", "cancelled", "queued"])
            worker.return_value.cancel.assert_not_called()
            agent._event("finished", 720)
            agent._poll_extension_requests()
            self.assertEqual(list(map(state, jobs)), ["complete", "cancelled", "running"])
            self.assertEqual(handle_message({"action": "status", "jobId": jobs[0]})["actualHeight"], 720)
            self.assertEqual([call.args[0][-1] for call in worker.call_args_list], [urls[0], urls[2]])

    def test_validated_job_uses_selected_quality_and_downloads(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            job = validated_download_job(
                {
                    "url": "https://www.youtube.com/watch?v=abcdefghijk",
                    "quality": "best",
                    "destination": "downloads",
                    "completionSound": False,
                },
                home,
            )
        self.assertEqual(job["quality"], "best")
        self.assertEqual(job["destination"], str(home.resolve() / "Downloads"))
        self.assertFalse(job["completionSound"])

    def test_youtube_job_keeps_the_automatic_chrome_profile_chosen_before_queueing(self):
        from app import chromium_session_source

        chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        request = {"url": "https://www.youtube.com/watch?v=abcdefghijk", "destination": "downloads"}
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("app.chromium_browser", return_value=chrome),
            patch("app.automatic_browser_session_enabled", return_value=True),
        ):
            home = Path(directory)
            root = home / "Library/Application Support/Google/Chrome"
            (root / "Default").mkdir(parents=True)
            (root / "Profile 1").mkdir()
            state = root / "Local State"
            state.write_text('{"profile": {"last_used": "Profile 1"}}')
            job = validated_download_job(request, home)
            self.assertEqual(job["chromeProfile"], "Profile 1")
            state.write_text('{"profile": {"last_used": "Default"}}')
            self.assertEqual(chromium_session_source(chrome, job["chromeProfile"], home), "chrome:Profile 1")
            self.assertEqual(validated_download_job(request, home)["chromeProfile"], "Default")
            self.assertEqual(
                validated_download_job({**request, "chromeProfile": "Profile 1"}, home)["chromeProfile"],
                "Profile 1",
            )

    def test_original_profile_restricts_frame_io_source_and_referer(self):
        message = {
            "url": "https://assets.frame.io/video.mp4?Signature=example",
            "referer": "https://next.frame.io/project/project-id/view/asset-id",
            "quality": "original",
            "destination": "downloads",
        }
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.assertEqual(validated_download_job(message, home)["quality"], "original")
            with self.assertRaises(ValueError):
                validated_download_job({**message, "url": "https://example.org/movie.mp4"}, home)
            with self.assertRaises(ValueError):
                validated_download_job({**message, "referer": "https://example.org/"}, home)

    def test_generic_video_url_and_referer_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            job = validated_download_job(
                {
                    "url": "https://cdn.example.com/movie/master.m3u8",
                    "referer": "https://example.com/watch/42",
                    "sourceTitle": "  Film   de démonstration  ",
                    "browser": "firefox",
                    "quality": "best",
                    "destination": "downloads",
                },
                Path(directory),
            )
        self.assertEqual(job["url"], "https://cdn.example.com/movie/master.m3u8")
        self.assertEqual(job["referer"], "https://example.com/watch/42")
        self.assertEqual(job["sourceTitle"], "Film de démonstration")
        self.assertEqual(job["browser"], "firefox")

    def test_custom_destination_must_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            selected = Path(directory)
            destination = resolve_destination(
                {
                    "destination": "custom",
                    "destinationPath": str(selected),
                }
            )
        self.assertEqual(destination, selected.resolve())

    def test_premiere_destination_uses_saved_active_project(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            project = home / "Montage" / "Film.prproj"
            project.parent.mkdir()
            project.write_text("project", encoding="utf-8")
            state = home / "Library/Application Support/ClipFlow/Premiere/active-project.json"
            state.parent.mkdir(parents=True)
            state.write_text(
                json.dumps({"projectPath": str(project), "updatedAt": int(time.time() * 1000)}),
                encoding="utf-8",
            )
            job = validated_download_job(
                {
                    "url": "https://www.youtube.com/watch?v=abcdefghijk",
                    "quality": "best",
                    "destination": "premiere",
                },
                home,
            )
        self.assertEqual(job["destination"], str((project.parent / "Médias ClipFlow").resolve()))
        self.assertEqual(job["premiereProjectPath"], str(project.resolve()))
        self.assertEqual(job["premiereBridgePath"], str(state.parent.resolve()))

    def test_premiere_prefers_adobe_plugin_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            project = home / "Montage" / "Film.prproj"
            project.parent.mkdir()
            project.write_text("project", encoding="utf-8")
            bridge = home / (
                "Library/Application Support/Adobe/UXP/PluginsStorage/PPRO/26/External/"
                "fr.clipflow.premiere.bridge/PluginData"
            )
            bridge.mkdir(parents=True)
            (bridge / "active-project.json").write_text(
                json.dumps({"projectPath": str(project), "updatedAt": int(time.time() * 1000)}),
                encoding="utf-8",
            )
            job = validated_download_job(
                {
                    "url": "https://www.youtube.com/watch?v=abcdefghijk",
                    "quality": "best",
                    "destination": "premiere",
                },
                home,
            )
        self.assertEqual(job["premiereBridgePath"], str(bridge.resolve()))

    def test_stale_premiere_bridge_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            state = home / "Library/Application Support/ClipFlow/Premiere/active-project.json"
            state.parent.mkdir(parents=True)
            state.write_text(
                json.dumps({"projectPath": str(home / "Film.prproj"), "updatedAt": 1_000}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "ne répond pas"):
                active_premiere_project(home, now=30)

    def test_legacy_video_quality_is_upgraded_to_best(self):
        with tempfile.TemporaryDirectory() as directory:
            job = validated_download_job(
                {
                    "url": "https://www.youtube.com/watch?v=abcdefghijk",
                    "quality": "480",
                    "destination": "downloads",
                },
                Path(directory),
            )
        self.assertEqual(job["quality"], "best")

    def test_local_and_non_web_urls_are_refused(self):
        self.assertFalse(is_public_web_url("http://127.0.0.1/video.mp4"))
        self.assertFalse(is_public_web_url("http://192.168.0.8/video.mp4"))
        with self.assertRaises(ValueError):
            validated_download_job(
                {
                    "url": "file:///tmp/video.mp4",
                    "quality": "1080",
                    "destination": "downloads",
                }
            )

    def test_youtube_navigation_pages_are_refused(self):
        self.assertFalse(is_supported_video_request_url("https://www.youtube.com/results?search_query=test"))
        self.assertFalse(is_supported_video_request_url("https://www.youtube.com/@openai"))
        self.assertTrue(is_supported_video_request_url("https://www.youtube.com/watch?v=abcdefghijk"))
        self.assertTrue(is_supported_video_request_url("https://youtu.be/abcdefghijk"))

    def test_native_message_round_trip(self):
        output = io.BytesIO()
        write_message({"ok": True, "label": "Vidéos"}, output)
        output.seek(0)
        self.assertEqual(read_message(output), {"ok": True, "label": "Vidéos"})
        output.seek(0)
        size = struct.unpack("@I", output.read(4))[0]
        self.assertEqual(json.loads(output.read(size)), {"ok": True, "label": "Vidéos"})

    @patch("native_host.subprocess.run")
    def test_bridge_updates_require_premiere_for_the_requesting_browser(self, run):
        run.return_value.stdout = '{"ok": true, "available": true}'
        with tempfile.TemporaryDirectory() as directory:
            with patch("native_host.inbox_directory", return_value=Path(directory) / "inbox"):
                check = {"action": "check_bridge_update", "browser": "firefox"}
                self.assertFalse(handle_message(check)["available"])
                handle_message({"action": "sync_bridge_destination", "browser": "chrome", "destination": "premiere"})
                self.assertFalse(handle_message(check)["available"])
                run.assert_not_called()
                handle_message({"action": "sync_bridge_destination", "browser": "firefox", "destination": "premiere"})
                self.assertTrue(handle_message(check)["available"])
                self.assertEqual(Path(run.call_args.args[0][-1]).name, "bridge-destination-firefox.json")
                handle_message({"action": "sync_bridge_destination", "browser": "firefox", "destination": "downloads"})
                self.assertFalse(handle_message({**check, "action": "install_bridge_update"})["available"])
                run.assert_called_once()

    @patch("native_host.subprocess.run")
    def test_waiting_download_is_acknowledged_by_the_running_agent(self, run):
        from app import AGENT_LOCK_NAME

        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            inbox = runtime / "Inbox"
            inbox.mkdir()
            job = inbox / "queued.json"
            job.write_text("{}", encoding="utf-8")
            heartbeat = runtime / AGENT_LOCK_NAME
            heartbeat.touch()
            os.utime(heartbeat, ns=(1, 1))

            def poll(*_args, **_kwargs):
                heartbeat.touch()
                run.return_value.returncode = 0
                return run.return_value

            run.side_effect = poll
            launch_app_for_job(job, Path("/Applications/ClipFlow.app"), wait_seconds=0)
            self.assertTrue(job.is_file())
            run.assert_called_once()

    @patch("native_host.subprocess.run")
    def test_stale_app_is_recovered_with_a_fresh_instance(self, run):
        run.return_value.returncode = 0
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory) / "pending.json"
            job.write_text("{}", encoding="utf-8")
            launch_app_for_job(job, Path("/Applications/ClipFlow.app"), wait_seconds=0)

        self.assertEqual(run.call_count, 2)
        self.assertEqual(
            run.call_args_list[0].args[0],
            [
                "/usr/bin/open", "-g", "-j", "/Applications/ClipFlow.app",
                "--args", "--tubesave-background",
            ],
        )
        self.assertEqual(
            run.call_args_list[1].args[0],
            [
                "/usr/bin/open", "-g", "-j", "-n", "/Applications/ClipFlow.app",
                "--args", "--tubesave-background",
            ],
        )


if __name__ == "__main__":
    unittest.main()
