import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

if __package__:
    from .diagram_plan import VIEWS, plan_pages
else:
    from diagram_plan import VIEWS, plan_pages

ROOT = Path(__file__).resolve().parents[1]


class DiagramPlanTests(unittest.TestCase):
    def cli(self, *args):
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.check_output([sys.executable, str(ROOT / "scripts/skill_routes.py"),
                                           "choose", *args, "--root", tmp])
        return json.loads(out)

    def test_new_work_gets_a_decision_before_production(self):
        for task in ("native", "layout", "browser-edit", "proposal", "style-preview",
                     "outline", "diagram", "template", "review"):
            step = self.cli(task)["diagram_plan"]
            self.assertEqual(step["scope"], {"template": "template", "review": "audit"}.get(task,"plan"))
            for resource in ("guide", "gallery", "editable_examples"):
                self.assertTrue(Path(step[resource]).is_file())
            if task == "outline":
                self.assertIn("只拟提纲", step["action"])
        for task in ("motion","illustration","theme"):
            self.assertNotIn("diagram_plan", self.cli(task))

    def test_compares_proposed_visual_with_main_question(self):
        path = ROOT / "evals/fixtures/diagram-pages.json"
        results = self.cli("outline", "--pages", path)["diagram_plan"]["pages"]
        self.assertEqual([r["status"] for r in results],
                         ["review_gap", "verify", "direct", "preserve", "check_source"])
        self.assertEqual([r["example"] for r in results[:2]], [2,3])
        self.assertEqual(self.cli("review", "--pages", path)["diagram_plan"]["pages"][0]["scope"], "audit")
        for task in ("edit","live-edit"):
            pages = self.cli(task, "--pages", path)["diagram_plan"]["pages"]
            self.assertTrue(all(r["status"] == "preserve" for r in pages))

    def test_no_fabricated_diagram(self):
        for rel in VIEWS:
            item = {"relation": rel, "page": 1}
            self.assertEqual(plan_pages([item], "plan")[0]["status"], "check_source")
            item["basis"] = "资料甲第2页"
            self.assertEqual(plan_pages([item], "plan")[0]["status"], "candidate")
            item["exception"] = "本页只放原始凭据"
            self.assertEqual(plan_pages([item], "plan")[0]["status"], "review_exception")

    def test_browser_local_preserves_pages_and_dashi_route(self):
        path = ROOT / "evals/fixtures/diagram-pages.json"
        original = self.cli("browser-edit", "--pages", path)
        self.assertEqual(original["visual_review"]["scope"], "compose")
        self.assertEqual(original["diagram_plan"]["pages"][0]["status"], "review_gap")
        local = self.cli("browser-edit", "--local", "--pages", path)
        self.assertEqual(local["task"], "browser-edit")
        self.assertEqual(local["stages"], original["stages"])
        for key in ("diagram_plan", "visual_review"):
            self.assertEqual(local[key]["scope"], "local")
        pages = local["diagram_plan"]["pages"]
        self.assertEqual(len(pages), len(original["diagram_plan"]["pages"]))
        self.assertTrue(all(r["status"] == "preserve" for r in pages))

    def test_local_flag_is_exclusive_to_browser_edit(self):
        for task in ("native", "review", "edit"):
            with self.subTest(task=task):
                result = subprocess.run([sys.executable, ROOT / "scripts/skill_routes.py", "choose",
                                         task, "--local"], capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn(b"--local", result.stderr)
                self.assertIn(b"browser-edit", result.stderr)

    def test_preserve_even_when_diagram_would_fit(self):
        item = {"page": 2, "basis":"既有链路", "relation":"dependency", "visual":"list", "locked":True}
        self.assertEqual(plan_pages([item], "template")[0]["status"],"preserve")

    def test_keeps_explicit_requirements_and_rejects_malformed_ones(self):
        item = {"page":1, "relation":"flow", "basis":"交接表第 2 行",
                "labels":["甲","乙"], "arrows":[["甲","乙"]]}
        row = plan_pages([item], "plan")[0]
        self.assertEqual(row["labels"], item["labels"])
        self.assertEqual(row["arrows"], item["arrows"])
        for change in ({"labels":"名称"}, {"labels":[" "]}, {"labels":[False]},
                       {"arrows":"甲乙"}, {"arrows":["甲乙"]}, {"arrows":[["甲"]]},
                       {"arrows":[["甲"," 甲"]]}, {"arrows":[["甲",2]]},
                       {"arrows":[["甲","乙"],["甲","乙"]]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan_pages([{**item,**change}], "plan")

    def test_invalid_plan_cannot_silently_skip_checks(self):
        for pages in ([], {}, [{"page":True}], [{"page":1},{"page":1}],
                      [{"page":1,"locked":"false"}], [{"page":1,"relation":"typo"}],
                      [{"page":1,"lock":True}], [{"page":1,"basis":[]}]):
            with self.assertRaises(ValueError):
                plan_pages(pages, "plan")


class GalleryTests(unittest.TestCase):
    def test_native_examples_match_recommendations(self):
        import zipfile
        if __package__:
            from .diagram_check import Deck, check
        else:
            from diagram_check import Deck, check
        with zipfile.ZipFile(ROOT / "assets/architecture-examples.pptx") as archive:
            deck = Deck(archive)
            examples = {v[-1] for v in VIEWS.values() if v[-1]}
            self.assertEqual(examples, set(range(1, len(deck.slides)+1)))
            for page, key, expected in [(1,'统一入口',0), (2,'集团质量中心',5), (3,'电话通知',3),
                                       (4,'订单服务',4), (5,'联合目录',4), (6,'交班人',0),
                                       (7,'资产管理',0), (8,'东部园区',5)]:
                report = check(deck, page, [key])
                self.assertEqual(report['status'], 'ok', report)
                self.assertEqual(report['counts']['anchored_connectors'],expected)
                if page == 6:
                    self.assertEqual(report['counts']['text_cells'],20)
        self.assertTrue((ROOT/'references/architecture-gallery.jpg').is_file())

    def test_named_arrow_in_native_example(self):
        import zipfile
        if __package__:
            from .diagram_check import Deck, check
        else:
            from diagram_check import Deck, check
        with zipfile.ZipFile(ROOT/"assets/architecture-examples.pptx") as archive:
            deck = Deck(archive)
            src, dest = '一厂质检结果','集团质量中心'
            self.assertEqual(check(deck, 2, [], [(src,dest)])['status'], 'ok')
            for a,b,reason in [(dest,src,'reversed_arrow'),(src,'三厂质检结果','missing_arrow'),
                               (src,'未知节点','missing_or_ambiguous_node')]:
                self.assertEqual(check(deck,2,[],[(a,b)])['issues'][0]['code'],reason)
