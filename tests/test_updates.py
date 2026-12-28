import hashlib
import json
import os
import tempfile
import unittest
from unittest import mock

import CalculanatorOS as os_shell


class UpdateTests(unittest.TestCase):
    def _release_manifest(self):
        sources = {
            "CalculanatorOS.py": 'VERSION = "0.8.0 BETA"\nBUILD = "2026.11.28"\n',
            "CalculanatorOS_Desktop.py": "# desktop component\n",
            "host_services.py": "# host component\n",
            "workspace_files.py": "# files component\n",
        }
        files = []
        assets = {}
        for name, source in sources.items():
            payload = source.encode("utf-8")
            url = "https://updates.example/" + name
            assets[url] = payload
            files.append({"name": name, "url": url,
                          "sha256": hashlib.sha256(payload).hexdigest(), "size": len(payload)})
        main = next(item for item in files if item["name"] == "CalculanatorOS.py")
        manifest = {
            "platform": "desktop", "version": "0.8.0 BETA", "build": "2026.11.28",
            "url": main["url"], "sha256": main["sha256"], "size": main["size"], "files": files,
        }
        return manifest, assets

    def test_manifest_requires_and_validates_the_whole_package(self):
        manifest, _assets = self._release_manifest()
        payload = json.dumps(manifest).encode("utf-8")
        with mock.patch.object(os_shell, "_read_https_url", return_value=payload):
            release = os_shell.fetch_update_manifest("https://updates.example/manifest.json")
        self.assertEqual({item["name"] for item in release["files"]}, os_shell.UPDATE_COMPONENT_NAMES)

    def test_all_components_are_downloaded_and_verified_before_install(self):
        manifest, assets = self._release_manifest()
        manifest_payload = json.dumps(manifest).encode("utf-8")
        def read_asset(url, _limit, _description):
            return manifest_payload if url.endswith("manifest.json") else assets[url]
        with mock.patch.object(os_shell, "_read_https_url", side_effect=read_asset):
            release = os_shell.fetch_update_manifest("https://updates.example/manifest.json")
            payloads = os_shell.download_verified_update_files(release)
        self.assertEqual(set(payloads), os_shell.UPDATE_COMPONENT_NAMES)

    def test_install_keeps_backups_and_can_detect_modified_components(self):
        _manifest, assets = self._release_manifest()
        payloads = {name: assets["https://updates.example/" + name]
                    for name in os_shell.UPDATE_COMPONENT_NAMES}
        with tempfile.TemporaryDirectory() as folder:
            data_folder = os.path.join(folder, "CalculanatorOS_Files")
            os.makedirs(data_folder)
            for name in payloads:
                with open(os.path.join(folder, name), "w", encoding="utf-8") as file:
                    file.write("old file\n")
            with mock.patch.object(os_shell, "BASE_DIR", folder), mock.patch.object(os_shell, "FILES_DIR", data_folder):
                backups = os_shell.install_verified_update_files(payloads)
                self.assertEqual(set(backups), set(payloads))
                release = {"files": []}
                for name, payload in payloads.items():
                    release["files"].append({"name": name, "sha256": hashlib.sha256(payload).hexdigest()})
                self.assertEqual(os_shell.update_components_need_repair(release), [])
                with open(os.path.join(folder, "host_services.py"), "a", encoding="utf-8") as file:
                    file.write("changed\n")
                self.assertIn("host_services.py", os_shell.update_components_need_repair(release))
                for backup in backups.values():
                    with open(backup, "r", encoding="utf-8") as file:
                        self.assertEqual(file.read(), "old file\n")

    def test_legacy_manifest_remains_supported_for_first_step_upgrades(self):
        source = b'VERSION = "0.8.0 BETA"\nBUILD = "2026.11.28"\n'
        manifest = {
            "platform": "desktop", "version": "0.8.0 BETA", "build": "2026.11.28",
            "url": "https://updates.example/CalculanatorOS.py",
            "sha256": hashlib.sha256(source).hexdigest(), "size": len(source),
        }
        encoded = json.dumps(manifest).encode("utf-8")
        def read_asset(url, _limit, _description):
            return encoded if url.endswith("manifest.json") else source
        with mock.patch.object(os_shell, "_read_https_url", side_effect=read_asset):
            release = os_shell.fetch_update_manifest("https://updates.example/manifest.json")
            payloads = os_shell.download_verified_update_files(release)
        self.assertEqual(set(payloads), {"CalculanatorOS.py"})


if __name__ == "__main__":
    unittest.main()
