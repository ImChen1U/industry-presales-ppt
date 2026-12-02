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

    def cli(self, *args, database=None, success=True, profile=None):
        env = dict(os.environ, ENTERPRISE_PPT_LIBRARY=str(database or self.db))
        if profile is None:
            env.pop("ENTERPRISE_PPT_PROFILE", None)
        else:
            env["ENTERPRISE_PPT_PROFILE"] = profile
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

    def test_profile_scope_revision_and_recall_through_public_cli(self):
        common = ("--scene", "行业售前", "--page-type", "架构图", "--aspect", "architecture")
        for who, choice in (("甲", "layers"), ("乙", "flow")):
            for project in ("one", "two"):
                self.cli("--profile", who, "observe", "--project", project, *common, "--choice", choice,
                         profile="共享终端")
        def get(who):
            return self.cli("recall", "--scene", "行业售前", "--page-type", "架构图", profile=who)
        first, other = get("甲"), get("乙")
        self.assertEqual([x["learned"][0]["choice"] for x in (first, other)], ["layers", "flow"])
        self.assertEqual(first["edition"]["revision"], 1)
        self.assertNotEqual(first["edition"]["path"], other["edition"]["path"])
        keep = Path(other["edition"]["path"]).read_bytes()
        self.assertFalse(self.db.exists())
        self.assertEqual(get("共享终端"), {"preferences": [], "samples": []})
        self.cli("retract", "--project", "two", *common, profile="甲")
        self.assertNotIn("learned", get("甲"))
        self.assertEqual(self.cli("edition", profile="甲")["revision"], 2)
        self.assertEqual(Path(other["edition"]["path"]).read_bytes(), keep)

    def test_verified_methods_and_legacy_library(self):
        # Recreate the v1.4 schema: recall must read it before any new observations.
        import sqlite3
        self.db.parent.mkdir(parents=True)
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE entries (id TEXT PRIMARY KEY, kind TEXT, scene TEXT, "
                       "page_type TEXT, note TEXT, path TEXT, page INTEGER, sha256 TEXT)")
            db.execute("INSERT INTO entries VALUES ('my-title','preference','','','标题精简',NULL,NULL,NULL)")
        self.assertEqual(self.cli("list")["preferences"][0]["id"], "my-title")
        scope = ("--scene", "项目评审", "--page-type", "总结页")
        method = ("--key", "evidence-next-step", "--rule", "先说明本页结论，再给出证据和下一步。", "--verified")
        self.cli("method-observe", "--project", "one", *scope, *method)
        candidate = self.cli("method-candidates", *scope)["candidates"][0]
        self.assertFalse(candidate["active"])
        self.assertNotIn("methods", self.cli("recall", *scope))
        self.cli("method-observe", "--project", "two", *scope, *method)
        view = self.cli("recall", *scope)
        learned = view["methods"][0]
        self.assertEqual(learned["projects"], 2)
        self.assertIn(learned["text"], Path(view["edition"]["path"]).read_text())
        self.assertEqual(view["preferences"][0]["text"], "标题精简")
        self.cli("forget", "--id", learned["id"])
        self.assertEqual(self.cli("method-candidates", *scope)["candidates"], [])
        self.assertNotIn(learned["text"], Path(view["edition"]["path"]).read_text())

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
