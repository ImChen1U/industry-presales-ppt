"""Regression tests for automatic PPT preferences, using only synthetic choices."""
import argparse
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import personal_library
import revision_learning as learning


class RevisionLearningTests(unittest.TestCase):
    def setUp(self):
        self.parser = argparse.ArgumentParser()
        learning.register(self.parser.add_subparsers(dest="command", required=True))
        self.db = self.database()

    def database(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db

    def edit(self, project, choice=None, scene="现场发布", page="架构图", aspect="architecture", db=None,
             source=None, avoid=False):
        if db is None:
            db = self.db
        args = ["observe" if choice is not None else "retract", "--project", project,
                "--scene", scene, "--aspect", aspect]
        if page:
            args.extend(["--page-type", page])
        if choice is not None:
            args.extend(["--choice", choice])
        if avoid:
            args.append("--avoid")
        if source is not None:
            args.extend(["--source", source])
        with db:
            db.execute("BEGIN IMMEDIATE")
            return learning.write(db, self.parser.parse_args(args))

    def rules(self, scene="release", page="architecture"):
        return learning.read(self.db, scene, page)

    def test_all_diagrams_and_chinese_names_use_the_planning_catalog(self):
        from diagram_plan import VIEWS
        values = learning.catalog()["aspects"]["architecture"]["choices"]
        self.assertEqual(set(values), set(VIEWS))
        self.assertEqual(len(values), 12)
        with self.assertRaisesRegex(ValueError, "--source"):
            self.edit("first", "handoff")
        for key, (name, _, _) in VIEWS.items():
            self.edit("first", name, source="user-selection")
            self.edit("second", key, source="user-edit")
            rule, = self.rules()
            self.assertEqual((rule["choice"], rule["direction"]), (key, "prefer"))
            self.edit("first", name, avoid=True, source="user-request")
            self.assertEqual(self.rules(), [])
            self.edit("second", key, avoid=True, source="user-request")
            rejected, = self.rules()
            self.assertEqual(rejected["text"], "避免使用" + name)

    def test_explicit_rejection_required_no_inference_from_selection(self):
        for src in (None, "user-selection", "user-edit", "template", "ai"):
            with self.assertRaisesRegex(ValueError, "--source"):
                self.edit("project", "dark", aspect="palette", source=src, avoid=True)
        self.assertFalse(learning.table_exists(self.db))
        def omit(project):
            return self.edit(project, "hub", source="user-request", avoid=True)
        omit("one")
        self.assertFalse(omit("one")["changed"])
        self.assertEqual(self.rules(), [])
        omit("two")
        first, = self.rules()
        self.assertEqual((first["projects"], first["direction"]), (2, "avoid"))
        self.assertEqual(self.rules(page="flow"), [])
        self.assertEqual(self.rules(scene="management"), [])
        self.edit("one", "hub", source="user-request")
        self.assertFalse(self.rules())
        self.edit("two", "hub")
        new, = self.rules()
        self.assertEqual((new["id"], new["direction"]), (first["id"], "prefer"))
        omit("two")
        omit("one")
        self.assertTrue(self.edit("two")["retracted"])
        self.assertFalse(self.rules())

    def test_recent_window_combines_negative_and_legacy_votes_after_rollback(self):
        self.edit("one", "layers")
        self.edit("two", "layers")
        # A pre-2.2 installation has only the legacy table.
        self.db.executescript("DROP TRIGGER revision_replace_extended; DROP TABLE revision_extended;")
        self.assertEqual(self.rules()[0]["projects"], 2)
        self.assertFalse(learning.table_exists(self.db, "revision_extended"))
        for p in ("3", "4", "5"):
            self.edit(p, "layers", source="user-request", avoid=True)
        self.assertEqual(self.rules()[0]["direction"], "avoid")
        # The legacy reader must not count a negative as an endorsement.
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM revision_choices").fetchone()[0], 2)
        self.edit("6", "flow")
        self.edit("7", "hub")
        self.assertEqual(self.rules()[0]["projects"], 3)
        self.edit("8", "layers")
        self.assertFalse(self.rules())
        with self.db:
            # An old writer replaces project 4 while unaware of the additional table.
            self.db.execute("INSERT INTO revision_choices(project,scene,page_type,aspect,choice)"
                            " VALUES(?, 'release', 'architecture', 'architecture', 'flow')",
                            (learning.project_digest(self.db, "4"),))
        self.edit("5", "flow")
        rule, = self.rules()
        self.assertEqual((rule["choice"], rule["projects"], rule["observed_projects"]), ("flow", 3, 5))
        self.edit("4", "deployment", source="user-edit")
        with self.db:
            self.assertTrue(learning.forget(self.db, rule["id"]))
        for table in ("revision_choices", "revision_extended"):
            self.assertEqual(self.db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_scoped_negative_overrides_general_while_other_profiles_remain_empty(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                os.environ, ENTERPRISE_PPT_LIBRARY=str(Path(tmp) / "test.db")):
            parser = personal_library.parser()
            def run(*args, who="first"):
                return personal_library.run(parser.parse_args(["--profile", who, *args]))
            scope = ["--scene", "presales", "--page-type", "product"]
            for p in ("one", "two"):
                args = ["observe", "--project", p, "--aspect", "composition", "--choice", "grid",
                        "--source", "user-request"]
                run(*args, *scope[:2])
                run(*args, *scope, "--avoid")
            row = run("recall", *scope)
            avoid, = row["learned"]
            self.assertEqual(avoid["direction"], "avoid")
            self.assertIn("避免", avoid["text"])
            self.assertEqual(run("recall", *scope[:2])["learned"][0]["direction"], "prefer")
            self.assertNotIn("learned", run("recall", *scope, who="other"))
            out = Path(row["edition"]["path"])
            self.assertIn(avoid["text"], out.read_text(encoding="utf-8"))
            self.assertTrue(run("forget", "--id", avoid["id"])["deleted"])
            self.assertNotIn(avoid["text"], out.read_text(encoding="utf-8"))
            self.assertEqual(run("recall", *scope)["learned"][0]["direction"], "prefer")

    def test_same_project_revisions_are_one_vote_and_retraction_is_immediate(self):
        self.edit("same", "flow")
        self.edit("same", "layers")
        self.assertFalse(self.edit("same", "layers")["changed"])
        self.assertEqual(self.rules(), [])
        self.edit("other", "layers")
        rule, = self.rules()
        self.assertEqual((rule["choice"], rule["projects"], rule["observed_projects"]), ("layers", 2, 2))
        self.edit("same", "flow")
        self.assertEqual(self.rules(), [])
        self.edit("same", "layers")
        self.assertTrue(self.edit("other")["retracted"])
        self.assertFalse(self.edit("other")["retracted"])
        self.assertEqual(self.rules(), [])

    def test_recent_projects_win_and_retries_do_not_refresh_the_oldest(self):
        for index, choice in enumerate(("layers", "layers", "layers", "flow", "flow"), start=1):
            self.edit(str(index), choice)
        rule, = self.rules()
        self.assertEqual((rule["choice"], rule["projects"], rule["observed_projects"]), ("layers", 3, 5))
        self.edit("1", "layers")
        self.edit("6", "flow")
        newer, = self.rules()
        self.assertEqual((newer["choice"], newer["projects"], newer["observed_projects"]), ("flow", 3, 5))
        self.assertEqual(newer["id"], rule["id"])
        self.edit("7", "hub")
        self.edit("8", "hub")
        self.assertEqual(self.rules()[0]["choice"], "flow")
        self.edit("9", "layers")
        self.assertEqual(self.rules(), [])

    def test_specific_scopes_and_scoped_forget(self):
        for project in ("one", "two"):
            self.edit(project, "balanced", page=None, aspect="density")
            self.edit(project, "detailed", aspect="density")
            self.edit(project, "concise", scene="经营复盘", aspect="density")
        self.assertEqual(self.rules()[0]["choice"], "detailed")
        self.assertEqual(self.rules(page="flow")[0]["choice"], "balanced")
        self.assertEqual(self.rules(page=None)[0]["choice"], "balanced")
        self.assertEqual(self.rules(scene="review")[0]["choice"], "concise")
        self.assertEqual(self.rules(scene="customer name outside taxonomy"), [])
        self.assertEqual(len(learning.read(self.db, all_scopes=True)), 3)
        scope = self.rules()[0]["id"]
        # Historical evidence outside the current window must be erased as well.
        for i in range(6):
            self.edit(str(i), "detailed", aspect="density")
        with self.db:
            self.assertTrue(learning.forget(self.db, scope))
            self.assertFalse(learning.forget(self.db, scope))
        self.edit("new", "detailed", aspect="density")
        self.assertEqual(self.rules()[0]["choice"], "balanced")
        self.assertEqual(self.rules(scene="review")[0]["choice"], "concise")

    def test_other_person_empty_and_project_identifier_never_stored(self):
        other = self.database()
        for p in ("/private/Example Company/Deck A", "second"):
            self.edit(p, "flow")
            self.edit(p, "layers", db=other)
        self.assertEqual(self.rules()[0]["choice"], "flow")
        self.assertEqual(learning.read(other, "现场发布", "架构图")[0]["choice"], "layers")
        self.assertNotIn("Example Company", "\n".join(self.db.iterdump()))
        hashes = lambda db: {row[0] for row in db.execute("SELECT project FROM revision_choices")}
        self.assertFalse(hashes(self.db) & hashes(other))

    def test_only_catalogued_evidence_is_persisted(self):
        for bad in ({"choice": "写入原文"}, {"choice": "layers", "page": "XX客户的页"},
                    {"choice": "layers", "scene": "某公司会议"}, {"choice": "layers", "aspect": "地址"}):
            with self.assertRaises(ValueError):
                self.edit("p", **bad)
        self.assertFalse(learning.table_exists(self.db))
        self.edit("p", "沿业务或数据流向呈现架构", scene="RELEASE", page="架构图", aspect="架构表达")
        self.edit("pq", "flow")
        self.assertEqual(self.rules()[0]["choice"], "flow")
        self.assertIn("layers", learning.catalog()["aspects"]["architecture"]["choices"])

    def test_reject_unverified_visual_choices_and_preserve_legacy_inputs(self):
        catalog = learning.catalog()
        self.assertEqual(set(catalog["source_required_for"]), {"typography", "image-ratio"})
        self.assertEqual(set(catalog["sources"]), {"user-edit", "user-request", "user-selection"})
        for aspect, choice in (("字体搭配", "serif-title"), ("图文比例", "image-led")):
            with self.assertRaisesRegex(ValueError, "--source"):
                self.edit("first", choice, aspect=aspect)
        for aspect, choice in (("composition", "image-left"), ("palette", "light"),
                               ("typography", "sans"), ("image-ratio", "equal")):
            for source in ("ai", "template", "unknown", ""):
                with self.assertRaisesRegex(ValueError, "--source"):
                    self.edit("first", choice, aspect=aspect, source=source)
        self.assertFalse(learning.table_exists(self.db))
        # A 2.0 observation and a newer one still contribute to the same rule.
        self.edit("first", "image-left", aspect="composition")
        self.edit("second", "image-left", aspect="composition", source="user-edit")
        self.assertEqual(self.rules()[0]["projects"], 2)

    def test_visual_votes_are_independent_and_only_final_choices_affect_the_edition(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                os.environ, ENTERPRISE_PPT_LIBRARY=str(Path(folder) / "test.db")):
            parser = personal_library.parser()
            scope = ["--scene", "行业售前", "--page-type", "产品页"]

            def run(*args, profile="alice"):
                return personal_library.run(parser.parse_args(["--profile", profile, *args]))

            def observe(project, aspect, choice, source):
                return run("observe", "--project", project, *scope, "--aspect", aspect,
                           "--choice", choice, "--source", source)

            choices = {"composition": "image-left", "palette": "light",
                       "typography": "serif-title", "image-ratio": "image-led"}
            for aspect, choice in choices.items():
                observe("draft", aspect, choice, "user-selection")
                self.assertFalse(observe("draft", aspect, choice, "user-edit")["changed"])
            self.assertNotIn("learned", run("recall", *scope))
            self.assertIsNone(run("edition")["path"])
            for aspect, choice in choices.items():
                observe("independent", aspect, choice, "user-request")
            result = run("recall", *scope)
            self.assertEqual({item["aspect"]: item["choice"] for item in result["learned"]}, choices)
            self.assertNotIn("learned", run("recall", *scope, profile="bob"))
            self.assertNotIn("learned", run("recall", "--scene", "行业售前", "--page-type", "封面"))
            path = Path(result["edition"]["path"])
            text = path.read_text(encoding="utf-8")
            self.assertIn("标题用衬线字体，正文用无衬线字体", text)
            self.assertIn("图比文字占用更多版面", text)
            self.assertNotIn("independent", text)
            observe("draft", "图文比例", "equal", "user-edit")
            self.assertNotIn("图比文字占用更多版面", path.read_text(encoding="utf-8"))
            run("retract", "--project", "draft", *scope, "--aspect", "字体搭配")
            remaining = run("recall", *scope)["learned"]
            self.assertEqual({item["aspect"] for item in remaining}, {"palette", "composition"})
            self.assertNotIn("衬线字体", path.read_text(encoding="utf-8"))

    def test_old_or_empty_database_does_not_create_learning_tables_on_read(self):
        self.db.execute("CREATE TABLE entries (id TEXT PRIMARY KEY, note TEXT)")
        self.db.execute("INSERT INTO entries VALUES ('explicit', 'keep')")
        self.db.commit()
        self.assertEqual(learning.read(None, all_scopes=True), [])
        self.assertEqual(learning.read(self.db, all_scopes=True), [])
        self.assertFalse(self.edit("unknown")["retracted"])
        self.assertFalse(learning.forget(self.db, "explicit"))
        self.assertFalse(learning.table_exists(self.db))
        self.edit("p", "layers")
        self.assertEqual(self.db.execute("SELECT note FROM entries").fetchone()[0], "keep")


if __name__ == "__main__":
    unittest.main()
