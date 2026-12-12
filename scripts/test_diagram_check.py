"""检查命令行输出和读取边界。测试包只含检查所需的 XML。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


SCRIPT = Path(__file__).with_name("diagram_check.py")
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
GROUP = """<p:grpSp><p:nvGrpSpPr><p:cNvPr id="2"/></p:nvGrpSpPr>
<p:sp><p:nvSpPr><p:cNvPr id="3"/><p:cNvSpPr txBox="1"/></p:nvSpPr>
<p:txBody><a:p><a:r><a:t>运维</a:t></a:r><a:r><a:t> 工作台</a:t></a:r></a:p></p:txBody></p:sp></p:grpSp>"""
TABLE = """<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="4"/></p:nvGraphicFramePr>
<a:graphic><a:graphicData><a:tbl><a:tr>
<a:tc><a:txBody><a:p><a:r><a:t>采集</a:t></a:r></a:p></a:txBody></a:tc>
<a:tc><a:txBody><a:p><a:r><a:t>存储</a:t></a:r></a:p></a:txBody></a:tc>
</a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>"""
PIC = '<p:pic><p:nvPicPr><p:cNvPr id="6" descr="资产归属"/></p:nvPicPr></p:pic>'


def line(anchors):
    return (f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="5"/><p:cNvCxnSpPr>{anchors}'
            '</p:cNvCxnSpPr></p:nvCxnSpPr></p:cxnSp>')


class DiagramTests(unittest.TestCase):
    def run_check(self, objects, *labels, page=2, code=0):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "测试稿.pptx"
            with zipfile.ZipFile(path, "w") as package:
                package.writestr("_rels/.rels", f'<Relationships><Relationship Id="p" Type="{R}/officeDocument" '
                                 'Target="ppt/presentation.xml"/></Relationships>')
                package.writestr("ppt/presentation.xml", f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>'
                                 '<p:sldId r:id="s2"/><p:sldId r:id="s1"/></p:sldIdLst></p:presentation>')
                package.writestr("ppt/_rels/presentation.xml.rels", '<Relationships>' + ''.join(
                    f'<Relationship Id="s{i}" Type="{R}/slide" Target="slides/slide{i}.xml"/>' for i in (1, 2)
                ) + '</Relationships>')
                package.writestr("ppt/slides/slide1.xml", f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><p:cSld>'
                                 f'<p:spTree>{objects}</p:spTree></p:cSld></p:sld>')
                # 这个部件不能解析。只看第二页时不应读取它。
                package.writestr("ppt/slides/slide2.xml", "<!DOCTYPE sld><sld/>")
            before = path.read_bytes()
            command = [sys.executable, "-B", SCRIPT, path, "--page", str(page)]
            for label in labels:
                command.extend(["--expect-label", label])
            # 宿主的默认输出编码不应破坏中文 JSON 和退出码。
            result = subprocess.run(command, encoding="utf-8", capture_output=True,
                                    env=dict(os.environ, PYTHONIOENCODING="ascii"))
            self.assertEqual(before, path.read_bytes())
            self.assertEqual(code, result.returncode, result.stderr or result.stdout)
            self.assertEqual(result.stderr, "")
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], ("ok", "review", "error")[code])
            return report

    def test_order_group_table_and_forward_anchor_references(self):
        connector = line('<a:stCxn id="3" idx="0"/><a:endCxn id="4" idx="1"/>')
        report = self.run_check(connector + GROUP + TABLE + PIC, "运维工作台", "采集")
        self.assertEqual(report["page"], 2)
        self.assertEqual(report["missing_labels"], [])
        self.assertNotIn("存储", str(report))
        self.assertNotIn("资产归属", str(report))
        self.assertEqual(report["counts"], dict(shapes=1, text_shapes=1, groups=1, grouped_text=1,
                         tables=1, text_cells=2, pictures=1, connectors=1, anchored_connectors=1))

    def test_layers_without_arrows(self):
        report = self.run_check(GROUP + TABLE)
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["counts"]["connectors"], 0)

    def test_picture_description_is_not_a_node(self):
        report = self.run_check(PIC, "资产归属", code=1)
        self.assertEqual(report["missing_labels"], ["资产归属"])
        self.assertEqual({i["code"] for i in report["issues"]}, {"no_native_text", "check_pictures"})

    def test_picture_without_expected_labels_requires_review_even_with_native_text(self):
        report = self.run_check(GROUP + TABLE + PIC, code=1)
        self.assertEqual([i["code"] for i in report["issues"]], ["check_pictures"])
        self.assertIn("人工核对", report["issues"][0]["hint"])
        self.assertIn("--expect-label", report["issues"][0]["hint"])

    def test_label_does_not_span_cells_or_objects(self):
        report = self.run_check(GROUP + TABLE, "采集存储", "工作台采集", "存储", code=1)
        self.assertEqual(report["missing_labels"], ["采集存储", "工作台采集"])

    def test_missing_and_unknown_anchor(self):
        report = self.run_check(GROUP + line('<a:endCxn id="99" idx="0"/>'), code=1)
        self.assertEqual(report["issues"], [
            dict(code="unanchored", connector=5, end="stCxn", target=None),
            dict(code="invalid_reference", connector=5, end="endCxn", target=99)])
        self.assertEqual(report["counts"]["anchored_connectors"], 0)

    def test_duplicate_reference_and_malformed_site(self):
        report = self.run_check(GROUP * 2 + TABLE + line('<a:stCxn id="3" idx="0"/><a:endCxn id="4"/>'), code=1)
        self.assertEqual([i["code"] for i in report["issues"]], ["invalid_reference", "invalid_site_index"])

    def test_unreadable_or_invalid_selection(self):
        for page in (0, 1, 3):
            with self.subTest(page=page):
                self.assertIn("error", self.run_check(GROUP, page=page, code=2))
        self.run_check(GROUP, " ", code=2)


if __name__ == "__main__":
    unittest.main()
