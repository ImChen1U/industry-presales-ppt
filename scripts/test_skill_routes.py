#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("skill_routes.py").resolve()
ROUTES = {
    "outline": [[]], "diagram": [[]], "review": [[]],
    "proposal": [["qifei-proposal-v2"]],
    "theme": [["theme-factory"]],
    "style-preview": [["huashu-design", "ppt-visual"]],
    "layout": [["ppt-visual"]],
    "native": [["ppt-master", "pptx"]],
    "template": [["pptx-from-layouts", "ppt-master"]],
    "edit": [["pptx", "ppt-master"]],
    "browser-edit": [["dashi-ppt"]],
    "live-edit": [["presentations:Presentations"]],
    "motion": [["motion-design"], ["pptx-motion-lite"]],
    "illustration": [["imagegen"]],
}


class RouteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / "codex"),
                        PYTHONIOENCODING="ascii")

    def skill(self, directory, name):
        directory.mkdir(parents=True)
        path = directory / "SKILL.md"
        path.write_text(f"---\nname: '{name}' # installed name\n---\n", encoding="utf-8")
        return str(path)

    def cli(self, *args):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], env=self.env,
                                cwd=self.root, check=True, capture_output=True)
        return json.loads(result.stdout.decode("utf-8"))

    def stage(self, task, *args):
        return self.cli("choose", task, *args)["stages"][0]

    def test_static_catalog(self):
        tasks = self.cli("list")["tasks"]
        self.assertEqual({t["task"]: [s["candidates"] for s in t["stages"]] for t in tasks}, ROUTES)
        self.assertIn("可编辑", next(t for t in tasks if t["task"] == "native")["purpose"])

    def test_aliases_and_ordered_alternatives(self):
        huashu = self.skill(self.root / "plug-ins" / "visual" / "skills" / "preview",
                            "huashu-design:huashu-design")
        ppt_visual = self.skill(self.root / "local" / "ppt-visual", "PPT Visual")
        roots = ["--root", self.root / "missing", "--root", self.root / "local",
                 "--root", self.root / "plug-ins"]
        stage = self.stage("style-preview", *roots)
        self.assertEqual(stage["selected"]["entrypoint"], huashu)
        self.assertEqual(stage["fallbacks"][0]["entrypoint"], ppt_visual)
        self.assertEqual(stage["fallbacks"][1]["skill"], "industry-presales-ppt")
        self.assertEqual(stage["capability_status"], "unverified")

    def test_missing_preferred_and_overlapping_roots(self):
        preferred = self.skill(self.root / "one" / "ppt-master", "ppt-master")
        self.skill(self.root / "two" / "ppt-master", "ppt-master")
        stage = self.stage("template", "--root", self.root / "one" / "ppt-master",
                           "--root", self.root / "one", "--root", self.root / "two")
        self.assertEqual(stage["selected"]["entrypoint"], preferred)
        self.assertEqual(stage["candidates"][0]["status"], "missing")
        self.assertEqual([s["skill"] for s in stage["fallbacks"]], ["industry-presales-ppt"])

    def test_use_default_roots_or_explicit_roots(self):
        master = self.skill(self.root / "codex" / "skills" / "ppt-master", "ppt-master")
        visual = self.skill(self.root / ".agents" / "skills" / "ppt-visual", "ppt-visual")
        image = self.skill(self.root / "codex" / "skills" / ".system" / "imagegen", "imagegen")
        self.assertEqual(self.stage("native")["selected"]["entrypoint"], master)
        self.assertEqual(self.stage("layout")["selected"]["entrypoint"], visual)
        self.assertEqual(self.stage("illustration")["selected"]["entrypoint"], image)
        stage = self.stage("native", "--root", self.root / "missing")
        self.assertEqual(stage["selected"]["status"], "built-in")
        self.assertTrue(Path(stage["selected"]["entrypoint"]).is_file())
        self.assertEqual(stage["capability_status"], "unverified")

    def test_qifei_needs_explicit_license_for_each_invocation(self):
        qifei = self.skill(self.root / "qifei-proposal-v2", "qifei-proposal-v2")
        stage = self.stage("proposal", "--root", self.root, "--qifei-allowed")
        self.assertEqual(stage["selected"]["entrypoint"], qifei)
        stage = self.stage("proposal", "--root", self.root)
        self.assertEqual(stage["selected"]["status"], "built-in")
        self.assertEqual(stage["candidates"][0]["status"], "found")
        self.assertIn("PolyForm Noncommercial", stage["candidates"][0]["condition"])
        self.assertFalse(stage["candidates"][0]["use_authorized"])

    def test_motion_uses_independent_stages(self):
        executor = self.skill(self.root / "effects", "pptx-motion-lite")
        def stages():
            return self.cli("choose", "motion", "--root", self.root)["stages"]
        plan, execute = stages()
        self.assertEqual([plan["role"], execute["role"]], ["plan", "execute"])
        self.assertEqual(plan["selected"]["status"], "built-in")
        self.assertEqual(execute["selected"]["entrypoint"], executor)
        planner = self.skill(self.root / "motion-design", "motion-design")
        self.assertEqual([s["selected"]["entrypoint"] for s in stages()], [planner, executor])

    def test_design_is_available_with_or_without_a_producer(self):
        empty = self.cli("choose", "native")
        self.skill(self.root / "codex" / "skills" / "ppt-master", "ppt-master")
        native = self.cli("choose", "native")
        self.assertNotEqual(native["stages"][0]["selected"], empty["stages"][0]["selected"])
        self.assertEqual(native["visual_review"], empty["visual_review"])
        for key in ("design", "review"):
            self.assertTrue(Path(native["visual_review"][key]).is_file())

    def test_visual_scope_preserves_locked_and_nonvisual_work(self):
        for task, scope in (("edit", "local"), ("live-edit", "local"), ("template", "template"),
                            ("style-preview", "compare"), ("native", "compose"), ("motion", "playback")):
            self.assertEqual(self.cli("choose", task)["visual_review"]["scope"], scope)
        self.assertNotIn("visual_review", self.cli("choose", "proposal"))

    def test_deck_review_uses_source_plan_and_respects_scope(self):
        pages = SCRIPT.parents[1]/"evals"/"fixtures"/"architecture-review.json"
        result = self.cli("choose","native","--pages",pages, "--offline")
        step = result["deck_review"]
        self.assertEqual(step["pages_file"], str(pages))
        self.assertTrue(all(Path(step[k]).is_file() for k in ("guide","entry","pairs","profile")))
        self.assertNotIn("deck_review", self.cli("choose","outline","--offline"))
        self.assertNotIn("pairs",self.cli("choose","edit","--offline")["deck_review"])
        self.assertIn("deck_review",self.cli("choose","review","--offline"))

    def test_browser_format_and_host_checks(self):
        dashi = self.skill(self.root / "design-bundle" / "skills" / "editor", "Dashi PPT")
        browser = self.stage("browser-edit", "--root", self.root)
        self.assertEqual(browser["selected"]["entrypoint"], dashi)
        self.assertIn("Dashi 原稿", browser["verify"])
        for task in ("live-edit", "illustration"):
            stage = self.stage(task, "--root", self.root / "empty")
            self.assertEqual(stage["selected"]["status"], "check-host")
            self.assertIsNone(stage["selected"]["entrypoint"])
            self.assertIn("host_check", stage["selected"])
            self.assertEqual(stage["fallbacks"][0]["status"], "built-in")
            self.assertEqual(stage["capability_status"], "unverified")
        host = self.skill(self.root / "host" / "deck-tools", "Presentations")
        live = self.stage("live-edit", "--root", self.root / "host")
        self.assertEqual(live["selected"]["entrypoint"], host)
        self.assertEqual(live["capability_status"], "unverified")


if __name__ == "__main__":
    unittest.main()
