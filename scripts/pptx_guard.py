#!/usr/bin/env python3
"""Read-only PPTX package guard. No network, repair, rendering, or Office automation.

A clean report proves only the checks implemented here, not full OOXML schema
conformance or native PowerPoint compatibility. JSON output is optional.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import posixpath
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

VERSION = "1.0.0"
REL_NS = {
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "http://purl.oclc.org/ooxml/officeDocument/relationships",
}
PML_NS = {
    "http://schemas.openxmlformats.org/presentationml/2006/main",
    "http://purl.oclc.org/ooxml/presentationml/main",
}
MAX_ENTRIES = 30000
MAX_PART_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024


def split_tag(tag):
    return tag[1:].split("}", 1) if tag.startswith("{") else ("", tag)


def local(tag):
    return split_tag(tag)[1]


def owner_of_relationship_part(name):
    if name == "_rels/.rels":
        return ""
    folder, filename = posixpath.split(name)
    if posixpath.basename(folder) != "_rels" or not filename.endswith(".rels"):
        return None
    return posixpath.join(posixpath.dirname(folder), filename[:-5])


def internal_target(owner, target):
    """Resolve a relationship URI within a ZIP; never access filesystem targets."""
    uri = urllib.parse.urlsplit(target)
    if uri.scheme or uri.netloc or uri.query:
        raise ValueError("Internal relationship has a scheme, host, or query")
    path = urllib.parse.unquote(uri.path)
    if "\\" in path or "\x00" in path:
        raise ValueError("Invalid path separator or NUL")
    if not path:
        if owner and uri.fragment:
            return owner
        raise ValueError("Empty internal target")
    combined = path.lstrip("/") if path.startswith("/") else posixpath.join(posixpath.dirname(owner), path)
    stack = []
    for item in combined.split("/"):
        if item in ("", "."):
            continue
        if item == "..":
            if not stack:
                raise ValueError("Relationship target escapes package root")
            stack.pop()
        else:
            stack.append(item)
    if not stack:
        raise ValueError("Relationship target is not a part")
    return "/".join(stack)


def inspect_pptx(path, *, max_entries=MAX_ENTRIES, max_part_bytes=MAX_PART_BYTES,
                 max_total_bytes=MAX_TOTAL_BYTES):
    path = Path(path)
    report = {
        "validator_version": VERSION, "input_name": path.name,
        "input_sha256": None, "status": "incomplete", "complete": False,
        "slide_count": 0, "findings": [],
        "native_powerpoint_check": "not_performed", "visual_check": "not_performed",
        "editability_check": "not_performed",
        "scope": "Static package checks only; not full schema validation or proof of PowerPoint compatibility.",
    }
    findings = report["findings"]

    def issue(severity, code, part, message, **extra):
        findings.append(dict(severity=severity, code=code, part=part,
                             message=message, **extra))

    def finish(complete=True):
        report["complete"] = complete
        report["counts"] = {s: sum(f["severity"] == s for f in findings)
                            for s in ("ERROR", "WARN", "INFO")}
        report["status"] = ("incomplete" if not complete else "fail" if report["counts"]["ERROR"]
                            else "pass_with_warnings" if report["counts"]["WARN"] else "pass")
        return report

    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        report["input_sha256"] = digest.hexdigest()
        with zipfile.ZipFile(path) as archive:
            entries = [i for i in archive.infolist() if not i.is_dir()]
            if (len(entries) > max_entries or sum(i.file_size for i in entries) > max_total_bytes
                    or any(i.file_size > max_part_bytes for i in entries)):
                issue("ERROR", "resource_limit", "", "Package exceeds configured read limits; scan was not completed")
                return finish(False)
            counts = Counter(i.filename for i in entries)
            for name, count in counts.items():
                if count > 1:
                    issue("ERROR", "duplicate_zip_part", name, "Duplicate ZIP entry", count=count)
            data = {}
            for info in entries:
                name = info.filename
                if name.startswith("/") or "\\" in name or any(p in (".", "..") for p in name.split("/")):
                    issue("ERROR", "invalid_part_path", name, "Non-canonical ZIP part path")
                    continue
                # read() verifies each entry's CRC; preserve the first duplicate for diagnostics.
                blob = archive.read(info)
                data.setdefault(name, blob)
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        issue("ERROR", "package_unreadable", "", str(exc))
        return finish(False)

    roots = {}
    for name, blob in data.items():
        if name == "[Content_Types].xml" or name.endswith((".xml", ".rels")):
            if b"<!DOCTYPE" in blob.upper() or b"<!ENTITY" in blob.upper():
                issue("ERROR", "forbidden_dtd", name, "DTD/entity declarations are not accepted by this guard")
                continue
            try:
                roots[name] = ET.fromstring(blob)
            except ET.ParseError as exc:
                issue("ERROR", "malformed_xml", name, str(exc))

    for required in ("[Content_Types].xml", "_rels/.rels"):
        if required not in data:
            issue("ERROR", "missing_required_part", required, "Required package part is missing")

    defaults, overrides = {}, {}
    ct = roots.get("[Content_Types].xml")
    if ct is not None:
        for item in ct:
            kind = local(item.tag)
            key = item.get("Extension", "").lower() if kind == "Default" else item.get("PartName", "")
            if kind == "Override" and key:
                try:
                    key = internal_target("", key)
                except ValueError as exc:
                    issue("ERROR", "invalid_content_type", "[Content_Types].xml", str(exc))
                    continue
            destination = defaults if kind == "Default" else overrides
            if kind not in ("Default", "Override") or not key or not item.get("ContentType"):
                issue("ERROR", "invalid_content_type", "[Content_Types].xml", "Malformed content type declaration")
                continue
            if key in destination:
                issue("ERROR", "duplicate_content_type", "[Content_Types].xml", "Duplicate content type declaration", key=key)
            destination[key] = item.get("ContentType")
        for name in data:
            if name != "[Content_Types].xml" and name not in overrides and posixpath.basename(name).rsplit(".", 1)[-1].lower() not in defaults:
                issue("ERROR", "missing_content_type", name, "No Default or Override content type")
        for name in overrides:
            if name not in data:
                issue("WARN", "stale_content_type", "[Content_Types].xml", "Override names a missing part", related_part=name)

    rels = {}
    for name, root in roots.items():
        if not name.endswith(".rels"):
            continue
        owner = owner_of_relationship_part(name)
        if owner is None:
            issue("ERROR", "invalid_relationship_part", name, "Relationship part has an invalid location")
            continue
        if owner and owner not in data:
            issue("ERROR", "orphan_relationship_part", name, "Relationship owner does not exist", related_part=owner)
        by_id = rels.setdefault(owner, {})
        for item in root:
            rid, target, kind = item.get("Id"), item.get("Target"), item.get("Type", "")
            if not rid or target is None or not kind:
                issue("ERROR", "malformed_relationship", name, "Relationship requires Id, Type and Target")
                continue
            if rid in by_id:
                issue("ERROR", "duplicate_relationship_id", name, "Relationship ID is repeated within one owner", relationship_id=rid)
                continue
            value = dict(type=kind.rsplit("/", 1)[-1], external=item.get("TargetMode") == "External", target=None)
            by_id[rid] = value
            if value["external"]:
                issue("INFO", "external_relationship", name, "External relationship was not fetched", relationship_id=rid)
                continue
            try:
                value["target"] = internal_target(owner, target)
            except ValueError as exc:
                issue("ERROR", "invalid_relationship_target", name, str(exc), relationship_id=rid)
                continue
            if value["target"] not in data:
                issue("ERROR", "missing_target", name, "Internal relationship target does not exist", relationship_id=rid, related_part=value["target"])

    for name, root in roots.items():
        if name.endswith(".rels") or name == "[Content_Types].xml":
            continue
        shape_ids = Counter()
        for node in root.iter():
            for key, value in node.attrib.items():
                if split_tag(key)[0] in REL_NS and value not in rels.get(name, {}):
                    issue("ERROR", "undefined_relationship", name, "XML references an undefined relationship", relationship_id=value)
            namespace, tag = split_tag(node.tag)
            if namespace in PML_NS and tag == "cNvPr" and node.get("id"):
                shape_ids[node.get("id")] += 1
        for shape_id, count in shape_ids.items():
            if count > 1:
                issue("ERROR", "duplicate_shape_id", name, "Shape ID is repeated within this drawing part", shape_id=shape_id, count=count)

    def targets(owner, kind):
        return [r["target"] for r in rels.get(owner, {}).values()
                if r["type"] == kind and not r["external"] and r["target"]]

    def single(owner, kind, required=True, expected_root=None):
        found = targets(owner, kind)
        if len(found) != 1 and (required or found):
            issue("ERROR", "relationship_cardinality", owner, "Expected exactly one " + kind + " relationship", count=len(found))
        for part in found:
            if part in roots and expected_root and local(roots[part].tag) != expected_root:
                issue("ERROR", "wrong_relationship_type", owner, "Target XML root does not match " + kind, related_part=part)
        return found[0] if len(found) == 1 else None

    main = single("", "officeDocument", expected_root="presentation")
    if not main or main not in roots:
        return finish()

    def registered(list_name, kind):
        result = set()
        for parent in roots[main]:
            if local(parent.tag) != list_name:
                continue
            ids = Counter()
            for entry in parent:
                if entry.get("id"):
                    ids[entry.get("id")] += 1
                for key, rid in entry.attrib.items():
                    if split_tag(key)[0] not in REL_NS:
                        continue
                    rel = rels.get(main, {}).get(rid)
                    if rel and rel["type"] != kind:
                        issue("ERROR", "wrong_registration_type", main, "Registered ID uses wrong relationship type", relationship_id=rid)
                    elif rel and rel["target"]:
                        if rel["target"] in result:
                            issue("ERROR", "duplicate_registration", main, "Part registered more than once", related_part=rel["target"])
                        result.add(rel["target"])
            for ident, count in ids.items():
                if count > 1:
                    issue("ERROR", "duplicate_presentation_id", main, "Duplicate ID in " + list_name, identifier=ident)
        return result

    slides = registered("sldIdLst", "slide")
    masters = registered("sldMasterIdLst", "slideMaster")
    note_masters = registered("notesMasterIdLst", "notesMaster")
    report["slide_count"] = len(slides)
    layouts = set()
    for slide in sorted(slides):
        layout = single(slide, "slideLayout", expected_root="sldLayout")
        if layout:
            layouts.add(layout)
        note = single(slide, "notesSlide", required=False, expected_root="notes")
        if note:
            note_master = single(note, "notesMaster", expected_root="notesMaster")
            back = single(note, "slide", expected_root="sld")
            if back and back != slide:
                issue("WARN", "notes_slide_mismatch", note, "Notes backlink differs from its referring slide", related_part=slide)
            if note_master and note_master not in note_masters:
                issue("WARN", "unregistered_notes_master", note,
                      "Notes references a master not registered by the presentation; compatibility concern, not a confirmed repair cause",
                      related_part=note_master)
    for layout in sorted(layouts):
        master = single(layout, "slideMaster", expected_root="sldMaster")
        if master and master not in masters:
            issue("WARN", "unregistered_slide_master", layout, "Layout references a master not registered by the presentation", related_part=master)
        if master and layout not in targets(master, "slideLayout"):
            issue("WARN", "layout_master_mismatch", layout, "Master does not reference this layout", related_part=master)
    for master in sorted(masters | note_masters):
        single(master, "theme", required=True, expected_root="theme")
    referenced = {r["target"] for value in rels.values() for r in value.values() if r["target"]}
    unused_masters = sorted(name for name, root in roots.items()
                            if local(root.tag) in ("sldMaster", "notesMaster") and name not in referenced)
    if unused_masters:
        issue("INFO", "unreferenced_masters", "", "Unreferenced masters were not removed", related_parts=unused_masters)
    return finish()


def exit_code(report, fail_on_warning=False):
    if not report["complete"]:
        return 2
    if report["counts"]["ERROR"] or (fail_on_warning and report["counts"]["WARN"]):
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx", type=Path)
    parser.add_argument("--json", dest="json_path", type=Path, help="Optional report path; PPTX input is never rewritten")
    parser.add_argument("--fail-on-warning", action="store_true")
    args = parser.parse_args(argv)
    if args.json_path:
        same_input = args.json_path.resolve() == args.pptx.resolve()
        if args.json_path.exists() and args.pptx.exists():
            same_input = same_input or args.json_path.samefile(args.pptx)
        if same_input:
            parser.error("JSON output must not overwrite the PPTX input")
    result = inspect_pptx(args.pptx)
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json_path:
        try:
            args.json_path.write_text(rendered + "\n", encoding="utf-8")
        except OSError as exc:
            print("Cannot write JSON report: " + str(exc), file=sys.stderr)
            return 2
    print(rendered)
    return exit_code(result, args.fail_on_warning)


if __name__ == "__main__":
    sys.exit(main())
