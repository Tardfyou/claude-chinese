from __future__ import annotations

import importlib.util
import json
import plistlib
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("language_pack_mac", ROOT / "LanguagePack.mac.py")
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Could not load LanguagePack.mac.py")
language_pack = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = language_pack
SPEC.loader.exec_module(language_pack)


class EntitlementTests(unittest.TestCase):
    def test_identity_entitlements_are_removed(self) -> None:
        source = {
            "com.apple.application-identifier": "Q6L2SF6YDW.com.anthropic.claudefordesktop",
            "com.apple.developer.team-identifier": "Q6L2SF6YDW",
            "keychain-access-groups": ["Q6L2SF6YDW.com.anthropic.claudefordesktop"],
            "com.apple.security.device.audio-input": True,
            "com.apple.security.device.camera": True,
            "com.apple.security.virtualization": True,
        }

        filtered = language_pack.ad_hoc_safe_entitlements(source)

        self.assertEqual(
            set(filtered),
            {
                "com.apple.security.device.audio-input",
                "com.apple.security.device.camera",
                "com.apple.security.virtualization",
            },
        )


class CompatibilityTests(unittest.TestCase):
    def test_reuses_renamed_key_but_rejects_changed_meaning(self) -> None:
        current = {"new-key": "Open this link?", "same-key": "Delete account"}
        snapshot = {"old-key": "Open this link!", "same-key": "Delete file"}
        translations = {"old-key": "打开此链接？", "same-key": "删除文件"}

        compatible, coverage = language_pack.build_compatible_translation(
            current,
            snapshot,
            translations,
        )

        self.assertEqual(compatible, {"new-key": "打开此链接？"})
        self.assertEqual(coverage.source_count, 2)
        self.assertEqual(coverage.translated_count, 1)

    def test_repository_catalog_coverage(self) -> None:
        desktop_source = language_pack.load_json(ROOT / "extracted-en-US/desktop-shell/en-US.json")
        desktop_translation = language_pack.load_json(ROOT / "translated-zh-CN/desktop-shell/zh-CN.json")
        desktop, desktop_coverage = language_pack.build_compatible_translation(
            desktop_source,
            desktop_source,
            desktop_translation,
        )
        frontend_source = language_pack.load_json(ROOT / "extracted-en-US/ion-dist/en-US.json")
        frontend_translation = language_pack.load_json(ROOT / "translated-zh-CN/ion-dist/zh-CN.json")
        frontend, frontend_coverage = language_pack.build_compatible_translation(
            frontend_source,
            frontend_source,
            frontend_translation,
        )

        self.assertEqual(len(desktop_source), 605)
        self.assertEqual(len(desktop), 605)
        self.assertEqual(desktop_coverage.translated_count, 605)
        self.assertEqual(len(frontend_source), 23738)
        self.assertEqual(len(frontend_translation), 15904)
        self.assertEqual(len(frontend), 15908)
        self.assertEqual(frontend_coverage.translated_count, 15908)


class FileCompatibilityTests(unittest.TestCase):
    def test_write_text_uses_python_39_compatible_api_and_lf(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            target = Path(temporary_dir) / "nested" / "sample.txt"
            language_pack.write_text(target, "第一行\n第二行\n")
            self.assertEqual(target.read_bytes(), "第一行\n第二行\n".encode("utf-8"))

    def test_install_marker_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            app_path = Path(temporary_dir) / "Claude.app"
            info_path = app_path / "Contents" / "Info.plist"
            info_path.parent.mkdir(parents=True)
            info_path.write_bytes(
                plistlib.dumps({"CFBundleShortVersionString": "1.2.3"}, fmt=plistlib.FMT_XML)
            )
            coverage = {
                "desktop-shell": language_pack.TranslationCoverage(10, 9, 8),
            }
            nested = {Path("Contents/Helpers/helper"): "TEAM123"}

            language_pack.write_install_marker(
                app_path,
                coverage=coverage,
                source_team_identifier="TEAM123",
                nested_team_identifiers=nested,
                entitlements={"com.apple.security.virtualization": True},
            )
            marker = language_pack.load_install_marker(app_path)

            self.assertEqual(marker["claude_version"], "1.2.3")
            self.assertEqual(marker["nested_team_identifiers"], {"Contents/Helpers/helper": "TEAM123"})
            self.assertEqual(marker["coverage"]["desktop-shell"]["translated"], 9)

    def test_command_wrappers_are_executable(self) -> None:
        for name in ("安装中文语言包.command", "卸载中文语言包.command", "检查中文语言包.command"):
            mode = (ROOT / name).stat().st_mode
            self.assertTrue(mode & stat.S_IXUSR, name)


class BackupTests(unittest.TestCase):
    def test_managed_backup_takes_priority(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            app_path = base / "Applications" / "Claude.app"
            app_path.parent.mkdir()
            legacy = app_path.parent / "Claude.backup-before-zh-CN-20260829-100000.app"
            legacy.mkdir()
            user_home = base / "user"
            managed = language_pack.managed_backup_path(user_home)
            managed.mkdir(parents=True)

            self.assertEqual(language_pack.find_latest_backup(app_path, user_home), managed)

    def test_latest_legacy_backup_uses_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            app_path = Path(temporary_dir) / "Claude.app"
            older = app_path.parent / "Claude.backup-before-zh-CN-20260828-235959.app"
            newer = app_path.parent / "Claude.backup-before-zh-CN-20260829-000001.app"
            older.mkdir()
            newer.mkdir()

            self.assertEqual(language_pack.find_latest_backup(app_path, None), newer)


class TranslationIntegrityTests(unittest.TestCase):
    PLACEHOLDER_RE = re.compile(r"\{([a-z_][A-Za-z0-9_]*)(?=[},])|\$(\d+)")

    def test_manual_translations_preserve_placeholder_names(self) -> None:
        manual_path = ROOT / "translated-zh-CN/desktop-shell/manual-translations.json"
        manual = json.loads(manual_path.read_text(encoding="utf-8"))
        self.assertEqual(len(manual), 177)
        for source, translated in manual.items():
            source_placeholders = {left or right for left, right in self.PLACEHOLDER_RE.findall(source)}
            translated_placeholders = {left or right for left, right in self.PLACEHOLDER_RE.findall(translated)}
            self.assertEqual(source_placeholders, translated_placeholders, source)


if __name__ == "__main__":
    unittest.main()
