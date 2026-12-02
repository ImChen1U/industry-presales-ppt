"""Regression tests for automatic PPT preferences, using only synthetic choices."""
import argparse
import sqlite3
import unittest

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

    def edit(self, project, choice=None, scene="现场发布", page="架构图", aspect="architecture", db=None):
        if db is None:
            db = self.db
        args = ["observe" if choice is not None else "retract", "--project", project,
                "--scene", scene, "--aspect", aspect]
        if page:
            args.extend(["--page-type", page])
        if choice is not None:
            args.extend(["--choice", choice])
        with db:
            db.execute("BEGIN IMMEDIATE")
            return learning.write(db, self.parser.parse_args(args))

    def rules(self, scene="release", page="architecture"):
        return learning.read(self.db, scene, page)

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
