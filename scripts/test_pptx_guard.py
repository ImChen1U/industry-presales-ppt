#!/usr/bin/env python3
"""Five fixture groups for package diagnostics; fixtures are not Office UI tests."""
from pathlib import Path
import tempfile
import sys
sys.dont_write_bytecode = True
import unittest
import warnings
import xml.etree.ElementTree as ET
import zipfile

from pptx_guard import inspect_pptx, exit_code

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def rels(*items):
    root = ET.Element("Relationships", xmlns=PKG)
    for rid, kind, target, *mode in items:
        attrs = dict(Id=rid, Type=R + "/" + kind, Target=target)
        if mode:
            attrs["TargetMode"] = mode[0]
        ET.SubElement(root, "Relationship", attrs)
    return ET.tostring(root)


def xml(kind, body=""):
    return ('<p:' + kind + ' xmlns:p="' + P + '" xmlns:r="' + R + '" xmlns:a="' + A + '">' + body + '</p:' + kind + '>').encode()


def fixture():
    shape = '<p:cSld><p:spTree><p:sp><p:nvSpPr><p:cNvPr id="2" name="Text"/></p:nvSpPr></p:sp></p:spTree></p:cSld>'
    return {
        "[Content_Types].xml": ('<Types xmlns="' + CT + '"><Default Extension="xml" ContentType="application/xml"/><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/></Types>').encode(),
        "_rels/.rels": rels(("r1", "officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": xml("presentation", '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="m"/></p:sldMasterIdLst><p:notesMasterIdLst><p:notesMasterId r:id="n"/></p:notesMasterIdLst><p:sldIdLst><p:sldId id="256" r:id="s1"/><p:sldId id="257" r:id="s2"/></p:sldIdLst>'),
        "ppt/_rels/presentation.xml.rels": rels(("s1", "slide", "slides/slide1.xml"), ("s2", "slide", "slides/slide2.xml"), ("m", "slideMaster", "slideMasters/master.xml"), ("n", "notesMaster", "notesMasters/master.xml")),
        "ppt/slides/slide1.xml": xml("sld", shape),
        "ppt/slides/slide2.xml": xml("sld", shape),
        "ppt/slides/_rels/slide1.xml.rels": rels(("layout", "slideLayout", "../slideLayouts/layout.xml"), ("note", "notesSlide", "../notesSlides/note.xml"), ("web", "hyperlink", "https://example.invalid/page", "External")),
        "ppt/slides/_rels/slide2.xml.rels": rels(("layout", "slideLayout", "../slideLayouts/layout.xml")),
        "ppt/slideLayouts/layout.xml": xml("sldLayout"),
        "ppt/slideLayouts/_rels/layout.xml.rels": rels(("master", "slideMaster", "../slideMasters/master.xml")),
        "ppt/slideMasters/master.xml": xml("sldMaster", '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="layout"/></p:sldLayoutIdLst>'),
        "ppt/slideMasters/_rels/master.xml.rels": rels(("layout", "slideLayout", "../slideLayouts/layout.xml"), ("theme", "theme", "../theme/theme.xml")),
        "ppt/notesMasters/master.xml": xml("notesMaster"),
        "ppt/notesMasters/_rels/master.xml.rels": rels(("theme", "theme", "../theme/theme.xml")),
        "ppt/notesSlides/note.xml": xml("notes"),
        "ppt/notesSlides/_rels/note.xml.rels": rels(("slide", "slide", "../slides/slide1.xml"), ("master", "notesMaster", "../notesMasters/master.xml")),
        "ppt/theme/theme.xml": ('<a:theme xmlns:a="' + A + '"/>').encode(),
    }


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "fixture.pptx"

    def tearDown(self):
        self.tmp.cleanup()

    def scan(self, parts, duplicate=None, **kwargs):
        with zipfile.ZipFile(self.path, "w") as archive:
            for name, content in parts.items():
                archive.writestr(name, content)
            if duplicate:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr(duplicate, parts[duplicate])
        before = self.path.read_bytes()
        result = inspect_pptx(self.path, **kwargs)
        self.assertEqual(self.path.read_bytes(), before, "Read-only guard mutated input")
        return result

    @staticmethod
    def codes(report):
        return {f["code"] for f in report["findings"]}

    def test_valid_package_cross_slide_ids_and_external_link(self):
        for strict in (False, True):
            with self.subTest(strict=strict):
                parts = fixture()
                if strict:
                    parts = {k: v.replace(P.encode(), b"http://purl.oclc.org/ooxml/presentationml/main").replace(R.encode(), b"http://purl.oclc.org/ooxml/officeDocument/relationships") for k, v in parts.items()}
                report = self.scan(parts)
                self.assertEqual(report["status"], "pass", report)
                self.assertEqual(report["slide_count"], 2)
                self.assertIn("external_relationship", self.codes(report))
                self.assertEqual(report["native_powerpoint_check"], "not_performed")
                self.assertEqual(exit_code(report), 0)

    def test_nested_shape_and_relationship_id_collisions(self):
        parts = fixture()
        parts["ppt/slides/slide1.xml"] = xml("sld", '<p:cSld><p:spTree><p:sp><p:cNvPr id="2"/></p:sp><p:grpSp><p:sp><p:cNvPr id="2"/></p:sp></p:grpSp></p:spTree></p:cSld>')
        rel = "ppt/slides/_rels/slide1.xml.rels"
        parts[rel] = rels(("layout", "slideLayout", "../slideLayouts/layout.xml"), ("layout", "hyperlink", "https://example.invalid", "External"))
        report = self.scan(parts)
        self.assertTrue({"duplicate_shape_id", "duplicate_relationship_id"} <= self.codes(report))
        duplicate = next(f for f in report["findings"] if f["code"] == "duplicate_shape_id")
        self.assertEqual(duplicate["part"], "ppt/slides/slide1.xml")
        self.assertEqual(exit_code(report), 1)

    def test_missing_resource_and_undefined_xml_reference(self):
        parts = fixture()
        parts["ppt/slides/slide2.xml"] = xml("sld", '<p:cSld><p:spTree><p:pic><a:blip r:embed="unlisted"/></p:pic></p:spTree></p:cSld>')
        parts["ppt/slides/_rels/slide2.xml.rels"] = rels(("layout", "slideLayout", "../slideLayouts/layout.xml"), ("image", "image", "../media/missing.png"))
        report = self.scan(parts)
        self.assertTrue({"missing_target", "undefined_relationship"} <= self.codes(report))
        self.assertEqual(exit_code(report), 1)

    def test_unregistered_notes_master_and_broken_layout_chain(self):
        parts = fixture()
        parts["ppt/notesMasters/imported.xml"] = parts["ppt/notesMasters/master.xml"]
        parts["ppt/notesMasters/_rels/imported.xml.rels"] = parts["ppt/notesMasters/_rels/master.xml.rels"]
        parts["ppt/notesSlides/_rels/note.xml.rels"] = rels(("slide", "slide", "../slides/slide1.xml"), ("master", "notesMaster", "../notesMasters/imported.xml"))
        report = self.scan(parts)
        self.assertEqual(report["status"], "pass_with_warnings", report)
        self.assertIn("unregistered_notes_master", self.codes(report))
        self.assertEqual(exit_code(report), 0)
        self.assertEqual(exit_code(report, True), 1)
        # Restoring the relationship resolves this finding without asserting Office compatibility.
        parts["ppt/notesSlides/_rels/note.xml.rels"] = fixture()["ppt/notesSlides/_rels/note.xml.rels"]
        self.assertNotIn("unregistered_notes_master", self.codes(self.scan(parts)))
        parts["ppt/slideLayouts/_rels/layout.xml.rels"] = rels(("master", "slideMaster", "../slideMasters/missing.xml"))
        self.assertEqual(exit_code(self.scan(parts)), 1)

    def test_bad_packages_content_types_paths_and_limits(self):
        mutations = {
            "malformed_xml": lambda p: p.update({"ppt/slides/slide2.xml": b"<broken>"}),
            "missing_content_type": lambda p: p.update({"ppt/media/picture.png": b"fixture"}),
            "invalid_relationship_target": lambda p: p.update({"ppt/slides/_rels/slide2.xml.rels": rels(("layout", "slideLayout", "../../../escape.xml"))}),
            "forbidden_dtd": lambda p: p.update({"ppt/slides/slide2.xml": b'<!DOCTYPE x [<!ENTITY x "example">]><x/>'}),
        }
        for expected, mutate in mutations.items():
            with self.subTest(expected=expected):
                parts = fixture()
                mutate(parts)
                report = self.scan(parts)
                self.assertIn(expected, self.codes(report))
                self.assertEqual(exit_code(report), 1)
        self.assertIn("duplicate_zip_part", self.codes(self.scan(fixture(), duplicate="ppt/slides/slide1.xml")))
        self.assertEqual(exit_code(self.scan(fixture(), max_entries=2)), 2)
        self.path.write_bytes(b"not a ZIP")
        self.assertEqual(exit_code(inspect_pptx(self.path)), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
