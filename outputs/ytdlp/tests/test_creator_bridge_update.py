import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path


@unittest.skipUnless(Path("/bin/zsh").is_file() and Path("/usr/bin/ditto").is_file(), "requires macOS")
class CreatorBridgeUpdateTests(unittest.TestCase):
    def test_checks_and_installs_once_across_both_companions(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            release_version = "1.2.0"
            archive = root / f"CreatorBridge-v{release_version}.zip"
            plugin_id = "fr.clipflow.premiere.bridge"
            manifest = {
                "id": plugin_id, "version": release_version,
                "host": {"app": "premierepro", "minVersion": "25.6.0"}, "main": "index.html",
            }
            plugin = root / "bundled-plugin"
            plugin.mkdir()
            (plugin / "manifest.json").write_text(json.dumps({**manifest, "version": "1.1.0"}))
            with zipfile.ZipFile(archive, "w") as package:
                package.writestr("manifest.json", json.dumps(manifest))
                for name in ("index.html", "index.js", "styles.css", "LICENSE"):
                    (plugin / name).write_text("test fixture")
                    package.write(plugin / name, name)
            metadata = root / "release.json"
            release = {
                "draft": False,
                "prerelease": False,
                "tag_name": f"v{release_version}",
                "assets": [{"name": archive.name, "digest": "sha256:" + "0" * 64}],
            }
            metadata.write_text(json.dumps(release))
            curl = root / "curl"
            curl.write_text(
                "#!/bin/zsh\n"
                "while [[ ${1:-} != -o ]]; do shift; done\n"
                f"if [[ ${3:-} == -w ]]; then /bin/cp '{metadata}' \"$2\"; print -n 200;\n"
                f"else /bin/cp '{archive}' \"$2\"; fi\n"
            )
            curl.chmod(0o700)
            premiere_running = root / "premiere-running"
            pgrep = root / "pgrep"
            pgrep.write_text(f"#!/bin/zsh\n[[ -f '{premiere_running}' ]]\n")
            pgrep.chmod(0o700)
            source = (project / "creator-bridge-update.sh").read_text()
            helper = root / "updater.sh"
            helper.write_text(source.replace("/usr/bin/curl", str(curl)).replace("/usr/bin/pgrep", str(pgrep)))
            other_helper = root / "other-updater.sh"
            shutil.copyfile(helper, other_helper)
            home = root / "home"
            install_root = home / "Library/Application Support/Adobe/UXP/Plugins/External"
            old_install = install_root / "fr.clipflow.premiere.bridge_1.1.0"
            shutil.copytree(plugin, old_install, ignore=shutil.ignore_patterns(".git*"))
            registry = install_root.parents[1] / "PluginsInfo/v1/premierepro.json"
            unrelated = {"pluginId": "example.other", "status": "disabled", "path": "other-plugin"}
            registered = {
                "pluginId": plugin_id, "path": f"$localPlugins/External/{old_install.name}",
                "versionString": "1.1.0", "hostMinVersion": "25.6.0",
                "status": "enabled", "name": "Creator Bridge", "type": "uxp",
            }
            registry.parent.mkdir(parents=True)
            registry.write_text(json.dumps({"plugins": [unrelated, registered]}))

            def invoke(script, mode, version=""):
                return subprocess.run(
                    ["/bin/zsh", str(script), mode, version, str(home)],
                    text=True, capture_output=True, timeout=15,
                )

            self.assertTrue(json.loads(invoke(helper, "check").stdout)["available"])
            self.assertNotEqual(invoke(helper, "install", release_version).returncode, 0)
            self.assertTrue(old_install.is_dir())
            self.assertEqual(json.loads(registry.read_text())["plugins"], [unrelated, registered])

            release["assets"][0]["digest"] = "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()
            metadata.write_text(json.dumps(release))
            blocked_registry = b'{"plugins":"unexpected registry format"}'
            registry.write_bytes(blocked_registry)
            self.assertNotEqual(invoke(helper, "install", release_version).returncode, 0)
            self.assertTrue(old_install.is_dir())
            self.assertEqual(registry.read_bytes(), blocked_registry)
            registry.write_text(json.dumps({"plugins": [unrelated, registered]}))
            # Start the race from clean disk state after checking the interrupted update.
            new_install = install_root / f"{plugin_id}_{release_version}"
            shutil.rmtree(new_install)
            premiere_running.touch()
            commands = [
                ["/bin/zsh", str(script), "install", release_version, str(home)]
                for script in (helper, other_helper)
            ]
            with subprocess.Popen(commands[0], text=True, stdout=subprocess.PIPE) as first:
                second = subprocess.run(commands[1], text=True, capture_output=True, check=True, timeout=15)
                output, _ = first.communicate(timeout=15)
                self.assertEqual(first.returncode, 0)
            self.assertEqual(sum(result["installed"] for result in map(json.loads, (output, second.stdout))), 1)
            current_registration = {
                **registered, "versionString": release_version,
                "path": f"$localPlugins/External/{new_install.name}",
            }
            self.assertEqual(json.loads(registry.read_text())["plugins"], [unrelated, current_registration])
            self.assertTrue(old_install.exists())
            premiere_running.unlink()
            # Repair the exact failure from an earlier updater. The new files
            # are already installed and Adobe still points to a missing path.
            shutil.rmtree(old_install)
            registry.write_text(json.dumps({"plugins": [unrelated, registered]}))
            repaired = invoke(other_helper, "check")
            self.assertEqual(repaired.returncode, 0, repaired.stderr)
            self.assertEqual(json.loads(registry.read_text())["plugins"], [unrelated, current_registration])
            shutil.copytree(plugin, old_install)
            self.assertEqual(invoke(other_helper, "repair").returncode, 0)
            self.assertFalse(old_install.exists())
            current = json.loads(invoke(other_helper, "check").stdout)
            self.assertEqual(current["currentVersion"], release_version)
            self.assertFalse(current["available"])
            bundled = invoke(other_helper, "install-local", str(plugin))
            self.assertEqual(bundled.returncode, 0, bundled.stderr)
            self.assertFalse(json.loads(bundled.stdout)["installed"])
            self.assertFalse(old_install.exists())
            registry.unlink()
            self.assertEqual(invoke(helper, "repair").returncode, 0)
            self.assertEqual(json.loads(registry.read_text())["plugins"], [current_registration])
