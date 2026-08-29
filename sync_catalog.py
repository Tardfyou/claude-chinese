#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import json
import plistlib
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
DEFAULT_APP = Path("/Applications/Claude.app")
EXTRACTED_ROOT = ROOT / "extracted-en-US"
TRANSLATED_ROOT = ROOT / "translated-zh-CN"
TEMPLATE_ROOT = ROOT / "translation-template"
METADATA_PATH = EXTRACTED_ROOT / "catalog-metadata.json"


@dataclass(frozen=True)
class Catalog:
    name: str
    app_source: Path
    snapshot: Path
    translation: Path
    template: Path
    manual_translations: Path | None = None


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise SystemExit(f"Expected a JSON object: {path}")
    return data


def save_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="\n",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        temporary_path = Path(handle.name)
    temporary_path.replace(path)


def normalize_source_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = normalized.replace("…", "...").replace("’", "'")
    normalized = normalized.replace("“", '"').replace("”", '"')
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return re.sub(r"[\s.!?,:;\-–—…]+$", "", normalized)


def migrate_translations(
    current_source: dict[str, Any],
    old_source: dict[str, Any],
    old_translation: dict[str, Any],
    manual_translations: dict[str, Any] | None = None,
) -> tuple[dict[str, str], list[tuple[str, str]]]:
    normalized_candidates: dict[str, set[str]] = {}
    for key, source in old_source.items():
        translated = old_translation.get(key)
        if not isinstance(source, str) or not isinstance(translated, str) or not translated.strip():
            continue
        normalized_candidates.setdefault(normalize_source_text(source), set()).add(translated)

    migrated: dict[str, str] = {}
    missing: list[tuple[str, str]] = []
    for key, source in current_source.items():
        if not isinstance(source, str):
            continue

        manual = manual_translations.get(source) if manual_translations else None
        if isinstance(manual, str) and manual.strip():
            migrated[key] = manual
            continue

        translated = old_translation.get(key)
        old_value = old_source.get(key)
        if (
            isinstance(translated, str)
            and translated.strip()
            and isinstance(old_value, str)
            and normalize_source_text(old_value) == normalize_source_text(source)
        ):
            migrated[key] = translated
            continue

        candidates = normalized_candidates.get(normalize_source_text(source), set())
        if len(candidates) == 1:
            migrated[key] = next(iter(candidates))
        else:
            missing.append((key, source))

    return migrated, missing


def app_version(app_path: Path) -> str:
    info_path = app_path / "Contents" / "Info.plist"
    try:
        with info_path.open("rb") as handle:
            info = plistlib.load(handle)
    except Exception:
        return "unknown"
    return str(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion") or "unknown")


def catalog_definitions(app_path: Path) -> list[Catalog]:
    resources = app_path / "Contents" / "Resources"
    definitions = [
        Catalog(
            name="desktop-shell",
            app_source=resources / "en-US.json",
            snapshot=EXTRACTED_ROOT / "desktop-shell" / "en-US.json",
            translation=TRANSLATED_ROOT / "desktop-shell" / "zh-CN.json",
            template=TEMPLATE_ROOT / "desktop-shell" / "zh-CN.json",
            manual_translations=TRANSLATED_ROOT / "desktop-shell" / "manual-translations.json",
        ),
        Catalog(
            name="ion-dist",
            app_source=resources / "ion-dist" / "i18n" / "en-US.json",
            snapshot=EXTRACTED_ROOT / "ion-dist" / "en-US.json",
            translation=TRANSLATED_ROOT / "ion-dist" / "zh-CN.json",
            template=TEMPLATE_ROOT / "ion-dist" / "zh-CN.json",
        ),
    ]
    statsig_source = resources / "ion-dist" / "i18n" / "statsig" / "en-US.json"
    if statsig_source.is_file():
        definitions.append(
            Catalog(
                name="statsig",
                app_source=statsig_source,
                snapshot=EXTRACTED_ROOT / "statsig" / "en-US.json",
                translation=TRANSLATED_ROOT / "statsig" / "zh-CN.json",
                template=TEMPLATE_ROOT / "statsig" / "zh-CN.json",
            )
        )
    return definitions


def sync_catalogs(app_path: Path, *, write: bool, missing_report: Path | None) -> int:
    if not app_path.is_dir():
        raise SystemExit(f"Claude.app not found: {app_path}")

    all_missing: dict[str, dict[str, str]] = {}
    counts: dict[str, dict[str, int]] = {}
    for catalog in catalog_definitions(app_path):
        for required in (catalog.app_source, catalog.snapshot, catalog.translation):
            if not required.is_file():
                raise SystemExit(f"Required catalog not found: {required}")

        current_source = load_json(catalog.app_source)
        old_source = load_json(catalog.snapshot)
        old_translation = load_json(catalog.translation)
        manual_translations = (
            load_json(catalog.manual_translations)
            if catalog.manual_translations and catalog.manual_translations.is_file()
            else None
        )
        migrated, missing = migrate_translations(
            current_source,
            old_source,
            old_translation,
            manual_translations,
        )
        all_missing[catalog.name] = dict(missing)
        counts[catalog.name] = {
            "source": len(current_source),
            "migrated": len(migrated),
            "missing": len(missing),
        }
        print(
            f"{catalog.name}: {len(migrated)}/{len(current_source)} translations migrated; "
            f"{len(missing)} need translation"
        )

        if write:
            save_json_atomic(catalog.snapshot, current_source)
            save_json_atomic(catalog.template, current_source)
            save_json_atomic(catalog.translation, migrated)

    if missing_report is not None:
        save_json_atomic(missing_report, all_missing)
        print(f"Missing-string report: {missing_report}")

    if write:
        metadata = {
            "claude_version": app_version(app_path),
            "synced_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "catalogs": counts,
        }
        save_json_atomic(METADATA_PATH, metadata)
        print(f"Catalog metadata: {METADATA_PATH}")
    else:
        print("Dry report only; pass --write to update repository catalogs.")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Safely migrate translations to the current Claude catalogs.")
    parser.add_argument("--app", type=Path, default=DEFAULT_APP, help="Path to an official Claude.app")
    parser.add_argument("--write", action="store_true", help="Update snapshots, templates, and migrated translations")
    parser.add_argument("--missing-report", type=Path, help="Write untranslated keys and English strings to JSON")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    missing_report = args.missing_report.expanduser() if args.missing_report else None
    return sync_catalogs(args.app.expanduser(), write=args.write, missing_report=missing_report)


if __name__ == "__main__":
    raise SystemExit(main())
