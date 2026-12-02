"""Cross-project personal-library behavior, using the anonymized deck shipped with the skill."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("personal_library.py")
DECK = SCRIPT.parent.parent / "assets" / "局部改稿练习.pptx"


class PersonalLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.db = self.root / "user-a" / "library.sqlite3"

    def cli(self, *args, database=None, success=True):
        env = dict(os.environ, ENTERPRISE_PPT_LIBRARY=str(database or self.db))
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *args], env=env, capture_output=True, text=True
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)

    def test_scope_update_forget_and_empty_reads(self):
        empty = {"preferences": [], "samples": []}
        self.assertEqual(self.cli("recall"), empty)
        self.assertFalse(self.db.parent.exists())
        self.cli("prefer", "--id", "title", "--text", "用结论作标题")
        self.cli("prefer", "--id", "transition", "--scene", "现场发布", "--text", "手动切页")
        self.cli("prefer", "--id", "title", "--text", "标题直接写本页结论")
        matches = self.cli("recall", "--scene", "现场发布")["preferences"]
        self.assertEqual([entry["id"] for entry in matches], ["title", "transition"])
        self.assertEqual(matches[0]["text"], "标题直接写本页结论")
        self.assertEqual(len(self.cli("recall", "--scene", "书面评审")["preferences"]), 1)
        self.assertEqual(self.cli("list", database=self.root / "user-b" / "library.db"), empty)
        self.assertTrue(self.cli("forget", "--id", "title")["deleted"])
        self.assertEqual(self.cli("recall"), empty)

    def test_template_approval_page_and_source_version(self):
        source = self.root / "已认可.pptx"
        shutil.copyfile(DECK, source)
        args = ("sample", "--id", "layers", "--page-type", "架构图", "--file", str(source),
                "--reason", "按层放置节点")
        self.cli(*args, "--page", "99", success=False)
        self.assertFalse(self.db.exists())
        self.cli(*args, "--page", "1")
        self.assertEqual(self.cli("recall", "--page-type", "案例页")["samples"], [])
        def read_sample():
            return self.cli("recall", "--page-type", "架构图")["samples"][0]
        self.assertEqual(read_sample()["source_status"], "ready")
        with source.open("ab") as stream:
            stream.write(b"test changed source")
        self.assertEqual(read_sample()["source_status"], "changed")
        source.unlink()
        self.assertEqual(read_sample()["source_status"], "missing")
        self.assertTrue(self.cli("forget", "--id", "layers")["deleted"])
        self.assertEqual(self.cli("list")["samples"], [])


if __name__ == "__main__":
    unittest.main()
