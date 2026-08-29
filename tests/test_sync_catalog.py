from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sync_catalog  # noqa: E402


class CatalogMigrationTests(unittest.TestCase):
    def test_manual_translation_matches_exact_source_only(self) -> None:
        current = {"stable": "Open link", "changed": "Delete account"}
        old_source = {"stable": "Open link", "changed": "Delete file"}
        old_translation = {"stable": "打开链接", "changed": "删除文件"}
        manual = {"Delete account": "删除账号", "Delete file": "不应复用"}

        migrated, missing = sync_catalog.migrate_translations(
            current,
            old_source,
            old_translation,
            manual,
        )

        self.assertEqual(migrated, {"stable": "打开链接", "changed": "删除账号"})
        self.assertEqual(missing, [])

    def test_changed_source_without_manual_translation_is_missing(self) -> None:
        migrated, missing = sync_catalog.migrate_translations(
            {"same-key": "Delete account"},
            {"same-key": "Delete file"},
            {"same-key": "删除文件"},
        )

        self.assertEqual(migrated, {})
        self.assertEqual(missing, [("same-key", "Delete account")])


if __name__ == "__main__":
    unittest.main()
