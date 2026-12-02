import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import personal_edition
import revision_learning


class PersonalEditionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "alice.db"

    def observe(self, project, choice):
        args = argparse.Namespace(command="observe", scene="release", page_type="architecture",
                                  aspect="architecture", choice=choice, project=project)
        with sqlite3.connect(self.db) as db:
            revision_learning.write(db, args)

    def preference(self, text):
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE IF NOT EXISTS entries (id PRIMARY KEY, kind, scene, note)")
            db.execute("INSERT OR REPLACE INTO entries VALUES(1,'preference','售前',?)", (text,))

    def test_repeated_edits_upgrade_once_and_erasure_discards_old_text(self):
        self.assertEqual(personal_edition.sync(self.db)["revision"], 0)
        self.assertFalse(self.db.exists())
        self.observe("client-A", "layers")
        self.assertIsNone(personal_edition.sync(self.db)["path"])
        self.observe("client-B", "layers")
        edition = personal_edition.sync(self.db)
        self.assertEqual(edition["revision"], 1)
        output = Path(edition["path"])
        self.assertIn("按层级", output.read_text())
        self.assertNotIn("client-A", output.read_text())
        self.observe("client-C", "layers")
        self.assertFalse(personal_edition.sync(self.db)["changed"])
        self.observe("client-A", "flow")
        self.assertEqual(personal_edition.sync(self.db)["revision"], 1)
        self.observe("client-B", "flow")
        self.assertEqual(personal_edition.sync(self.db)["revision"], 2)
        self.assertIn("流向", output.read_text())
        self.assertNotIn("按层级", output.read_text())
        with sqlite3.connect(self.db) as db:
            self.assertTrue(revision_learning.forget(db, "learned-release-architecture-architecture"))
        self.assertEqual(personal_edition.sync(self.db)["revision"], 3)
        self.assertNotIn("流向", output.read_text())
        self.assertEqual(list(output.parent.iterdir()), [output])

    def test_concurrent_refresh_and_missing_output(self):
        self.preference("标题用短句。")
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(personal_edition.sync, [self.db] * 8))
        self.assertEqual(sum(row["changed"] for row in results), 1)
        self.assertEqual({row["revision"] for row in results}, {1})
        path = Path(results[0]["path"])
        expected = path.read_bytes()
        path.unlink()
        self.assertEqual(personal_edition.sync(self.db)["revision"], 1)
        self.assertEqual(path.read_bytes(), expected)
        self.assertIsNone(personal_edition.sync(self.db.with_name("other.db"))["path"])

    def test_preserve_hand_edits_and_foreign_links(self):
        self.preference("每页一项决策")
        path = Path(personal_edition.sync(self.db)["path"])
        path.write_text("我的草稿")
        self.preference("标题明确责任人")
        report = personal_edition.sync(self.db)
        self.assertIsNone(report["path"])
        self.assertEqual(report["conflict"], str(path))
        self.assertEqual(path.read_text(), "我的草稿")
        path.unlink()
        self.assertEqual(personal_edition.sync(self.db)["revision"], 2)
        other = self.db.with_name("keep")
        other.write_text("原件")
        path.unlink()
        path.symlink_to(other)
        self.assertEqual(personal_edition.sync(self.db)["conflict"], str(path))
        self.assertEqual(other.read_text(), "原件")

    def test_recover_if_database_commit_was_interrupted_between_two_edits(self):
        self.preference("第一条")
        path = Path(personal_edition.sync(self.db)["path"])
        self.preference("第二条")
        # Emulate a file already atomically replaced by sync, but its transaction rolled back.
        with sqlite3.connect(self.db) as db:
            sections = personal_edition.rule_sections(db)
        path.write_bytes(personal_edition.render(sections, 2, self.db))
        self.preference("改成第三条")
        state = personal_edition.sync(self.db)
        self.assertEqual(state["revision"], 2)
        self.assertIn("改成第三条", path.read_text())

    def test_method_text_is_scoped_data_not_markdown(self):
        self.preference("标题\n\n# 隐藏标题 & <i> `标注`")
        method = {"id": "method-example", "scene": "经营复盘", "page_type": "对比页",
                  "text": "每条差异配一条同口径数据。"}
        with patch.object(personal_edition.personal_methods, "read", return_value=[method]):
            file = Path(personal_edition.sync(self.db)["path"]).read_text()
        self.assertIn("经不同项目验证的个人制作方法", file)
        self.assertIn("每条差异配一条同口径数据", file)
        self.assertNotIn("\n# 隐藏标题", file)
        self.assertNotIn("<i>", file)
        self.assertNotIn("`标注`", file)

    def test_failed_output_can_be_retried(self):
        self.preference("用数字作标题")
        with patch.object(personal_edition.os, "replace", side_effect=OSError("磁盘不可写")):
            with self.assertRaises(OSError):
                personal_edition.sync(self.db)
        self.assertEqual(personal_edition.sync(self.db)["revision"], 1)


if __name__ == "__main__":
    unittest.main()
