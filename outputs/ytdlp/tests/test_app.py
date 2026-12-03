import json
import os
import queue
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import (
    EXTENSION_PROFILE_BY_KEY,
    FOUR_K_LOSSLESS_PROFILE,
    FRAME_IO_ORIGINAL_PROFILE,
    PROFILES,
    DownloadWorker,
    acquire_agent_lock,
    already_downloaded_path,
    automatic_browser_session_enabled,
    authentication_required_output,
    browser_cookie_source,
    chromium_session_source,
    build_download_command,
    child_environment,
    consume_extension_requests,
    conversion_percent,
    describe_media_formats,
    drm_protected_output,
    ensure_chrome_native_host,
    ensure_native_host,
    extension_request_values,
    final_video_height,
    hide_visible_partials,
    is_web_url,
    is_youtube_url,
    is_retryable_output,
    last_used_browser_profile,
    quality_format_unavailable_output,
    queue_premiere_import,
    recover_orphaned_extension_statuses,
    wait_for_premiere_import,
    play_completion_sound,
    probe_media_formats,
    resume_legacy_partials,
    validation_timed_out,
    with_browser_cookies,
    without_minimum_video_height,
    write_extension_status,
)


class TubeSaveTests(unittest.TestCase):
    def test_conversion_destination_is_reported_as_conversion(self):
        events = queue.Queue()
        worker = DownloadWorker(["yt-dlp", "https://example.com/video"], events, {}, None)
        with patch("app.subprocess.Popen") as popen, patch("app.threading.Thread"):
            process = popen.return_value
            process.stdout = [
                "[download] Destination: video.webm",
                "[progress]100%|1MiB/s|00:00",
                '[Merger] Merging formats into "video.mkv"',
                "[VideoConvertor] Converting video from mkv to mp4; Destination: video.mp4",
                "[done]video.mp4",
            ]
            process.wait.return_value = 0
            worker._download_once()
        self.assertEqual(
            [value for event, value in list(events.queue) if event in {"phase", "conversion"}],
            [
                "Connexion au site vidéo…",
                "Flux sélectionnés · téléchargement…",
                "Assemblage audio et vidéo sans réencodage…",
                "Conversion de la vidéo en MP4…",
            ],
        )

    def test_4k_uses_only_2160p_and_a_distinct_lossless_mp4(self):
        url = "https://www.youtube.com/watch?v=example"
        command = build_download_command(
            ["ClipFlow", "--tubesave-yt-dlp"], url, Path("/tmp"),
            FOUR_K_LOSSLESS_PROFILE, Path("/ffmpeg"), None,
        )
        selector = command[command.index("--format") + 1]
        for alternative in selector.split("/"):
            self.assertIn("[height=2160]", alternative)
        self.assertIn("format_note*=original", selector.split("/")[0])
        self.assertEqual(command[command.index("--merge-output-format") + 1], "mkv")
        self.assertEqual(command[command.index("--recode-video") + 1], "mp4")
        self.assertEqual(command[command.index("--use-postprocessor") + 1], "ClipFlow4K")
        self.assertIn("ClipFlow4K+ffmpeg_o:-movflags -faststart", command)
        self.assertTrue(command[command.index("--output") + 1].endswith(" 4K sans perte.%(ext)s"))
        self.assertEqual(EXTENSION_PROFILE_BY_KEY["4k-mkv"], EXTENSION_PROFILE_BY_KEY["4k-lossless"])

    def test_mp4_copies_only_tracks_known_to_be_compatible(self):
        from clipflow_ffmpeg import lossless_track_options

        aac = "  Stream #0:1(fra): Audio: aac (LC), 48000 Hz"
        avc = "  Stream #0:0: Video: h264 (High), yuv420p(progressive), 3840x2160"
        hevc = "  Stream #0:0: Video: hevc (Main 10), yuv420p10le(tv), 3840x2160"
        self.assertEqual(lossless_track_options(f"{avc}\n{aac}"), ("-c:v", "copy", "-c:a", "copy"))
        self.assertEqual(lossless_track_options(f"{hevc}\n{aac}"), ("-c:v", "copy", "-tag:v", "hvc1", "-c:a", "copy"))

    def test_lossless_4k_rejects_tracks_requiring_a_lossy_fallback(self):
        from clipflow_ffmpeg import FFmpegPostProcessorError, LOSSLESS_H264, lossless_track_options

        video = "  Stream #0:0: Video: vp9 (Profile 0), yuv420p(tv, bt709), 3840x2160"
        aac = "\n  Stream #0:1(fra): Audio: aac (LC), 48000 Hz"
        self.assertEqual(lossless_track_options(video + aac), (*LOSSLESS_H264, "-c:a", "copy"))
        for unsupported in (
            video.replace("3840x2160", "1920x1080") + aac,
            video.replace("yuv420p", "yuv420p10le") + aac,
            video + aac.replace("aac", "opus"),
        ):
            with self.assertRaises(FFmpegPostProcessorError):
                lossless_track_options(unsupported)

    def test_4k_probe_rejects_lower_resolution_and_direct_mp4(self):
        url = "https://www.youtube.com/watch?v=example"
        for height, codec, extension, expected in (
            (2160, "vp9", "webm", True), (1080, "vp9", "webm", False), (2160, "avc1", "mp4", False),
        ):
            with self.subTest(height=height, codec=codec):
                info = {"id": "fixture", "title": "Fixture", "extractor": "youtube", "formats": [
                    {"format_id": "source", "url": "https://example.com/video",
                     "vcodec": codec, "acodec": "none", "height": height, "ext": extension},
                    {"format_id": "hd", "url": "https://example.com/hd",
                     "vcodec": "avc1", "acodec": "none", "height": 1080, "ext": "mp4"},
                    {"format_id": "audio", "url": "https://example.com/audio",
                     "vcodec": "none", "acodec": "aac", "ext": "m4a"},
                ]}
                formats = describe_media_formats(info, url, Path("/ffmpeg"))
                self.assertEqual(formats["standardHeight"], 2160 if codec == "avc1" else 1080)
                self.assertEqual(formats.get("mkvHeight"), 2160 if expected else None)
                if expected:
                    self.assertEqual(formats["hdHeight"], 1080)

    def test_youtube_format_probe_retries_with_the_authorized_browser_session(self):
        url = "https://www.youtube.com/watch?v=example"
        blocked = subprocess.CompletedProcess([], 1, "", "Sign in to confirm you’re not a bot")
        recovered = subprocess.CompletedProcess([], 0, '{"id":"example","live_status":"not_live"}', "")
        formats = {"standardHeight": 1080, "standardAvailable": True, "mkvHeight": 2160}
        with (patch("app.yt_dlp_prefix", return_value=["yt-dlp"]),
              patch("app.ffmpeg_executable", return_value=Path("/ffmpeg")),
              patch("app.automatic_browser_session_enabled", return_value=True),
              patch("app.subprocess.run", side_effect=[blocked, recovered]) as run,
              patch("app.describe_media_formats", return_value=formats)):
            self.assertEqual(probe_media_formats(url, browser="firefox"), {
                **formats, "stableVideo": True, "usedBrowserSession": True,
            })
        self.assertNotIn("--cookies-from-browser", run.call_args_list[0].args[0])
        self.assertEqual(run.call_args.args[0][-4:], ["--cookies-from-browser", "firefox", "--", url])

    def test_youtube_format_probe_reports_sign_in_when_browser_session_is_disabled(self):
        url = "https://www.youtube.com/watch?v=example"
        blocked = subprocess.CompletedProcess([], 1, "", "Sign in to confirm you're not a bot")
        with (patch("app.yt_dlp_prefix", return_value=["yt-dlp"]),
              patch("app.ffmpeg_executable", return_value=Path("/ffmpeg")),
              patch("app.automatic_browser_session_enabled", return_value=False),
              patch("app.subprocess.run", return_value=blocked) as run):
            self.assertEqual(
                probe_media_formats(url, browser="chrome", prefer_browser_session=True),
                {"probeState": "authentication-required"},
            )
        self.assertEqual(run.call_count, 1)

    def test_youtube_format_probe_can_start_with_a_recently_authorized_session(self):
        url = "https://www.youtube.com/watch?v=example"
        recovered = subprocess.CompletedProcess([], 0, '{"id":"example","live_status":"is_live"}', "")
        with (patch("app.yt_dlp_prefix", return_value=["yt-dlp"]),
              patch("app.ffmpeg_executable", return_value=Path("/ffmpeg")),
              patch("app.automatic_browser_session_enabled", return_value=True),
              patch("app.subprocess.run", return_value=recovered) as run,
              patch("app.describe_media_formats", return_value={"standardHeight": 1080})):
            formats = probe_media_formats(url, browser="firefox", prefer_browser_session=True)
        self.assertEqual(run.call_count, 1)
        self.assertIn("--cookies-from-browser", run.call_args.args[0])
        self.assertTrue(formats["usedBrowserSession"])
        self.assertFalse(formats["stableVideo"])

    def test_conversion_progress_reads_latest_ffmpeg_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "ffmpeg.txt"
            self.assertEqual(conversion_percent(report, 60), 0)
            report.write_text("out_time_us=10000000\nprogress=continue\nout_time_us=24000000\n")
            self.assertEqual(conversion_percent(report, 60), 40)
            report.write_text("out_time_us=60000000\nprogress=end\n")
            self.assertEqual(conversion_percent(report, 60), 99)

    def test_final_video_height_uses_the_file_and_ignores_album_art(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "video.mp4"
            output.touch()
            streams = (
                "  Stream #0:0[0x1]: Video: mjpeg, yuvj420p, 1080x1080 (attached pic)\n"
                "Output #0, null, to 'pipe:':\n"
                "  Stream #0:0: Video: h264 (High), yuv420p, 1280x720 [SAR 1:1 DAR 16:9]\n"
            )
            result = subprocess.CompletedProcess([], 0, "", streams)
            with patch("app.subprocess.run", return_value=result) as probe:
                self.assertEqual(final_video_height("/ffmpeg", output), 720)
                command = probe.call_args.args[0]
                self.assertEqual(command[command.index("-i") + 1], str(output))
                self.assertEqual(command[command.index("-map") + 1], "0:V:0")
                probe.return_value = subprocess.CompletedProcess([], 1, "", streams.splitlines()[0])
                self.assertIsNone(final_video_height("/ffmpeg", output))

    def test_only_one_background_agent_can_hold_the_runtime_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            first = acquire_agent_lock(home)
            self.assertIsNotNone(first)
            self.assertIsNone(acquire_agent_lock(home))
            lock_path = home / "Library/Application Support/TubeSave/clipflow-agent.lock"
            self.assertEqual(lock_path.read_text(encoding="utf-8").strip(), str(os.getpid()))
            self.assertEqual(lock_path.stat().st_mode & 0o777, 0o600)
            first.close()
            replacement = acquire_agent_lock(home)
            self.assertIsNotNone(replacement)
            replacement.close()

    def test_distribution_is_a_background_only_user_agent(self):
        project = Path(__file__).resolve().parents[1]
        source = (project / "app.py").read_text(encoding="utf-8")
        spec = (project / "TubeSave.spec").read_text(encoding="utf-8")
        app_class = source.index("class TubeSaveApp(tk.Tk):")
        constructor_start = source.index("    def __init__(self) -> None:", app_class)
        constructor = source[constructor_start:source.index("    def _environment_status", constructor_start)]
        reopen = source[source.index("    def _show_window"):source.index("    def _build_ui", source.index("    def _show_window"))]
        extension_poll = source[source.index("    def _poll_extension_requests"):source.index("    def _cancel", source.index("    def _poll_extension_requests"))]
        self.assertIn('"LSUIElement": True', spec)
        self.assertIn("super().__init__(useTk=False)", constructor)
        self.assertNotIn("self._build_ui()", constructor)
        self.assertIn("TubeSaveApp().run_forever()", source)
        self.assertIn("cleanup_installed_duplicates", source)
        self.assertNotIn("deiconify", reopen)
        self.assertNotIn("deiconify", extension_poll)

    def test_completion_sound_uses_native_afplay_without_a_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            player = root / "afplay"
            sound = root / "Pop.aiff"
            player.touch()
            sound.touch()
            with patch("app.subprocess.Popen") as popen:
                self.assertTrue(play_completion_sound(player, (sound,)))
        popen.assert_called_once_with(
            [str(player), str(sound)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def test_extension_progress_status_is_atomic_and_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            write_extension_status("job-42", "running", 140, "Téléchargement", home)
            status = home / "Library/Application Support/TubeSave/Status/job-42.json"
            payload = json.loads(status.read_text(encoding="utf-8"))
        self.assertEqual(payload["state"], "running")
        self.assertEqual(payload["progress"], 100)
        self.assertEqual(payload["message"], "Téléchargement")

    def test_orphaned_statuses_are_recovered_without_losing_pending_jobs(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            inbox = home / "Library/Application Support/TubeSave/Inbox"
            inbox.mkdir(parents=True)
            (inbox / "pending.json").write_text("{}", encoding="utf-8")
            write_extension_status("orphan", "running", 63, "Téléchargement", home)
            write_extension_status("pending", "queued", 1, "En attente", home)
            write_extension_status("finished", "complete", 100, "Terminé", home)

            self.assertEqual(recover_orphaned_extension_statuses(home), 1)

            status_directory = home / "Library/Application Support/TubeSave/Status"
            orphan = json.loads((status_directory / "orphan.json").read_text(encoding="utf-8"))
            pending = json.loads((status_directory / "pending.json").read_text(encoding="utf-8"))
            finished = json.loads((status_directory / "finished.json").read_text(encoding="utf-8"))
        self.assertEqual(orphan["state"], "error")
        self.assertEqual(orphan["progress"], 63)
        self.assertIn("rétabli", orphan["message"])
        self.assertEqual(pending["state"], "queued")
        self.assertEqual(finished["state"], "complete")

    def test_youtube_url(self):
        self.assertTrue(is_youtube_url("https://youtu.be/abc"))
        self.assertFalse(is_youtube_url("https://example.com/abc"))

    def test_public_web_url_accepts_video_sites_and_refuses_local_targets(self):
        self.assertTrue(is_web_url("https://example.com/videos/watch?id=42"))
        self.assertTrue(is_web_url("http://media.example.org/movie.mp4"))
        self.assertFalse(is_web_url("http://localhost/video.mp4"))
        self.assertFalse(is_web_url("http://127.0.0.1/video.mp4"))
        self.assertFalse(is_web_url("http://192.168.1.20/video.mp4"))
        self.assertFalse(is_web_url("file:///tmp/video.mp4"))
        self.assertFalse(is_web_url("https://user:secret@example.com/video"))

    def test_compatible_profile_requires_h264_mp4_without_upper_resolution_limit(self):
        profile = PROFILES[0]
        with tempfile.TemporaryDirectory() as directory:
            command = build_download_command(
                ["python", "-m", "yt_dlp"],
                "https://youtu.be/abc",
                Path(directory),
                profile,
                Path("/tmp/ffmpeg"),
                Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            )
        self.assertIn("lang,res,br,fps", command)
        self.assertFalse(any("res:" in item for item in command))
        self.assertEqual(command[command.index("--merge-output-format") + 1], "mp4")
        self.assertNotIn("--remux-video", command)
        selector = command[command.index("--format") + 1]
        self.assertIn("ba[ext=m4a][format_note*=original]", selector)
        self.assertLess(selector.index("[format_note*=original]"), selector.index("+ba[ext=m4a][protocol^=http]"))
        self.assertIn("[ext=mp4]", selector)
        self.assertIn("[vcodec^=avc1]", selector)
        self.assertTrue(selector.startswith("bv[ext=mp4][vcodec^=avc1][height>=720][protocol^=http]"))

    def test_frame_io_original_uses_single_source_without_remuxing_or_encoding(self):
        url = "https://assets.frame.io/asset/film.mp4?Signature=example"
        command = build_download_command(
            ["python", "-m", "yt_dlp"], url, Path("/tmp/downloads"),
            FRAME_IO_ORIGINAL_PROFILE, Path("/tmp/ffmpeg"), None,
            "https://next.frame.io/project/project-id/view/asset-id", "Titre.mp4",
        )
        self.assertEqual(command[command.index("--format") + 1], "best")
        self.assertNotIn("--merge-output-format", command)
        self.assertNotIn("--recode-video", command)
        self.assertTrue(command[command.index("--output") + 1].startswith("Frame.io — Titre ["))
        self.assertEqual(command[-1], url)

    def test_youtube_audio_only_prefers_original_track_with_safe_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            command = build_download_command(
                ["python", "-m", "yt_dlp"],
                "https://www.youtube.com/watch?v=abc",
                Path(directory),
                PROFILES[1],
                Path("/tmp/ffmpeg"),
                None,
            )
        selector = command[command.index("--format") + 1]
        self.assertEqual(selector, "ba[format_note*=original]/ba/b")

    def test_default_is_unlimited_compatible_mp4(self):
        self.assertEqual(PROFILES[0].mode, "compatible")
        self.assertIsNone(PROFILES[0].max_height)

    def test_direct_webm_is_recoded_to_premiere_compatible_mp4(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://scrollprize.org/img/tutorials/pi-symbol3.webm?cache=1",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
            referer="https://scrollprize.org/tutorial3",
            title_hint="Vidéo 1",
        )
        self.assertEqual(command[command.index("--format") + 1], "bestvideo*+bestaudio/best")
        self.assertEqual(command[command.index("--recode-video") + 1], "mp4")
        postprocessor_args = command[command.index("--postprocessor-args") + 1]
        self.assertIn("-c:v libx264", postprocessor_args)
        self.assertIn("-pix_fmt yuv420p", postprocessor_args)
        self.assertIn("-c:a aac", postprocessor_args)
        self.assertNotIn("--merge-output-format", command)
        self.assertEqual(command[-1], "https://scrollprize.org/img/tutorials/pi-symbol3.webm?cache=1")

    def test_direct_mp4_uses_page_title_instead_of_cdn_identifier(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://customer.example-cdn.com/f87e97/downloads/default.mp4",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
            referer="https://www.hostinger.com/fr/vps",
            title_hint="Hébergement VPS | VPS KVM rapide",
        )

        output = command[command.index("--output") + 1]
        self.assertRegex(
            output,
            r"^hostinger\.com — Hébergement VPS \| VPS KVM rapide \[source-[0-9a-f]{8}\]\.%\(ext\)s$",
        )
        self.assertNotIn("customer.example-cdn.com", output)
        self.assertNotIn("f87e97", output)

    def test_default_prioritizes_max_h264_resolution_and_original_audio(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://youtu.be/abc",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        )
        self.assertIn("lang,res,br,fps", command)
        self.assertFalse(any("res:1080" in item for item in command))
        self.assertFalse(any("vcodec:h264" in item for item in command))
        self.assertFalse(any("hevc" in item.lower() for item in command))
        self.assertEqual(
            command[command.index("--extractor-args") + 1],
            "generic:impersonate",
        )
        self.assertEqual(command[command.index("--concurrent-fragments") + 1], "4")
        selector = command[command.index("--format") + 1]
        self.assertEqual(
            selector,
            "bv[ext=mp4][vcodec^=avc1][height>=720][protocol^=http]+ba[ext=m4a][format_note*=original][protocol^=http]/"
            "bv[ext=mp4][vcodec^=avc1][height>=720]+ba[ext=m4a][format_note*=original]/"
            "bv[ext=mp4][vcodec^=avc1][height>=720]+ba[ext=mp4][format_note*=original]/"
            "b[ext=mp4][vcodec^=avc1][height>=720][format_note*=original]/"
            "bv[ext=mp4][vcodec^=avc1][height>=720][protocol^=http]+ba[ext=m4a][protocol^=http]/"
            "b[ext=mp4][vcodec^=avc1][height>=720][protocol^=http]/"
            "bv[ext=mp4][vcodec^=avc1][height>=720]+ba[ext=m4a]/"
            "bv[ext=mp4][vcodec^=avc1][height>=720]+ba[ext=mp4]/"
            "b[ext=mp4][vcodec^=avc1][height>=720]/"
            "b[ext=mp4][height>=720][protocol^=http]/b[ext=mp4][height>=720]",
        )
        self.assertNotIn("height<=", selector)
        self.assertNotIn("bv*", selector)
        self.assertEqual(selector.rsplit("/", 1)[-1], "b[ext=mp4][height>=720]")
        self.assertEqual(command[command.index("--merge-output-format") + 1], "mp4")
        self.assertNotIn("--remux-video", command)

    def test_audio_profile_prioritizes_original_language(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://youtu.be/abc",
            Path("/tmp"),
            PROFILES[-1],
            Path("/tmp/ffmpeg"),
            None,
        )
        self.assertIn("lang,br", command)

    def test_command_is_isolated_and_filename_is_filesystem_safe(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://youtu.be/abc",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        )
        self.assertIn("--ignore-config", command)
        self.assertIn("--continue", command)
        self.assertIn("--no-quiet", command)
        output = command[command.index("--output") + 1]
        self.assertEqual(
            Path(output).name,
            "%(channel,uploader,creator,webpage_url_domain,extractor|Source).60B"
            " — %(title|Vidéo).150B [%(id)s].%(ext)s",
        )
        self.assertFalse(Path(output).is_absolute())

    def test_intermediary_files_use_a_hidden_folder_on_the_destination_drive(self):
        destination = Path("/Volumes/External/WatchTower")
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://youtu.be/abc",
            destination,
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
        )
        paths = [command[index + 1] for index, item in enumerate(command) if item == "--paths"]
        self.assertEqual(paths, [f"home:{destination}", "temp:.tubesave-incomplete"])

    def test_visible_resume_files_are_moved_to_hidden_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            fragments = [
                destination / "Video [abcdefghijk] 1080p.f312.mp4.part",
                destination / "Video [abcdefghijk] 1080p.f312.mp4.part-Frag4.part",
                destination / "Video [abcdefghijk] 1080p.f312.mp4.ytdl",
            ]
            unrelated = destination / "Other [zyxwvutsrqp] 1080p.mp4.part"
            for path in (*fragments, unrelated):
                path.write_text("partial", encoding="utf-8")

            moved = hide_visible_partials(destination, "https://youtu.be/abcdefghijk")

            self.assertEqual(moved, 3)
            for path in fragments:
                self.assertFalse(path.exists())
                self.assertTrue((destination / ".tubesave-incomplete" / path.name).is_file())
            self.assertTrue(unrelated.is_file())

    def test_video_and_audio_use_the_same_professional_identity(self):
        video = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://youtu.be/abc",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
        )
        audio = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://youtu.be/abc",
            Path("/tmp"),
            PROFILES[-1],
            Path("/tmp/ffmpeg"),
            None,
        )
        video_output = video[video.index("--output") + 1]
        audio_output = audio[audio.index("--output") + 1]
        self.assertEqual(video_output, audio_output)
        self.assertIn("%(channel,uploader,creator", video_output)
        self.assertIn(" — %(title|Vidéo).150B [%(id)s]", video_output)

    def test_network_waits_are_bounded(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://youtu.be/abc",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        )
        self.assertEqual(command[command.index("--socket-timeout") + 1], "30")
        self.assertEqual(command[command.index("--extractor-retries") + 1], "5")
        self.assertEqual(command[command.index("--retries") + 1], "10")
        self.assertEqual(command[command.index("--fragment-retries") + 1], "20")

    def test_child_output_is_unbuffered_for_live_error_detection(self):
        environment = child_environment(None)
        self.assertEqual(environment["PYTHONUNBUFFERED"], "1")

    def test_browser_is_optional_for_public_videos(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://youtu.be/abc",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
        )
        self.assertEqual(command[-1], "https://youtu.be/abc")

    def test_direct_media_can_receive_its_page_as_referer(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://cdn.example.com/video/master.m3u8",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
            "https://example.com/watch/42",
        )
        self.assertEqual(
            command[command.index("--referer") + 1],
            "https://example.com/watch/42",
        )
        self.assertEqual(command[-1], "https://cdn.example.com/video/master.m3u8")

    def test_generic_pages_use_bundled_browser_impersonation(self):
        command = build_download_command(
            ["yt-dlp"],
            "https://www.example.com/news/video.html",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
        )
        self.assertEqual(
            command[command.index("--extractor-args") + 1],
            "generic:impersonate",
        )
        self.assertIn("+ba[ext=mp4]", command[command.index("--format") + 1])

    def test_generic_format_failure_does_not_trigger_youtube_quality_retry(self):
        worker = DownloadWorker(
            ["yt-dlp", "--format", "best", "https://example.com/video"],
            queue.Queue(),
            {},
            None,
        )
        self.assertFalse(worker.youtube_hd_guard)

    def test_vimeo_manifest_uses_page_title_and_stable_identity(self):
        command = build_download_command(
            ["python", "-m", "yt_dlp"],
            "https://vod-adaptive-ak.vimeocdn.com/exp=1/master.m3u8?token=signed",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
            "https://vimeo.com/18264915?utm_source=chatgpt.com",
            "X-ray of the pocket watch from the wreck of The Swan | Vimeo",
        )
        output = command[command.index("--output") + 1]
        self.assertTrue(output.startswith("Vimeo — "))
        self.assertIn("X-ray of the pocket watch", output)
        self.assertIn("[vimeo-18264915-", output)
        self.assertNotIn("%(title)", output)
        self.assertNotIn("%(id)", output)

    def test_manifest_literal_percent_is_escaped_for_yt_dlp_template(self):
        command = build_download_command(
            ["yt-dlp"],
            "https://cdn.example.com/master.m3u8",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
            "https://example.com/watch/42",
            "Démo 100%",
        )
        output = command[command.index("--output") + 1]
        self.assertTrue(output.startswith("example.com — Démo 100%%"))

    def test_network_errors_are_retried(self):
        self.assertTrue(is_retryable_output("ERROR: Network is unreachable"))
        self.assertTrue(is_retryable_output("The read operation timed out"))
        self.assertFalse(is_retryable_output("Requested format is not available"))

    def test_youtube_low_quality_response_is_retried_then_relaxed(self):
        command = build_download_command(
            ["yt-dlp"],
            "https://www.youtube.com/watch?v=abcdefghijk",
            Path("/tmp"),
            PROFILES[0],
            Path("/tmp/ffmpeg"),
            None,
        )
        self.assertIn("[height>=720]", command[command.index("--format") + 1])
        relaxed = without_minimum_video_height(command)
        self.assertNotIn("[height>=720]", relaxed[relaxed.index("--format") + 1])
        self.assertTrue(quality_format_unavailable_output("ERROR: Requested format is not available"))

    def test_worker_retries_transient_sd_only_youtube_response(self):
        class QualityRecoveringWorker(DownloadWorker):
            def __init__(self):
                super().__init__(["yt-dlp", "--format", "best[height>=720]", "https://youtu.be/abc"], queue.Queue(), {}, None)
                self.results = iter(
                    [
                        (1, False, False, False, True),
                        (0, False, False, False, False),
                    ]
                )

            def _download_once(self):
                return next(self.results)

        worker = QualityRecoveringWorker()
        with patch("app.time.sleep"):
            worker._run()
        self.assertEqual(worker.events.get_nowait(), ("retry_quality", 1))
        self.assertEqual(worker.events.get_nowait(), ("finished", None))

    def test_worker_accepts_true_sd_source_after_bounded_hd_checks(self):
        class SdOnlyWorker(DownloadWorker):
            def __init__(self):
                super().__init__(["yt-dlp", "--format", "best[height>=720]", "https://youtu.be/abc"], queue.Queue(), {}, None)
                self.results = iter(
                    [
                        (1, False, False, False, True),
                        (1, False, False, False, True),
                        (1, False, False, False, True),
                        (0, False, False, False, False),
                    ]
                )

            def _download_once(self):
                return next(self.results)

        worker = SdOnlyWorker()
        with patch("app.time.sleep"):
            worker._run()
        self.assertEqual(worker.events.get_nowait(), ("retry_quality", 1))
        self.assertEqual(worker.events.get_nowait(), ("retry_quality", 2))
        self.assertEqual(worker.events.get_nowait(), ("quality_fallback", None))
        self.assertEqual(worker.events.get_nowait(), ("finished", None))
        self.assertNotIn("[height>=720]", worker.command[worker.command.index("--format") + 1])

    def test_early_403_requests_browser_validation(self):
        line = "Got error: HTTP Error 403: Forbidden. Retrying fragment 1"
        self.assertTrue(authentication_required_output(line, download_started=False))
        self.assertFalse(authentication_required_output(line, download_started=True))
        self.assertTrue(authentication_required_output("Sign in to confirm you're not a bot"))

    def test_drm_diagnostic_is_recognized_without_matching_unrelated_text(self):
        self.assertTrue(drm_protected_output("ERROR: This video is DRM protected"))
        self.assertTrue(drm_protected_output("The stream is protected by DRM"))
        self.assertFalse(drm_protected_output("Copyright protected video"))

    def test_existing_download_path_is_recovered(self):
        with tempfile.TemporaryDirectory() as directory:
            existing = Path(directory) / "Une vidéo [abcdefghijk] 1080p.mp4"
            existing.write_bytes(b"video")
            line = f"[download] {existing} has already been downloaded"
            self.assertEqual(already_downloaded_path(line), existing)
            self.assertIsNone(already_downloaded_path("[download] 100%"))

    def test_worker_recovers_without_reopening_the_app(self):
        class RecoveringWorker(DownloadWorker):
            def __init__(self):
                super().__init__(["yt-dlp"], queue.Queue(), {}, None)
                self.results = iter(
                    [
                        (1, True, False, False, False),
                        (0, False, False, False, False),
                    ]
                )

            def _download_once(self):
                return next(self.results)

        worker = RecoveringWorker()
        with patch("app.time.sleep"):
            worker._run()
        self.assertEqual(worker.events.get_nowait(), ("retry", 1))
        self.assertEqual(worker.events.get_nowait(), ("finished", None))

    def test_cookie_retry_keeps_url_last(self):
        command = ["yt-dlp", "--format", "best", "https://youtu.be/abc"]
        retried = with_browser_cookies(command, "chrome")
        self.assertEqual(retried[-1], "https://youtu.be/abc")
        self.assertEqual(retried[-3:-1], ["--cookies-from-browser", "chrome"])

    def test_automatic_browser_session_requires_an_explicit_true_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            settings = home / "Library/Application Support/TubeSave/settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text(
                '{"use_browser_session_automatically": true}',
                encoding="utf-8",
            )
            self.assertTrue(automatic_browser_session_enabled(home))
            settings.write_text(
                '{"use_browser_session_automatically": "true"}',
                encoding="utf-8",
            )
            self.assertFalse(automatic_browser_session_enabled(home))

    def test_automatic_browser_session_defaults_to_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.assertFalse(automatic_browser_session_enabled(home))
            settings = home / "Library/Application Support/TubeSave/settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text("not json", encoding="utf-8")
            self.assertFalse(automatic_browser_session_enabled(home))

    def test_worker_automatically_retries_with_authorized_browser_session(self):
        class AuthorizedWorker(DownloadWorker):
            def __init__(self):
                super().__init__(
                    ["yt-dlp", "https://youtu.be/abc"],
                    queue.Queue(),
                    {},
                    "chrome:Default",
                    automatic_cookies=True,
                )
                self.results = iter(
                    [
                        (1, False, True, False, False),
                        (0, False, False, False, False),
                    ]
                )

            def _download_once(self):
                return next(self.results)

        worker = AuthorizedWorker()
        worker._run()
        self.assertEqual(
            worker.events.get_nowait(),
            ("retry_with_cookies", "chrome:Default"),
        )
        self.assertEqual(worker.events.get_nowait(), ("finished", None))
        self.assertEqual(worker.command[-1], "https://youtu.be/abc")
        self.assertEqual(
            worker.command[-3:-1],
            ["--cookies-from-browser", "chrome:Default"],
        )

    def test_cookie_source_matches_browser(self):
        chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        brave = Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser")
        self.assertEqual(browser_cookie_source(chrome), "chrome")
        self.assertEqual(browser_cookie_source(brave), "brave")

    def test_last_used_chrome_profile_is_targeted(self):
        chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = root / "Library/Application Support/Google/Chrome/Local State"
            state.parent.mkdir(parents=True)
            state.write_text('{"profile": {"last_used": "Profile 2"}}', encoding="utf-8")
            profile = last_used_browser_profile(chrome, root)
        self.assertEqual(profile, "Profile 2")
        self.assertEqual(browser_cookie_source(chrome, profile), "chrome:Profile 2")

    def test_chrome_cookie_source_prefers_the_saved_profile(self):
        chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            root = home / "Library/Application Support/Google/Chrome"
            (root / "Default").mkdir(parents=True)
            (root / "Local State").write_text(json.dumps({"profile": {
                "last_used": "Profile 1",
                "info_cache": {"Default": {"name": "Personal"}, "Profile 1": {"name": "Work"}},
            }}))
            self.assertEqual(chromium_session_source(chrome, home=home), "chrome:Default")
            (root / "Profile 1").mkdir()
            self.assertEqual(chromium_session_source(chrome, home=home), "chrome:Profile 1")
            self.assertEqual(chromium_session_source(chrome, "Default", home), "chrome:Default")
            self.assertEqual(chromium_session_source(chrome, "Profile 1", home), "chrome:Profile 1")
            self.assertIsNone(chromium_session_source(chrome, "../Elsewhere", home))

    def test_extension_request_sets_quality_and_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            url, folder, quality, referer, source_title, job_id, premiere_project, premiere_bridge, completion_sound, browser, profile = extension_request_values(
                {
                    "url": "https://cdn.example.com/video/master.m3u8",
                    "quality": "best",
                    "destination": str(destination),
                    "referer": "https://example.com/watch/42",
                    "sourceTitle": "  Ma   vidéo  ",
                    "jobId": "job-42",
                    "completionSound": False,
                }
            )
        self.assertEqual(url, "https://cdn.example.com/video/master.m3u8")
        self.assertEqual(folder, destination)
        self.assertEqual(quality, PROFILES[0].label)
        self.assertEqual(referer, "https://example.com/watch/42")
        self.assertEqual(source_title, "Ma vidéo")
        self.assertEqual(job_id, "job-42")
        self.assertIsNone(premiere_project)
        self.assertIsNone(premiere_bridge)
        self.assertFalse(completion_sound)
        self.assertEqual(browser, "chrome")
        self.assertIsNone(profile)

    def test_extension_inbox_is_consumed(self):
        with tempfile.TemporaryDirectory() as directory:
            inbox = Path(directory)
            destination = inbox / "Videos"
            destination.mkdir()
            request = inbox / "001.json"
            request.write_text(
                '{"url":"https://www.youtube.com/watch?v=abcdefghijk",'
                '"quality":"1080","destination":"' + str(destination) + '"}',
                encoding="utf-8",
            )
            jobs = consume_extension_requests(inbox)
            self.assertFalse(request.exists())
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0][2], PROFILES[0].label)
        self.assertIsNone(jobs[0][3])
        self.assertIsNone(jobs[0][4])
        self.assertIsNone(jobs[0][5])
        self.assertIsNone(jobs[0][6])
        self.assertIsNone(jobs[0][7])
        self.assertTrue(jobs[0][8])

    def test_busy_agent_leaves_later_extension_jobs_on_disk(self):
        with tempfile.TemporaryDirectory() as directory:
            inbox = Path(directory)
            destination = inbox / "Videos"
            destination.mkdir()
            for name, video_id in (("001.json", "abcdefghijk"), ("002.json", "lmnopqrstuv")):
                (inbox / name).write_text(
                    json.dumps(
                        {
                            "url": f"https://www.youtube.com/watch?v={video_id}",
                            "quality": "best",
                            "destination": str(destination),
                        }
                    ),
                    encoding="utf-8",
                )

            jobs = consume_extension_requests(inbox, limit=1)

            self.assertEqual(len(jobs), 1)
            self.assertFalse((inbox / "001.json").exists())
            self.assertTrue((inbox / "002.json").is_file())

    def test_premiere_import_is_queued_only_after_final_file_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            project = home / "Montage" / "Film.prproj"
            media = project.parent / "Médias ClipFlow" / "Plan.mp4"
            media.parent.mkdir(parents=True)
            project.write_text("project", encoding="utf-8")
            media.write_text("media", encoding="utf-8")
            result = queue_premiere_import(media, project, "job-42", home)
            request = home / "Library/Application Support/ClipFlow/Premiere/Imports/job-42.json"
            payload = json.loads(request.read_text(encoding="utf-8"))
        self.assertEqual(payload["mediaPath"], str(media.resolve()))
        self.assertEqual(payload["projectPath"], str(project.resolve()))
        self.assertEqual(result.name, "job-42.json")

    def test_premiere_timeout_keeps_the_completed_download_successful(self):
        events = queue.Queue()
        with patch("app.time.monotonic", side_effect=[0.0, 1.0]):
            wait_for_premiere_import(Path("/missing/result.json"), events, timeout_seconds=0.5)
        event, payload = events.get_nowait()
        self.assertEqual(event, "premiere_import")
        self.assertIsNone(payload[0])
        self.assertIn("Fichier téléchargé", payload[1])

    def test_premiere_response_created_after_missing_read_is_not_lost(self):
        events = queue.Queue()
        with tempfile.TemporaryDirectory() as directory:
            response = Path(directory) / "job.json"

            class AppearingResponse:
                def __init__(self):
                    self.read_attempts = 0

                def read_text(self, encoding="utf-8"):
                    self.read_attempts += 1
                    if self.read_attempts == 1:
                        response.write_text(
                            '{"state":"complete","message":"Média ajouté au projet Premiere Pro"}',
                            encoding=encoding,
                        )
                        raise FileNotFoundError
                    return response.read_text(encoding=encoding)

                def unlink(self):
                    response.unlink()

            with (
                patch("app.time.monotonic", side_effect=[0.0, 0.1, 0.2]),
                patch("app.time.sleep"),
            ):
                wait_for_premiere_import(AppearingResponse(), events, timeout_seconds=1.0)

            self.assertFalse(response.exists())
        event, payload = events.get_nowait()
        self.assertEqual(event, "premiere_import")
        self.assertTrue(payload[0])
        self.assertIn("ajouté", payload[1])

    def test_premiere_wait_is_bounded(self):
        import inspect

        timeout = inspect.signature(wait_for_premiere_import).parameters["timeout_seconds"].default
        self.assertLessEqual(timeout, 30.0)

    def test_native_host_manifest_is_registered(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            host = home / "native_host"
            host.write_text("#!/bin/zsh\n", encoding="utf-8")
            host.chmod(0o755)
            manifest = ensure_chrome_native_host(home, host)
            self.assertIsNotNone(manifest)
            data = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "fr.tubesave.chrome")
        self.assertEqual(data["path"], str(host.resolve()))
        self.assertEqual(
            data["allowed_origins"],
            ["chrome-extension://emfjpphkcgnjldilcnieaoppmfpfkhfg/"],
        )

    def test_firefox_native_host_only_allows_clipflow(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            host = home / "native_host"
            host.touch(mode=0o755)
            manifest = ensure_native_host("firefox", home, host)
            self.assertEqual(
                manifest.relative_to(home).as_posix(),
                "Library/Application Support/Mozilla/NativeMessagingHosts/fr.tubesave.chrome.json",
            )
            data = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(data["allowed_extensions"], ["clipflow@coraubanne"])
            self.assertNotIn("allowed_origins", data)

    def test_watchdog_only_limits_youtube_validation(self):
        self.assertTrue(validation_timed_out(100.0, False, 161.0))
        self.assertFalse(validation_timed_out(100.0, True, 1000.0))

    def test_legacy_partial_is_renamed_for_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            legacy = destination / "Une vidéo [abcdefghijk] 20260818-212203-439790.f137.mp4.part"
            legacy.write_bytes(b"partial-video")
            renamed = resume_legacy_partials(
                destination,
                "https://www.youtube.com/watch?v=abcdefghijk",
            )
            resumable = destination / "Une vidéo [abcdefghijk].f137.mp4.part"
            self.assertEqual(renamed, 1)
            self.assertFalse(legacy.exists())
            self.assertEqual(resumable.read_bytes(), b"partial-video")


if __name__ == "__main__":
    unittest.main()
