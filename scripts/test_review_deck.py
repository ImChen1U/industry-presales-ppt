"""Deployment tests use only published examples or synthetic data in temporary files."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
import zipfile

if __package__:
    from . import review_deck as rd
else:
    import review_deck as rd

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT/"assets"/"architecture-examples.pptx"
ALT = ROOT/"assets"/"architecture-variants.pptx"
FIX = ROOT/"evals"/"fixtures"
PLAN = json.loads((FIX/"architecture-review.json").read_text(encoding="utf-8"))
ALT_PLAN = json.loads((FIX/"variant-review.json").read_text(encoding="utf-8"))


def defect(out, mode):
    with zipfile.ZipFile(MAIN) as z, zipfile.ZipFile(out, "w") as dest:
        for name in z.namelist():
            raw = z.read(name)
            if name == "ppt/slides/slide2.xml":
                xml = ET.fromstring(raw)
                if mode == "move":
                    node = next(obj for obj in xml.findall(".//{*}sp")
                                if obj.find(".//{*}cNvPr").get("name") == "一厂质检结果")
                    node.find("./{*}spPr/{*}xfrm/{*}off").set("x", "-30000000")
                else:
                    tree = xml.find("./{*}cSld/{*}spTree")
                    tree.remove(tree.findall("./{*}cxnSp")[mode])
                raw = ET.tostring(xml)
            dest.writestr(name, raw)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)/"copy.pptx"

    def test_examples_pass_with_finite_claims(self):
        for path, items, count in [(MAIN, PLAN, 8), (ALT, ALT_PLAN, 3)]:
            r = rd.review(path, items, include_profile=True, expected=count)
            self.assertEqual(r["status"], "checked", r["findings"])
            self.assertEqual(r["profile"]["slide_count"], count)
            self.assertEqual(r["visual_check"], "not_performed")
            self.assertEqual(sum(x["expected_arrows"] for x in r["pages"]), 21 if count==8 else 9)

    def test_move_an_attached_node_off_page(self):
        defect(self.p, "move")
        r = rd.review(self.p, PLAN, before=MAIN, only=[1])
        issues = {item['code']: item for item in r['findings']}
        self.assertEqual(issues['out_of_bounds']['object'], "一厂质检结果")
        self.assertEqual(issues['outside_edit_scope']['page'], 2)
        self.assertEqual(r["pages"][1]["plan"], "ok")
        self.assertEqual(r['status'], 'review')
        self.assertNotIn("outside_edit_scope", {x["code"] for x in rd.review(self.p, PLAN, before=MAIN, only=[2])["findings"]})

    def test_each_required_link_is_independently_checked(self):
        for k in range(5):
            with self.subTest(k=k):
                defect(self.p, k)
                result = rd.review(self.p, PLAN)
                missing = [i for i in result["findings"] if i["code"] == "missing_arrow"]
                self.assertEqual([i["page"] for i in missing], [2])
                self.assertTrue(missing[0]["source"] and missing[0]["target"])

    def test_unchecked_and_partial_input(self):
        partial = rd.review(MAIN, PLAN[:1], expected=7)
        codes = {x['code'] for x in partial['findings']}
        self.assertTrue({'wrong_page_count', 'unverified_arrows'} <= codes)
        with self.assertRaises(ValueError):
            rd.review(MAIN, only=[1])
        with self.assertRaises(ValueError):
            rd.review(MAIN, before=MAIN, only=[99])
        with self.assertRaises(ValueError):
            rd.review(MAIN, protect_images=True)

    def test_image_reference_compared_by_bytes_and_crop(self):
        class Slide:
            slides=['s']
            parts={'m'}
            def __init__(self, blob=b"png", pos="0", name="image"):
                self.blob, self.pos, self.name = blob, pos, name
            def relationships(self, part):
                return [(self.name, 'image', 'm')]
            def digest(self, part):
                return self.blob
            def xml(self, part):
                return ET.fromstring(f'<s><pic><blipFill><blip embed="{self.name}"/><srcRect l="{self.pos}"/></blipFill></pic></s>')
        self.assertEqual(rd.original_pictures(Slide(), 1), rd.original_pictures(Slide(name="rId4"), 1))
        self.assertNotEqual(rd.original_pictures(Slide(), 1), rd.original_pictures(Slide(pos="20"), 1))
        self.assertNotEqual(rd.original_pictures(Slide(), 1), rd.original_pictures(Slide(blob=b"other"), 1))

    def test_page_scope_does_not_ignore_protected_changes(self):
        defect(self.p, "move")
        first = rd.review(self.p, PLAN, pages=[1])
        self.assertEqual(first["status"], "checked")
        self.assertEqual([item["page"] for item in first["pages"]], [1])
        restricted = rd.review(self.p, PLAN, pages=[1], before=MAIN, only=[1])
        self.assertIn("outside_edit_scope", [i["code"] for i in restricted["findings"]])
        self.assertEqual(rd.review(ALT, ALT_PLAN[1:2], pages=[2])["status"], "checked")
        with self.assertRaises(ValueError):
            rd.review(ALT, ALT_PLAN[1:2], pages=[3])
        with self.assertRaises(ValueError):
            rd.review(ALT, pages=[4])

    def test_cli_exit_codes(self):
        def cli(*args):
            return subprocess.run([sys.executable, "-B", ROOT/"scripts"/"review_deck.py", *args], capture_output=True)
        self.assertEqual(cli(ALT,"--pages",FIX/"variant-review.json").returncode, 0)
        self.assertEqual(cli(MAIN).returncode, 1)
        self.p.write_bytes(b"not a pptx")
        self.assertEqual(cli(self.p).returncode, 2)
        self.assertEqual(cli(ALT,"--keep-images").returncode, 2)


if __name__ == "__main__":
    unittest.main()
