#!/usr/bin/env python3
"""Review one finished PPTX against a source-based plan, before any visual sign-off."""
import argparse
from collections import Counter
from pathlib import Path
import json
import sys
import zipfile
from xml.etree import ElementTree as ET

sys.dont_write_bytecode = True
if __package__:
    from . import diagram_check, inspect_pptx, layout_check, pptx_guard
else:
    import diagram_check, inspect_pptx, layout_check, pptx_guard


def original_pictures(deck, index):
    """Embedded picture content + crop, independent of media filenames and shape IDs."""
    part = deck.slides[index - 1]
    rels = {rid: target for rid, kind, target in deck.relationships(part) if kind == "image"}
    result, unresolved = Counter(), 0
    for pic in deck.xml(part).iterfind(".//{*}pic"):
        sources = []
        for node in pic.iter():
            if inspect_pptx.local(node.tag) not in ("blip", "svgBlip"):
                continue
            rid = next((value for key, value in node.attrib.items()
                        if inspect_pptx.local(key) == "embed"), None)
            if rid in rels and rels[rid] in deck.parts:
                sources.append(deck.digest(rels[rid]).hex())
        if not sources:
            unresolved += 1
            continue
        rect = pic.find(".//{*}srcRect")
        crop = tuple(rect.get(k, "0") if rect is not None else "0" for k in "ltrb")
        result[(tuple(sorted(sources)), crop)] += 1
    return result, unresolved


def check_changes(old, new, allowed, keep_pictures):
    if allowed and not all(1 <= i <= len(old.slides) for i in allowed):
        raise ValueError("允许改动的页码须在原稿范围内")
    diff = inspect_pptx.compare(old, new)
    alerts = []
    if len(old.slides) != len(new.slides):
        alerts.append(dict(code="slide_count_changed", old=len(old.slides), new=len(new.slides)))
    for item in diff["pages"]:
        i, j = item["old_page"], item["new_page"]
        if i != j:
            alerts.append(dict(code="page_mapping_changed", old_page=i, new_page=j))
        elif allowed and i not in allowed:
            alerts.append(dict(code="outside_edit_scope", page=i, parts=item["changed_parts"]))
    if allowed and diff["unassigned_changes"]:
        alerts.append(dict(code="check_shared_parts", parts=diff["unassigned_changes"]))
    matched = 0
    if keep_pictures:
        for i in range(1, len(old.slides) + 1):
            a, unresolved = original_pictures(old, i)
            b, _ = original_pictures(new, i) if i <= len(new.slides) else (Counter(), 0)
            if unresolved:
                alerts.append(dict(code="unresolved_picture", page=i, count=unresolved))
            matched += sum((a & b).values())
            if a - b:
                alerts.append(dict(code="picture_missing_or_recropped", page=i, count=sum((a - b).values())))
        if not matched and not alerts:
            alerts.append(dict(code="no_embedded_picture_in_source"))
    return dict(issues=alerts, changed_pages=diff["pages"],
                matched_pictures=matched if keep_pictures else None)


def review(path, items=None, *, min_pt=12, before=None, only=(), protect_images=False,
           expected=None, include_profile=False, pages=()):
    if (only or protect_images) and before is None:
        raise ValueError("保护原图或限制修改页时，需要 --before 原稿")
    if expected is not None and expected < 1:
        raise ValueError("总页数须为正数")
    integrity = pptx_guard.inspect_pptx(path)
    out = {"package": integrity["status"], "sha256": integrity["input_sha256"],
           "status": "incomplete", "findings": [], "pages": [],
           "visual_check": "not_performed", "plan": "supplied" if items is not None else "not_supplied"}
    for item in integrity["findings"]:
        if item["severity"] != "INFO":
            out["findings"].append(dict(area="package", **item))
    if pptx_guard.exit_code(integrity):
        return out
    with zipfile.ZipFile(path) as archive:
        deck = inspect_pptx.Deck(archive)
        if not deck.slides:
            raise ValueError("未读到可检查的页面")
        if expected and len(deck.slides) != expected:
            out["findings"].append(dict(area="brief", code="wrong_page_count",
                                        expected=expected, actual=len(deck.slides)))
        selected = sorted(set(pages)) if pages else list(range(1, len(deck.slides)+1))
        if not all(type(i) is int and 1 <= i <= len(deck.slides) for i in selected):
            raise ValueError("要审阅的页码超出成稿范围")
        out["slide_count"] = len(deck.slides)
        if pages and items is not None:
            diagram_check.plan_pages(items, "audit")
            items = [item for item in items if item["page"] in selected]
            if not items:
                raise ValueError("指定页与清单没有交集，请检查页码")
        plan = diagram_check.check_plan(deck, items) if items is not None else []
        by_page = {row["page"]: row for row in plan}
        for page in selected:
            layout = layout_check.check_layout(deck, page, min_pt)
            row = by_page.get(page, {})
            planned = row.get("status", "not_supplied")
            arrows = row.get("expected_arrows", 0)
            checks = [dict(area="layout", page=page, **issue) for issue in layout["issues"]]
            checks += [dict(area="diagram", page=page, **issue) for issue in row.get("issues", ())]
            if planned in ("skip", "not_supplied"):
                # Data-bearing arrows merit review. A decorative rule does not imply a flow.
                page_xml = deck.xml(deck.slides[page - 1])
                if any(any(inspect_pptx.local(m.tag) in ("tailEnd", "headEnd") and
                           m.get("type") in ("triangle", "arrow", "stealth") for m in node.iter())
                       for node in page_xml.iterfind(".//{*}cxnSp")):
                    checks.append(dict(page=page, area="diagram", code="unverified_arrows"))
            out["pages"].append(dict(page=page, layout=layout["status"], plan=planned,
                                     expected_arrows=arrows, findings=len(checks)))
            out["findings"].extend(checks)
        if include_profile:
            out["profile"] = layout_check.profile(deck)
        if before:
            if pptx_guard.exit_code(pptx_guard.inspect_pptx(before)):
                raise ValueError("请先检查原稿的文件结构")
            with zipfile.ZipFile(before) as source:
                changes = check_changes(inspect_pptx.Deck(source), deck, set(only), protect_images)
                out["findings"].extend(dict(area="preserve", **x) for x in changes.pop("issues"))
                out["comparison"] = changes
    out["status"] = "review" if out["findings"] else "checked"
    out["next"] = ("先复核提示，按获准范围修正并复查。" if out["findings"] else "") + \
        "另看最终渲染，核对事实、未标注关系和实际阅读顺序。"
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pptx", type=Path)
    p.add_argument("--page", type=int, action="append", default=[], help="只审指定页的版面与关系，可重复，文件完整性仍查全稿")
    p.add_argument("--pages", type=Path, help="来自原材料的结构关系清单")
    p.add_argument("--expect-count", type=int, help="含封面和结束页的总页数")
    p.add_argument("--min-pt", type=float, default=12)
    p.add_argument("--profile", action="store_true")
    p.add_argument("--before", type=Path, help="原始 PPTX，按页序核对")
    p.add_argument("--only-page", type=int, action="append", default=[], help="原稿中允许修改的页，可重复")
    p.add_argument("--keep-images", action="store_true", help="核对同页嵌入图内容与裁切")
    args = p.parse_args()
    try:
        items = None
        if args.pages:
            items = json.loads(args.pages.read_text(encoding="utf-8-sig"))
            if not isinstance(items, list) or not items:
                raise ValueError("清单应为非空数组")
        report = review(args.pptx, items, min_pt=args.min_pt, before=args.before,
                        only=args.only_page, protect_images=args.keep_images,
                        expected=args.expect_count, include_profile=args.profile, pages=args.page)
    except (ValueError, OSError, KeyError, ET.ParseError, zipfile.BadZipFile, RuntimeError) as exc:
        p.error(str(exc))
    sys.stdout.buffer.write((json.dumps(report, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))
    return {"checked":0, "review":1, "incomplete":2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
