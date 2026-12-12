"""Offline, in-memory checks against the distributed sample and small geometry fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET
import zipfile

if __package__:
    from . import layout_check as lc
else:
    import layout_check as lc

SAMPLE = Path(__file__).resolve().parents[1] / "assets" / "architecture-examples.pptx"


def pose(x, y, w, h, attrs="", children=""):
    return (f'<xfrm {attrs}><off x="{x}" y="{y}"/><ext cx="{w}" cy="{h}"/>'
            f'{children}</xfrm>')


def shape(name, x=40000, y=40000, w=90000, h=60000, *, fill="", text="标题",
          size=1400, attrs="", hidden=False):
    return (f'<sp><nvSpPr><cNvPr name="{name}" id="{len(name)}" hidden="{int(hidden)}"/></nvSpPr>'
            f'<spPr>{pose(x,y,w,h,attrs)}<prstGeom prst="rect"/>{fill}</spPr>'
            f'<txBody><p><r><rPr sz="{size}"/><t>{text}</t></r></p></txBody></sp>')


class MemoryDeck:
    def __init__(self, *contents, size=True):
        self.slides = [str(i) for i in range(len(contents))]
        self.xmls = {"main": '<presentation><sldSz cx="600000" cy="400000"/></presentation>'
                     if size else '<presentation/>'}
        for key, nodes in zip(self.slides, contents):
            self.xmls[key] = f'<sld><cSld><spTree>{nodes}</spTree></cSld></sld>'
        self.parts = self.xmls
        self.links = {"": (("r", "officeDocument", "main"),)}

    def xml(self, part):
        return ET.fromstring(self.xmls[part])

    def relationships(self, part):
        return self.links.get(part, ())


class LayoutTests(unittest.TestCase):
    def check(self, nodes, **options):
        return lc.check_layout(MemoryDeck(nodes), 1, **options)["issues"]

    def test_gallery_and_real_off_slide_node(self):
        with zipfile.ZipFile(SAMPLE) as source:
            deck = lc.Deck(source)
            self.assertEqual(len(deck.slides), 8)
            for page in range(1, 9):
                self.assertFalse(lc.check_layout(deck, page)["issues"], page)
            report = lc.profile(deck)
            self.assertEqual(report["size_pt"], [960,540])
            self.assertTrue(report["masters"])
            self.assertTrue(any(v["colors"].get("accent1") for v in report["themes"].values()))
            self.assertIn("Microsoft YaHei", report["fonts"])
            self.assertIn("145DE0", report["explicit_colors"])
            self.assertTrue(any(x["pages"] == 8 for x in report["left_edges_pct"]))
            json.dumps(report, allow_nan=False)
            part = deck.slides[1]
            slide = deepcopy(deck.xml(part))
            original = deck.xml
            deck.xml = lambda p: slide if p == part else original(p)
            item = next(s for s in slide.findall(".//{*}sp")
                        if s.find(".//{*}cNvPr").get("name") == "一厂质检结果")
            item.find("./{*}spPr/{*}xfrm/{*}off").set("x", "-30000000")
            issues = lc.check_layout(deck, 2)["issues"]
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0]["object"], "一厂质检结果")
            self.assertEqual(issues[0]["code"], "out_of_bounds")
            self.assertEqual(issues[0]["severity"], "error")
            self.assertTrue(issues[0]["outside"])

    def test_background_and_paint_order(self):
        label = shape("标题")
        back = shape("背景",0,0,600000,400000,text="",fill='<solidFill><srgbClr val="FFFFFF"/></solidFill>')
        self.assertEqual(self.check(back+label), [])
        self.assertEqual(self.check(label+back)[0]["code"], "covered_text")
        self.assertFalse(self.check(label+back.replace('/></solidFill>', '><alpha val="0"/></srgbClr></solidFill>')))
        self.assertFalse(self.check(label+shape("隐藏",hidden=True)))
        self.assertEqual(self.check(label+shape("副标题"))[0]["code"], "text_overlap")
        self.assertFalse(self.check(label+shape("副标题",x=130000)))

    def test_group_coordinates_and_flip(self):
        group = pose(100000,100000,300000,240000,'flipH="1"',
                     '<chOff x="1000000" y="300000"/><chExt cx="600000" cy="240000"/>')
        def wrapped(x):
            return f'<grpSp><grpSpPr>{group}</grpSpPr>{shape("子节点",x,310000)}</grpSp>'
        self.assertFalse(self.check(wrapped(1210000)))
        self.assertEqual(self.check(wrapped(1850000))[0]["code"], "out_of_bounds")
        self.assertEqual(self.check('<grpSp>'+shape("未定位")+'</grpSp>')[0]["code"], "geometry_unresolved")

    def test_rotation_and_hidden_objects(self):
        self.assertFalse(self.check(shape("竖排", 510000, 80000, 130000, 30000, attrs='rot="5400000"')))
        self.assertEqual(self.check(shape("边缘", 510000, 80000, 130000, 30000))[0]["code"], "out_of_bounds")
        self.assertFalse(self.check(shape("隐藏",x=-400000,hidden=True)))

    def test_placeholder_inherits_layout(self):
        slide = '<sp><nvSpPr><nvPr><ph idx="4"/></nvPr></nvSpPr><txBody><p><r><t>题</t></r></p></txBody></sp>'
        deck = MemoryDeck(slide)
        deck.links["0"] = (("r","slideLayout","layout"),)
        deck.xmls["layout"] = ('<sldLayout><cSld><spTree>' + slide.replace('<txBody>',
                                '<spPr>'+pose(0,0,200000,80000)+'</spPr><txBody>') + '</spTree></cSld></sldLayout>')
        self.assertFalse(lc.check_layout(deck,1)["issues"])

    def test_type_and_review_hints(self):
        small = shape("图注",size=1050)
        self.assertEqual(self.check(small)[0]["pt"],10.5)
        self.assertFalse(self.check(small,min_pt=10))
        self.assertFalse(self.check(shape("无字",size=300,text="")))
        self.assertFalse(self.check(shape("继承",size=300).replace('sz="300"', '')))
        for value in [-1, float("inf"), float("nan")]:
            with self.assertRaises(ValueError):
                self.check(small,min_pt=value)
        deck = MemoryDeck(small,size=False)
        self.assertEqual(lc.check_layout(deck,1)["issues"][0]["code"],"unknown_canvas")
        with self.assertRaises(ValueError):
            lc.check_layout(deck,0)

    def test_runs_compare_geometry_without_keeping_text(self):
        nodes = shape("标记",text="不要输出这句话")
        report = lc.profile(MemoryDeck(nodes,nodes,nodes,nodes,shape("另式",x=200000)))
        self.assertEqual(report["repeated_runs"],[{"first":1,"last":4}])
        self.assertNotIn("不要输出这句话",json.dumps(report,ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
