#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any


APP_DEFAULT = Path("/Applications/Claude.app")
LANG_CODE = "zh-CN"
LANG_FALLBACK = "en-US"
PROJECT_NAME = "claude-chinese"
PROJECT_VERSION = "1.0.0"
PROJECT_URL = "https://github.com/Tardfyou/claude-chinese"

ROOT = Path(__file__).resolve().parent
TRANSLATED_ROOT = ROOT / "translated-zh-CN"
EXTRACTED_ROOT = ROOT / "extracted-en-US"
TEMPLATE_ROOT = ROOT / "translation-template"

FRONTEND_TRANSLATION = TRANSLATED_ROOT / "ion-dist" / "zh-CN.json"
FRONTEND_OVERRIDES_TRANSLATION = TRANSLATED_ROOT / "ion-dist" / "zh-CN.overrides.json"
DESKTOP_TRANSLATION = TRANSLATED_ROOT / "desktop-shell" / "zh-CN.json"
STATSIG_TRANSLATION = TRANSLATED_ROOT / "statsig" / "zh-CN.json"
MACOS_TRANSLATION = TRANSLATED_ROOT / "macos" / "Localizable.strings"

CONTENTS_REL = Path("Contents")
RESOURCES_REL = CONTENTS_REL / "Resources"
FRONTEND_I18N_REL = RESOURCES_REL / "ion-dist" / "i18n"
FRONTEND_ASSETS_REL = RESOURCES_REL / "ion-dist" / "assets" / "v1"
STATSIG_REL = FRONTEND_I18N_REL / "statsig"

CONFIG_REL = Path("Library") / "Application Support" / "Claude" / "config.json"
MANAGED_BACKUP_REL = Path("Library") / "Application Support" / PROJECT_NAME / "backup" / "Claude.app"
INSTALL_MARKER_REL = RESOURCES_REL / "claude-chinese.json"
BACKUP_GLOB = "Claude.backup-before-zh-CN-*.app"
BACKUP_NAME_PREFIX = "Claude.backup-before-zh-CN-"

LOCALIZABLE_SOURCE_CANDIDATES = (
    RESOURCES_REL / "en.lproj" / "Localizable.strings",
    RESOURCES_REL / "Base.lproj" / "Localizable.strings",
    RESOURCES_REL / "en-US.lproj" / "Localizable.strings",
    RESOURCES_REL / "English.lproj" / "Localizable.strings",
)
LOCALIZABLE_TARGET_FOLDERS = ("zh-CN.lproj", "zh_CN.lproj")

LANG_WHITELIST_OLD = '["en-US","de-DE","fr-FR","ko-KR","ja-JP","es-419","es-ES","it-IT","hi-IN","pt-BR","id-ID"]'
LANG_WHITELIST_NEW = '["en-US","de-DE","fr-FR","ko-KR","ja-JP","es-419","es-ES","it-IT","hi-IN","pt-BR","id-ID","zh-CN"]'
LANG_WHITELIST_REGEX = re.compile(r'((?:\w+)=\["en-US"(?:,"[^"]+")+)\]')
BACKUP_TIMESTAMP_RE = re.compile(r"^Claude\.backup-before-zh-CN-(\d{8}-\d{6})(?:-\d+)?\.app$")
AD_HOC_SAFE_ENTITLEMENTS = frozenset(
    {
        "com.apple.security.automation.apple-events",
        "com.apple.security.cs.allow-jit",
        "com.apple.security.cs.allow-unsigned-executable-memory",
        "com.apple.security.cs.disable-executable-page-protection",
        "com.apple.security.cs.disable-library-validation",
        "com.apple.security.device.audio-input",
        "com.apple.security.device.bluetooth",
        "com.apple.security.device.camera",
        "com.apple.security.device.print",
        "com.apple.security.device.usb",
        "com.apple.security.personal-information.location",
        "com.apple.security.personal-information.photos-library",
        "com.apple.security.virtualization",
    }
)
REQUIRED_FEATURE_ENTITLEMENTS = frozenset(
    {
        "com.apple.security.device.audio-input",
        "com.apple.security.device.camera",
        "com.apple.security.virtualization",
    }
)

CRITICAL_NESTED_CODE = (
    Path("Contents/Helpers/app-cu-helper"),
    Path("Contents/Helpers/Claude iOS Sim.app"),
    Path("Contents/Resources/app.asar.unpacked/node_modules/@ant/claude-swift/build/Release/swift_addon.node"),
    Path("Contents/Resources/app.asar.unpacked/node_modules/@ant/claude-swift/build/Release/computer_use.node"),
)

HARDCODED_FRONTEND_REPLACEMENTS = {
    '"New task"': '"新建任务"',
    '"Projects"': '"项目"',
    '"Scheduled"': '"计划任务"',
    '"Customize"': '"个性化"',
    '"Drag to pin"': '"拖动以固定"',
    '"Drop here"': '"拖到这里"',
    '"Let go"': '"松手"',
    '"Recents"': '"最近使用"',
    '"View all"': '"查看全部"',
}


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        cmd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if check and result.returncode != 0:
        output = result.stdout.strip()
        detail = f"\n{output}" if output else ""
        raise SystemExit(f"Command failed ({' '.join(cmd)}):{detail}")
    return result


def print_step(title: str) -> None:
    print("")
    print(title)


def require_file(path: Path) -> None:
    if not path.is_file():
        raise SystemExit(f"Required file not found: {path}")


def require_directory(path: Path, *, label: str) -> None:
    if not path.is_dir():
        raise SystemExit(f"{label} not found: {path}")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def copy_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def load_entitlements(path: Path) -> dict[str, Any]:
    result = subprocess.run(
        ["codesign", "-d", "--entitlements", ":-", str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return {}
    try:
        data = plistlib.loads(result.stdout)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def ad_hoc_safe_entitlements(entitlements: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in entitlements.items() if key in AD_HOC_SAFE_ENTITLEMENTS}


@dataclass(frozen=True)
class TranslationCoverage:
    source_count: int
    translated_count: int
    chinese_count: int

    @property
    def percentage(self) -> float:
        if self.source_count == 0:
            return 0.0
        return self.translated_count / self.source_count * 100


def normalize_source_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = normalized.replace("…", "...").replace("’", "'")
    normalized = normalized.replace("“", '"').replace("”", '"')
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return re.sub(r"[\s.!?,:;\-–—…]+$", "", normalized)


def build_compatible_translation(
    current_source: dict[str, Any],
    source_snapshot: dict[str, Any],
    translations: dict[str, Any],
) -> tuple[dict[str, str], TranslationCoverage]:
    normalized_candidates: dict[str, set[str]] = {}
    for key, source in source_snapshot.items():
        translated = translations.get(key)
        if not isinstance(source, str) or not isinstance(translated, str):
            continue
        normalized_candidates.setdefault(normalize_source_text(source), set()).add(translated)

    compatible: dict[str, str] = {}
    for key, source in current_source.items():
        if not isinstance(source, str):
            continue

        translated = translations.get(key)
        snapshot_source = source_snapshot.get(key)
        if (
            isinstance(translated, str)
            and isinstance(snapshot_source, str)
            and normalize_source_text(snapshot_source) == normalize_source_text(source)
        ):
            compatible[key] = translated
            continue

        candidates = normalized_candidates.get(normalize_source_text(source), set())
        if len(candidates) == 1:
            compatible[key] = next(iter(candidates))

    chinese_count = sum(1 for value in compatible.values() if re.search(r"[\u4e00-\u9fff]", value))
    coverage = TranslationCoverage(
        source_count=len(current_source),
        translated_count=len(compatible),
        chinese_count=chinese_count,
    )
    return compatible, coverage


def chown_if_possible(path: Path) -> None:
    sudo_uid = os.environ.get("SUDO_UID")
    sudo_gid = os.environ.get("SUDO_GID")
    if not sudo_uid or not sudo_gid:
        return
    try:
        os.chown(path, int(sudo_uid), int(sudo_gid))
    except OSError:
        pass


def ensure_translation_assets() -> None:
    for path in (
        FRONTEND_TRANSLATION,
        DESKTOP_TRANSLATION,
        STATSIG_TRANSLATION,
        MACOS_TRANSLATION,
        EXTRACTED_ROOT / "ion-dist" / "en-US.json",
        EXTRACTED_ROOT / "desktop-shell" / "en-US.json",
    ):
        require_file(path)
    require_file(FRONTEND_OVERRIDES_TRANSLATION)


def copy_app_to_workspace(source_app: Path, temp_root: Path) -> Path:
    require_directory(source_app, label="Claude.app")
    patched_app = temp_root / "Claude.app"
    print(f"  Copying app to temp workspace: {patched_app}")
    run(["ditto", str(source_app), str(patched_app)])
    return patched_app


def quit_claude() -> None:
    run(["osascript", "-e", 'tell application "Claude" to quit'], check=False)
    time.sleep(2)


def patch_language_whitelist(app_path: Path) -> None:
    assets_dir = app_path / FRONTEND_ASSETS_REL
    require_directory(assets_dir, label="Frontend assets directory")

    js_files = sorted(assets_dir.glob("*.js"))
    if not js_files:
        raise SystemExit(f"Could not find JavaScript files under: {assets_dir}")

    patched_files = 0
    already_registered = 0

    for js_file in js_files:
        content = read_text(js_file)
        if LANG_WHITELIST_NEW in content:
            already_registered += 1
            continue
        if LANG_WHITELIST_OLD in content:
            write_text(js_file, content.replace(LANG_WHITELIST_OLD, LANG_WHITELIST_NEW, 1))
            patched_files += 1
            continue
        patched = LANG_WHITELIST_REGEX.sub(r'\1,"zh-CN"]', content, count=1)
        if patched != content and '"zh-CN"' in patched:
            write_text(js_file, patched)
            patched_files += 1

    if patched_files == 0 and already_registered == 0:
        raise SystemExit("Could not locate Claude's language whitelist. Claude's JS bundle format may have changed.")

    print(f"  Language whitelist: patched {patched_files} file(s), already registered in {already_registered} file(s)")


def patch_hardcoded_frontend_strings(app_path: Path) -> None:
    assets_dir = app_path / FRONTEND_ASSETS_REL
    require_directory(assets_dir, label="Frontend assets directory")

    touched_files = 0
    total_replacements = 0

    for js_file in sorted(assets_dir.glob("*.js")):
        content = read_text(js_file)
        patched = content
        replacements_in_file = 0
        for source, target in HARDCODED_FRONTEND_REPLACEMENTS.items():
            occurrences = patched.count(source)
            if occurrences:
                patched = patched.replace(source, target)
                replacements_in_file += occurrences
        if patched != content:
            write_text(js_file, patched)
            touched_files += 1
            total_replacements += replacements_in_file

    if total_replacements == 0:
        print("  Hardcoded frontend strings: no matches found; continuing")
        return

    print(f"  Hardcoded frontend strings: {total_replacements} replacement(s) across {touched_files} file(s)")


def install_compatible_locale(
    *,
    label: str,
    current_source_path: Path,
    source_snapshot_path: Path,
    translation_path: Path,
    target_path: Path,
) -> TranslationCoverage:
    current_source = load_json(current_source_path)
    source_snapshot = load_json(source_snapshot_path)
    translations = load_json(translation_path)
    if not all(isinstance(value, dict) for value in (current_source, source_snapshot, translations)):
        raise SystemExit(f"{label} translation resources must be JSON objects")

    compatible, coverage = build_compatible_translation(current_source, source_snapshot, translations)
    save_json(target_path, compatible)
    print(
        f"  {label}: wrote {coverage.translated_count}/{coverage.source_count} compatible strings "
        f"({coverage.percentage:.1f}%, {coverage.chinese_count} contain Chinese)"
    )
    return coverage


def install_frontend_locale(app_path: Path) -> TranslationCoverage:
    return install_compatible_locale(
        label="ion-dist",
        current_source_path=app_path / FRONTEND_I18N_REL / f"{LANG_FALLBACK}.json",
        source_snapshot_path=EXTRACTED_ROOT / "ion-dist" / f"{LANG_FALLBACK}.json",
        translation_path=FRONTEND_TRANSLATION,
        target_path=app_path / FRONTEND_I18N_REL / f"{LANG_CODE}.json",
    )


def install_frontend_overrides(app_path: Path) -> None:
    """安装 overrides 文件（前端对非 en-US 语言会额外 fetch 此文件）。"""
    target_path = app_path / FRONTEND_I18N_REL / f"{LANG_CODE}.overrides.json"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    copy_file(FRONTEND_OVERRIDES_TRANSLATION, target_path)
    print(f"  ion-dist overrides: wrote {target_path}")


def install_desktop_locale(app_path: Path) -> TranslationCoverage:
    return install_compatible_locale(
        label="desktop-shell",
        current_source_path=app_path / RESOURCES_REL / f"{LANG_FALLBACK}.json",
        source_snapshot_path=EXTRACTED_ROOT / "desktop-shell" / f"{LANG_FALLBACK}.json",
        translation_path=DESKTOP_TRANSLATION,
        target_path=app_path / RESOURCES_REL / f"{LANG_CODE}.json",
    )


def install_statsig_locale(app_path: Path) -> TranslationCoverage | None:
    statsig_dir = app_path / STATSIG_REL
    if not statsig_dir.is_dir():
        print("  statsig: directory not found, skipped")
        return None

    source_snapshot = EXTRACTED_ROOT / "statsig" / f"{LANG_FALLBACK}.json"
    if not source_snapshot.is_file():
        print("  statsig: source snapshot not found, skipped")
        return None

    return install_compatible_locale(
        label="statsig",
        current_source_path=statsig_dir / f"{LANG_FALLBACK}.json",
        source_snapshot_path=source_snapshot,
        translation_path=STATSIG_TRANSLATION,
        target_path=statsig_dir / f"{LANG_CODE}.json",
    )


def install_localizable_strings(app_path: Path) -> None:
    require_file(MACOS_TRANSLATION)
    resources_dir = app_path / RESOURCES_REL
    require_directory(resources_dir, label="Resources directory")

    for folder_name in LOCALIZABLE_TARGET_FOLDERS:
        output_path = resources_dir / folder_name / "Localizable.strings"
        copy_file(MACOS_TRANSLATION, output_path)
        print(f"  Localizable: wrote {output_path}")


def find_localizable_strings_source(app_path: Path) -> Path:
    for candidate in LOCALIZABLE_SOURCE_CANDIDATES:
        source = app_path / candidate
        if source.is_file():
            return source

    lproj_matches = sorted((app_path / RESOURCES_REL).glob("*.lproj/Localizable.strings"))
    for source in lproj_matches:
        folder_name = source.parent.name.lower()
        if folder_name.startswith("en") or folder_name == "base.lproj":
            return source

    raise SystemExit("Could not find Localizable.strings in Claude.app")


def sign_path(path: Path, entitlements_dir: Path, *, force_outer_entitlements: bool = False) -> None:
    entitlements = ad_hoc_safe_entitlements(load_entitlements(path))
    if entitlements or force_outer_entitlements:
        entitlements = dict(entitlements)
        entitlements["com.apple.security.cs.disable-library-validation"] = True

    cmd = [
        "codesign",
        "--force",
        "--sign",
        "-",
        "--options",
        "runtime",
        "--preserve-metadata=identifier,flags",
    ]

    if entitlements:
        entitlements_path = entitlements_dir / f"{abs(hash(path.as_posix()))}.plist"
        entitlements_path.write_bytes(plistlib.dumps(entitlements, fmt=plistlib.FMT_XML))
        cmd.extend(["--entitlements", str(entitlements_path)])

    cmd.append(str(path))
    result = run(cmd, check=False)
    if result.returncode != 0:
        detail = result.stdout.strip()
        raise SystemExit(f"Failed to codesign {path}:\n{detail}")


def resign_app(app_path: Path) -> None:
    print("  Re-signing only the outer app; nested Anthropic signatures stay intact")
    with tempfile.TemporaryDirectory(prefix="claude-zh-cn-entitlements.") as temp_dir:
        sign_path(app_path, Path(temp_dir), force_outer_entitlements=True)


def load_team_identifier(path: Path) -> str | None:
    result = run(["codesign", "-dvv", str(path)], check=False)
    match = re.search(r"^TeamIdentifier=(.+)$", result.stdout, flags=re.MULTILINE)
    if not match or match.group(1) == "not set":
        return None
    return match.group(1).strip()


def capture_nested_team_identifiers(app_path: Path) -> dict[Path, str]:
    identifiers: dict[Path, str] = {}
    for relative_path in CRITICAL_NESTED_CODE:
        target = app_path / relative_path
        if not target.exists():
            continue
        team_identifier = load_team_identifier(target)
        if team_identifier:
            identifiers[relative_path] = team_identifier
    return identifiers


def verify_nested_team_identifiers(app_path: Path, expected: dict[Path, str]) -> None:
    for relative_path, expected_team in expected.items():
        actual_team = load_team_identifier(app_path / relative_path)
        if actual_team != expected_team:
            raise SystemExit(
                f"Nested code signature changed unexpectedly: {relative_path} "
                f"(expected team {expected_team}, got {actual_team or 'none'})"
            )
    if expected:
        print(f"  Preserved Anthropic signatures on {len(expected)} critical nested component(s)")


def clear_quarantine(app_path: Path) -> None:
    run(["xattr", "-dr", "com.apple.quarantine", str(app_path)], check=False)
    print("  Cleared quarantine attribute")


def verify_signature(app_path: Path) -> None:
    result = run(
        ["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app_path)],
        check=False,
    )
    if result.returncode != 0:
        detail = result.stdout.strip()
        raise SystemExit(f"codesign verification failed:\n{detail}")
    print("  codesign verification passed")


def verify_outer_entitlements(app_path: Path, expected_entitlements: dict[str, Any]) -> None:
    signed = load_entitlements(app_path)
    expected = ad_hoc_safe_entitlements(expected_entitlements)
    expected["com.apple.security.cs.disable-library-validation"] = True
    for key, value in expected.items():
        if signed.get(key) != value:
            raise SystemExit(f"Outer app entitlement was not preserved: {key}")
    unsupported = sorted(set(signed) - AD_HOC_SAFE_ENTITLEMENTS)
    if unsupported:
        raise SystemExit(f"Outer app contains entitlements that are unsafe for ad-hoc signing: {', '.join(unsupported)}")
    print("  Outer app entitlements are compatible with ad-hoc signing")


def verify_required_feature_entitlements(app_path: Path) -> None:
    signed = load_entitlements(app_path)
    missing = sorted(key for key in REQUIRED_FEATURE_ENTITLEMENTS if signed.get(key) is not True)
    if missing:
        raise SystemExit(f"Required Claude feature entitlements are missing: {', '.join(missing)}")
    unsupported = sorted(set(signed) - AD_HOC_SAFE_ENTITLEMENTS)
    if unsupported:
        raise SystemExit(f"Outer app contains entitlements that are unsafe for ad-hoc signing: {', '.join(unsupported)}")
    print("  Workspace, microphone, and camera entitlements are present")


def running_pids_for_executable(executable: Path, *, command_fragment: str | None = None) -> list[int]:
    result = run(["ps", "-axo", "pid=,command="], check=False)
    executable_text = str(executable.resolve())
    pids: list[int] = []
    for line in result.stdout.splitlines():
        fields = line.strip().split(maxsplit=1)
        if len(fields) != 2:
            continue
        pid_text, command = fields
        if command != executable_text and not command.startswith(f"{executable_text} "):
            continue
        if command_fragment and command_fragment not in command:
            continue
        try:
            pids.append(int(pid_text))
        except ValueError:
            continue
    return pids


def process_table() -> dict[int, tuple[int, str]]:
    result = run(["ps", "-axo", "pid=,ppid=,command="], check=False)
    processes: dict[int, tuple[int, str]] = {}
    for line in result.stdout.splitlines():
        fields = line.strip().split(maxsplit=2)
        if len(fields) != 3:
            continue
        try:
            pid = int(fields[0])
            parent_pid = int(fields[1])
        except ValueError:
            continue
        processes[pid] = (parent_pid, fields[2])
    return processes


def process_tree_pids(root_pids: list[int], *, command_fragment: str | None = None) -> list[int]:
    processes = process_table()
    selected = set(root_pids)
    if command_fragment:
        selected.update(pid for pid, (_, command) in processes.items() if command_fragment in command)

    changed = True
    while changed:
        changed = False
        for pid, (parent_pid, _) in processes.items():
            if parent_pid in selected and pid not in selected:
                selected.add(pid)
                changed = True
    return sorted(selected, reverse=True)


def terminate_processes(pids: list[int]) -> None:
    for pid in pids:
        run(["kill", str(pid)], check=False)
    deadline = time.monotonic() + 5
    remaining = set(pids)
    while time.monotonic() < deadline and remaining:
        live = set(process_table())
        remaining.intersection_update(live)
        if remaining:
            time.sleep(0.25)
    for pid in sorted(remaining, reverse=True):
        run(["kill", "-KILL", str(pid)], check=False)


def remove_temporary_directory(path: Path) -> None:
    for attempt in range(10):
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            if attempt == 9:
                raise
            time.sleep(0.2)


def verify_launchable(app_path: Path) -> None:
    executable = (app_path / CONTENTS_REL / "MacOS" / "Claude").resolve()
    require_file(executable)

    temp_root = Path(tempfile.mkdtemp(prefix="claude-zh-cn-preflight."))
    profile_dir = temp_root / "profile"
    observed_pids: list[int] = []
    try:
        result = run(
            [
                "open",
                "-na",
                str(app_path),
                "--args",
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--disable-background-networking",
            ],
            check=False,
        )
        if result.returncode != 0:
            detail = result.stdout.strip()
            raise SystemExit(f"Patched app failed the launch preflight:\n{detail}")

        deadline = time.monotonic() + 8
        pids: list[int] = []
        while time.monotonic() < deadline:
            pids = running_pids_for_executable(executable, command_fragment=str(profile_dir))
            if pids:
                observed_pids = pids
                break
            time.sleep(0.5)

        if pids:
            time.sleep(2)
            pids = running_pids_for_executable(executable, command_fragment=str(profile_dir))
            observed_pids = pids or observed_pids
        if not pids:
            raise SystemExit("Patched app exited during the launch preflight; the original app was not replaced.")
    finally:
        pids_to_stop = process_tree_pids(observed_pids, command_fragment=str(temp_root))
        terminate_processes(pids_to_stop)
        remove_temporary_directory(temp_root)
    print("  Launch preflight passed")


def update_user_locale(user_home: Path, locale: str, *, dry_run: bool) -> None:
    config_path = user_home / CONFIG_REL
    if dry_run:
        print(f"  [dry-run] Would set locale={locale} in {config_path}")
        return

    config_path.parent.mkdir(parents=True, exist_ok=True)
    chown_if_possible(config_path.parent)

    config: dict[str, Any] = {}
    if config_path.is_file():
        try:
            loaded = load_json(config_path)
            if isinstance(loaded, dict):
                config = loaded
        except Exception:
            backup_path = config_path.with_suffix(".json.bak-invalid")
            shutil.copy2(config_path, backup_path)
            chown_if_possible(backup_path)
            print(f"  Existing config was invalid JSON; backed up to {backup_path}")

    config["locale"] = locale
    save_json(config_path, config)
    chown_if_possible(config_path)
    print(f"  Config locale updated: {config_path}")


def managed_backup_path(user_home: Path) -> Path:
    return user_home / MANAGED_BACKUP_REL


def is_managed_install(app_path: Path) -> bool:
    return (app_path / INSTALL_MARKER_REL).is_file()


def copy_app_bundle(source_app: Path, destination_app: Path) -> None:
    destination_app.parent.mkdir(parents=True, exist_ok=True)
    clone_result = run(["cp", "-cR", str(source_app), str(destination_app)], check=False)
    if clone_result.returncode == 0:
        return
    run(["ditto", str(source_app), str(destination_app)])


def verify_official_backup(backup_path: Path) -> str:
    require_directory(backup_path, label="Official Claude backup")
    verify_signature(backup_path)
    team_identifier = load_team_identifier(backup_path)
    if not team_identifier:
        raise SystemExit(f"Backup is not signed by an identifiable official team: {backup_path}")
    print(f"  Official backup Team ID: {team_identifier}")
    return team_identifier


def prepare_official_backup(app_path: Path, user_home: Path, *, dry_run: bool) -> Path:
    backup_path = managed_backup_path(user_home)
    if is_managed_install(app_path):
        verify_official_backup(backup_path)
        print(f"  Reusing managed official backup: {backup_path}")
        return backup_path

    if load_team_identifier(app_path) is None:
        legacy_candidates = list(app_path.parent.glob(BACKUP_GLOB))
        if legacy_candidates:
            legacy_backup = find_latest_backup(app_path, user_home=None)
            print(f"  Adopting legacy official backup: {legacy_backup}")
            if dry_run:
                return backup_path
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".backup-stage-", dir=backup_path.parent) as temp_dir:
                staged_backup = Path(temp_dir) / "Claude.app"
                copy_app_bundle(legacy_backup, staged_backup)
                verify_official_backup(staged_backup)
                if backup_path.exists():
                    shutil.rmtree(backup_path)
                shutil.move(str(staged_backup), str(backup_path))
            return backup_path
        raise SystemExit(
            "Claude.app is already modified but no managed official backup exists. "
            "Reinstall the official app once, then run the installer again."
        )

    if dry_run:
        print(f"  [dry-run] Would save the official backup at {backup_path}")
        return backup_path

    backup_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".backup-stage-", dir=backup_path.parent) as temp_dir:
        temp_root = Path(temp_dir)
        staged_backup = temp_root / "Claude.app"
        previous_backup = temp_root / "Previous Claude.app"
        print(f"  Saving official backup: {backup_path}")
        copy_app_bundle(app_path, staged_backup)
        verify_official_backup(staged_backup)
        if backup_path.exists():
            shutil.move(str(backup_path), str(previous_backup))
        try:
            shutil.move(str(staged_backup), str(backup_path))
        except Exception:
            if previous_backup.exists() and not backup_path.exists():
                shutil.move(str(previous_backup), str(backup_path))
            raise
    return backup_path


def replace_with_patched_app(app_path: Path, patched_app: Path, *, dry_run: bool) -> None:
    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    displaced_path = app_path.with_name(f"Claude.replaced-by-claude-chinese-{timestamp}.app")
    if dry_run:
        print(f"  [dry-run] Would atomically replace {app_path} with the validated patched app")
        return

    shutil.move(str(app_path), str(displaced_path))
    try:
        shutil.move(str(patched_app), str(app_path))
    except Exception:
        if displaced_path.exists() and not app_path.exists():
            shutil.move(str(displaced_path), str(app_path))
        raise
    if displaced_path.exists():
        shutil.rmtree(displaced_path)


def find_latest_backup(app_path: Path, user_home: Path | None) -> Path:
    if user_home is not None:
        backup_path = managed_backup_path(user_home)
        if backup_path.is_dir():
            return backup_path

    candidates: list[tuple[str, float, Path]] = []
    for candidate in app_path.parent.glob(BACKUP_GLOB):
        match = BACKUP_TIMESTAMP_RE.match(candidate.name)
        stamp = match.group(1) if match else ""
        candidates.append((stamp, candidate.stat().st_mtime, candidate))

    if not candidates:
        raise SystemExit(
            "No managed or legacy Claude backup was found. Reinstall the official Claude.app first."
        )

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return candidates[0][2]


def restore_backup(app_path: Path, backup_path: Path, *, dry_run: bool) -> None:
    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    displaced_path = app_path.with_name(f"Claude.replaced-by-uninstall-{timestamp}.app")

    if dry_run:
        if app_path.exists():
            print(f"  [dry-run] Would move {app_path} to {displaced_path}")
        print(f"  [dry-run] Would restore {backup_path} to {app_path}")
        return

    moved_current = False
    if app_path.exists():
        shutil.move(str(app_path), str(displaced_path))
        moved_current = True

    try:
        shutil.move(str(backup_path), str(app_path))
    except Exception:
        if moved_current and displaced_path.exists():
            shutil.move(str(displaced_path), str(app_path))
        raise

    if moved_current and displaced_path.exists():
        shutil.rmtree(displaced_path, ignore_errors=True)

    print(f"  Restored backup: {backup_path} -> {app_path}")


def cleanup_managed_state(user_home: Path, *, dry_run: bool) -> None:
    support_dir = managed_backup_path(user_home).parent.parent
    if dry_run:
        if support_dir.exists():
            print(f"  [dry-run] Would remove managed state: {support_dir}")
        return
    if support_dir.exists():
        shutil.rmtree(support_dir)
        print(f"  Removed managed state: {support_dir}")


def launch_claude(app_path: Path) -> None:
    run(["open", str(app_path)], check=False)
    print("  Claude launched")


def verify_translation_registration(app_path: Path) -> None:
    zh_frontend = app_path / FRONTEND_I18N_REL / f"{LANG_CODE}.json"
    require_file(zh_frontend)

    values = [value for value in load_json(zh_frontend).values() if isinstance(value, str)]
    chinese_count = sum(1 for value in values if re.search(r"[\u4e00-\u9fff]", value))
    print(f"  Verified zh-CN frontend locale: {chinese_count}/{len(values)} string values contain Chinese")

    js_files = sorted((app_path / FRONTEND_ASSETS_REL).glob("*.js"))
    if not js_files:
        raise SystemExit("Could not re-check language whitelist after patching.")

    if not any(LANG_CODE in read_text(js_file) for js_file in js_files):
        raise SystemExit("zh-CN was not found in the patched frontend bundle.")
    print("  Verified language whitelist contains zh-CN")

    zh_desktop = app_path / RESOURCES_REL / f"{LANG_CODE}.json"
    require_file(zh_desktop)
    desktop_values = [value for value in load_json(zh_desktop).values() if isinstance(value, str)]
    desktop_chinese = sum(1 for value in desktop_values if re.search(r"[\u4e00-\u9fff]", value))
    print(f"  Verified zh-CN desktop locale: {desktop_chinese}/{len(desktop_values)} string values contain Chinese")


def app_version(app_path: Path) -> str:
    info_path = app_path / CONTENTS_REL / "Info.plist"
    try:
        with info_path.open("rb") as handle:
            info = plistlib.load(handle)
    except Exception:
        return "unknown"
    return str(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion") or "unknown")


def write_install_marker(
    app_path: Path,
    *,
    coverage: dict[str, TranslationCoverage],
    source_team_identifier: str,
    nested_team_identifiers: dict[Path, str],
    entitlements: dict[str, Any],
) -> None:
    marker = {
        "project": PROJECT_NAME,
        "project_version": PROJECT_VERSION,
        "project_url": PROJECT_URL,
        "claude_version": app_version(app_path),
        "installed_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source_team_identifier": source_team_identifier,
        "nested_team_identifiers": {
            relative_path.as_posix(): team_identifier
            for relative_path, team_identifier in nested_team_identifiers.items()
        },
        "preserved_entitlements": ad_hoc_safe_entitlements(entitlements),
        "coverage": {
            name: {
                "source": stats.source_count,
                "translated": stats.translated_count,
                "chinese": stats.chinese_count,
            }
            for name, stats in coverage.items()
        },
    }
    save_json(app_path / INSTALL_MARKER_REL, marker)


def load_install_marker(app_path: Path) -> dict[str, Any]:
    marker_path = app_path / INSTALL_MARKER_REL
    require_file(marker_path)
    marker = load_json(marker_path)
    if not isinstance(marker, dict) or marker.get("project") != PROJECT_NAME:
        raise SystemExit(f"Invalid {PROJECT_NAME} install marker: {marker_path}")
    return marker


def check_language_pack(*, app_path: Path, user_home: Path, launch_check: bool) -> None:
    require_directory(app_path, label="Claude.app")

    print_banner()
    print_step("=== macOS Claude 中文包健康检查 ===")
    print(f"Target app: {app_path}")
    marker = load_install_marker(app_path)
    print(
        f"Installed by {marker.get('project')} {marker.get('project_version', 'unknown')} "
        f"for Claude {marker.get('claude_version', 'unknown')}"
    )

    print_step("[1/4] 校验签名与功能权限")
    verify_signature(app_path)
    preserved = marker.get("preserved_entitlements")
    if isinstance(preserved, dict):
        verify_outer_entitlements(app_path, preserved)
    verify_required_feature_entitlements(app_path)

    print_step("[2/4] 校验官方嵌套组件与备份")
    nested_raw = marker.get("nested_team_identifiers")
    if not isinstance(nested_raw, dict) or not nested_raw:
        raise SystemExit("Install marker does not record any official nested component signatures.")
    nested_expected = {
        Path(relative_path): team_identifier
        for relative_path, team_identifier in nested_raw.items()
        if isinstance(relative_path, str) and isinstance(team_identifier, str)
    }
    verify_nested_team_identifiers(app_path, nested_expected)
    backup_team = verify_official_backup(managed_backup_path(user_home))
    source_team = marker.get("source_team_identifier")
    if isinstance(source_team, str) and backup_team != source_team:
        raise SystemExit(f"Official backup Team ID changed: expected {source_team}, got {backup_team}")

    print_step("[3/4] 校验中文资源")
    verify_translation_registration(app_path)

    print_step("[4/4] 隔离启动预检")
    if launch_check:
        verify_launchable(app_path)
    else:
        print("  Skipped by --no-launch-check")

    print("\nHealth check passed.")


def print_banner() -> None:
    print()
    print(f"  Claude Desktop 中文增强包 v{PROJECT_VERSION}")
    print(f"  {PROJECT_URL}")
    print("  Tardfyou 维护 | 翻译资产源自 LifeActor / Pheo Hu / RICK")
    print("  CC BY-NC-SA 4.0")
    print("  本项目与 Anthropic 无关，仅供个人学习使用。")
    print()


def install_language_pack(*, app_path: Path, user_home: Path, dry_run: bool, launch: bool) -> None:
    ensure_translation_assets()
    require_directory(app_path, label="Claude.app")

    print_banner()
    print_step("=== macOS 安装 Claude 中文语言包 ===")
    print(f"Target app: {app_path}")
    print(f"User home: {user_home}")
    if dry_run:
        print("Mode: dry-run (source app and user config will not be modified)")

    original_entitlements = load_entitlements(app_path)
    nested_team_identifiers = capture_nested_team_identifiers(app_path)
    source_team_identifier = load_team_identifier(app_path)
    if not source_team_identifier and is_managed_install(app_path):
        existing_marker = load_install_marker(app_path)
        recorded_team = existing_marker.get("source_team_identifier")
        if isinstance(recorded_team, str):
            source_team_identifier = recorded_team
    if not source_team_identifier:
        raise SystemExit(
            "Claude.app has no official Team ID and was not installed by this project. "
            "Restore or reinstall the official app before continuing."
        )
    if not nested_team_identifiers:
        raise SystemExit("No officially signed critical Claude components were found; refusing to patch this app.")

    print_step("[1/6] 退出 Claude")
    if dry_run:
        print("  Skipped because dry-run does not touch the source app")
    else:
        quit_claude()

    with tempfile.TemporaryDirectory(prefix="claude-zh-cn-macos.") as temp_dir:
        print_step("[2/6] 复制 Claude.app 到隔离临时工作区")
        patched_app = copy_app_to_workspace(app_path, Path(temp_dir))

        print_step("[3/6] 写入版本兼容的 zh-CN 资源并补丁前端")
        patch_language_whitelist(patched_app)
        patch_hardcoded_frontend_strings(patched_app)
        coverage = {
            "ion-dist": install_frontend_locale(patched_app),
            "desktop-shell": install_desktop_locale(patched_app),
        }
        statsig_coverage = install_statsig_locale(patched_app)
        if statsig_coverage is not None:
            coverage["statsig"] = statsig_coverage
        install_frontend_overrides(patched_app)
        install_localizable_strings(patched_app)
        write_install_marker(
            patched_app,
            coverage=coverage,
            source_team_identifier=source_team_identifier,
            nested_team_identifiers=nested_team_identifiers,
            entitlements=original_entitlements,
        )

        print_step("[4/6] 仅重签外层应用并执行真实启动预检")
        resign_app(patched_app)
        clear_quarantine(patched_app)
        verify_signature(patched_app)
        verify_outer_entitlements(patched_app, original_entitlements)
        verify_nested_team_identifiers(patched_app, nested_team_identifiers)
        verify_translation_registration(patched_app)
        verify_launchable(patched_app)

        print_step("[5/6] 保存官方备份并原子替换应用")
        backup_path = prepare_official_backup(app_path, user_home, dry_run=dry_run)
        replace_with_patched_app(app_path, patched_app, dry_run=dry_run)
        update_user_locale(user_home, LANG_CODE, dry_run=dry_run)

    print_step("[6/6] 完成")
    if dry_run:
        print("Dry-run validation passed; temporary files were cleaned automatically.")
        print(f"Managed backup location: {backup_path}")
        return

    print(f"Backup kept at: {backup_path}")
    if launch:
        launch_claude(app_path)


def uninstall_language_pack(*, app_path: Path, user_home: Path, dry_run: bool, launch: bool) -> None:
    print_banner()
    print_step("=== macOS 卸载 Claude 中文语言包 ===")
    print(f"Target app: {app_path}")
    print(f"User home: {user_home}")
    if dry_run:
        print("Mode: dry-run (app backup and user config will not be modified)")

    backup_path = find_latest_backup(app_path, user_home)
    print(f"Latest backup: {backup_path}")
    backup_team = verify_official_backup(backup_path)

    print_step("[1/4] 退出 Claude")
    if dry_run:
        print("  Skipped because dry-run does not touch the installed app")
    elif app_path.exists():
        quit_claude()
    else:
        print("  Installed Claude.app not found; continuing with backup restore")

    print_step("[2/4] 恢复最近一次完整备份")
    restore_backup(app_path, backup_path, dry_run=dry_run)

    print_step("[3/4] 切回英文配置并校验签名")
    update_user_locale(user_home, LANG_FALLBACK, dry_run=dry_run)
    if not dry_run:
        verify_signature(app_path)
        restored_team = load_team_identifier(app_path)
        if restored_team != backup_team:
            raise SystemExit(f"Restored Claude Team ID changed: expected {backup_team}, got {restored_team or 'none'}")
    cleanup_managed_state(user_home, dry_run=dry_run)

    print_step("[4/4] 完成")
    if not dry_run and launch:
        launch_claude(app_path)


def extract_resource(source: Path, extracted_target: Path, template_target: Path, *, dry_run: bool) -> None:
    require_file(source)
    if dry_run:
        print(f"  [dry-run] Would extract {source} -> {extracted_target}")
        print(f"  [dry-run] Would create template {template_target}")
        return
    copy_file(source, extracted_target)
    copy_file(source, template_target)
    print(f"  Extracted: {source} -> {extracted_target}")
    print(f"  Template: {template_target}")


def extract_english_resources(*, app_path: Path, dry_run: bool) -> None:
    require_directory(app_path, label="Claude.app")

    print_banner()
    print_step("=== macOS 提取 Claude 英文资源 ===")
    print(f"Target app: {app_path}")
    if dry_run:
        print("Mode: dry-run (no files will be written)")

    frontend_source = app_path / FRONTEND_I18N_REL / f"{LANG_FALLBACK}.json"
    desktop_source = app_path / RESOURCES_REL / f"{LANG_FALLBACK}.json"
    statsig_source = app_path / STATSIG_REL / f"{LANG_FALLBACK}.json"
    localizable_source = find_localizable_strings_source(app_path)

    print_step("[1/2] 提取 5 类原文资源")
    extract_resource(
        frontend_source,
        EXTRACTED_ROOT / "ion-dist" / f"{LANG_FALLBACK}.json",
        TEMPLATE_ROOT / "ion-dist" / f"{LANG_CODE}.json",
        dry_run=dry_run,
    )
    extract_resource(
        desktop_source,
        EXTRACTED_ROOT / "desktop-shell" / f"{LANG_FALLBACK}.json",
        TEMPLATE_ROOT / "desktop-shell" / f"{LANG_CODE}.json",
        dry_run=dry_run,
    )

    if statsig_source.is_file():
        extract_resource(
            statsig_source,
            EXTRACTED_ROOT / "statsig" / f"{LANG_FALLBACK}.json",
            TEMPLATE_ROOT / "statsig" / f"{LANG_CODE}.json",
            dry_run=dry_run,
        )
    else:
        print(f"  statsig source not found, skipped: {statsig_source}")

    extract_resource(
        localizable_source,
        EXTRACTED_ROOT / "macos" / "Localizable.strings",
        TEMPLATE_ROOT / "macos" / "Localizable.strings",
        dry_run=dry_run,
    )

    # overrides 文件是各语言自有的覆盖条目，不存在通用英文原文
    # zh-CN.overrides.json 初始为空，后续按需手动添加需要覆盖的条目
    overrides_template = TEMPLATE_ROOT / "ion-dist" / f"{LANG_CODE}.overrides.json"
    if not overrides_template.exists():
        if dry_run:
            print(f"  [dry-run] Would create empty overrides template → {overrides_template}")
        else:
            overrides_template.parent.mkdir(parents=True, exist_ok=True)
            overrides_template.write_text("{}\n", encoding="utf-8")
            print(f"  Overrides template: created empty placeholder → {overrides_template}")
    else:
        print(f"  Overrides template: already exists, skipped → {overrides_template}")

    print_step("[2/2] 完成")
    if not dry_run:
        print(f"English resources: {EXTRACTED_ROOT}")
        print(f"Translation template: {TEMPLATE_ROOT}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Patch Claude Desktop with zh-CN resources on macOS.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--uninstall", action="store_true", help="Restore the latest full Claude backup and reset locale")
    mode.add_argument("--extract", action="store_true", help="Extract current en-US resources from Claude.app")
    mode.add_argument("--check", action="store_true", help="Verify the installed language pack, signatures, backup, and launch")
    parser.add_argument("--app", type=Path, default=APP_DEFAULT, help="Path to Claude.app")
    parser.add_argument("--user-home", type=Path, default=Path.home(), help="Home directory whose Claude config should be updated")
    parser.add_argument("--dry-run", action="store_true", help="Prepare or validate changes without modifying the source app")
    parser.add_argument("--launch", action="store_true", help="Launch Claude after install or uninstall completes")
    parser.add_argument("--no-launch-check", action="store_true", help="Skip the isolated launch during --check")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    app_path = args.app.expanduser()
    user_home = args.user_home.expanduser()

    if args.extract:
        extract_english_resources(app_path=app_path, dry_run=args.dry_run)
        return 0

    if args.check:
        check_language_pack(
            app_path=app_path,
            user_home=user_home,
            launch_check=not args.no_launch_check,
        )
        return 0

    if args.uninstall:
        uninstall_language_pack(
            app_path=app_path,
            user_home=user_home,
            dry_run=args.dry_run,
            launch=args.launch,
        )
        return 0

    install_language_pack(
        app_path=app_path,
        user_home=user_home,
        dry_run=args.dry_run,
        launch=args.launch,
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        raise SystemExit(130)
