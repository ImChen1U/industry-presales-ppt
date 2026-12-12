#!/usr/bin/env python3
"""只读检查指定演示页的原生文字和连接符。退出码 0 无提示，1 需复核，2 无法检查。"""
import argparse
import json
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

if __package__:
    from .diagram_plan import VIEWS, plan_pages
    from .inspect_pptx import Deck, child, local, text_in
else:
    from diagram_plan import VIEWS, plan_pages
    from inspect_pptx import Deck, child, local, text_in


def walk(tree, grouped=False):
    """只遍历页面对象，避开图片描述、扩展元数据和兼容分支的重复内容。"""
    for node in tree:
        tag = local(node.tag)
        if tag in {"sp", "grpSp", "graphicFrame", "pic", "cxnSp", "AlternateContent"}:
            yield node, tag, grouped
            if tag == "grpSp":
                yield from walk(node, True)


def number(node, key):
    value = node.get(key, "") if node is not None else ""
    if value.isascii() and value.isdecimal() and len(value) <= 10 and int(value) <= 4294967295:
        return int(value)
    return None


def arrow_pairs(node, start, end):
    """Only explicit, directional OOXML arrowheads count. A diamond or line has no direction."""
    line = node.find("./{*}spPr/{*}ln")
    if line is None:
        return
    for tag, pair in (("tailEnd", (start, end)), ("headEnd", (end, start))):
        marker = child(line, tag)
        if marker is not None and marker.get("type") in ("arrow", "triangle", "stealth"):
            yield pair


def check(deck, page, labels, expected_arrows=(), *, complete=False):
    if not 1 <= page <= len(deck.slides):
        raise ValueError(f"页码超出范围，共 {len(deck.slides)} 页")
    if any(not label.strip() for label in labels):
        raise ValueError("预期文字不能为空")
    slide = deck.xml(deck.slides[page - 1])
    content = child(slide, "cSld")
    tree = child(content, "spTree") if content is not None else None
    if tree is None:
        raise ValueError("所选页缺少图形树")

    counts = dict(shapes=0, text_shapes=0, tables=0, text_cells=0, groups=0,
                  grouped_text=0, pictures=0, connectors=0, anchored_connectors=0)
    ids = Counter()
    named, directions, names = defaultdict(list), set(), {}
    connectors, texts, issues = [], [], []
    for node, tag, grouped in walk(tree):
        if tag == "AlternateContent":
            issues.append({"code": "alternate_content", "hint": "已跳过兼容分支，请在编辑器核对对象"})
            continue
        nv = next((n for n in node if local(n.tag).startswith("nv")), None)
        ident = number(child(nv, "cNvPr"), "id") if nv is not None else None
        if ident is not None:
            ids[ident] += 1
        if ident is not None and tag != "cxnSp":
            name = child(nv, "cNvPr").get("name")
            if name and name.strip():
                names[ident] = name.strip()
                named[names[ident]].append(ident)
        if tag == "grpSp":
            counts["groups"] += 1
        elif tag == "pic":
            counts["pictures"] += 1
        elif tag == "cxnSp":
            connectors.append((ident, child(nv, "cNvCxnSpPr") if nv is not None else None, node))
        elif tag == "sp" or tag == "graphicFrame":
            if tag == "sp":
                counts["shapes"] += 1
                bodies = [child(node, "txBody")]
            else:
                table = node.find("./{*}graphic/{*}graphicData/{*}tbl")
                if table is None:
                    continue
                counts["tables"] += 1
                bodies = table.findall("./{*}tr/{*}tc/{*}txBody")
            for body in bodies:
                text = "".join(text_in(body).split()) if body is not None else ""
                if text:
                    texts.append(text)
                    counts["text_shapes" if tag == "sp" else "text_cells"] += 1
                    if grouped:
                        counts["grouped_text"] += 1

    counts["connectors"] = len(connectors)
    for ident, props, connector in connectors:
        before = len(issues)
        for end in ("stCxn", "endCxn"):
            anchor = child(props, end) if props is not None else None
            target = number(anchor, "id")
            if anchor is None:
                code = "unanchored"
            elif target is None or target == ident or ids[target] != 1:
                code = "invalid_reference"
            elif number(anchor, "idx") is None:
                code = "invalid_site_index"
            else:
                continue
            issues.append({"code": code, "connector": ident, "end": end, "target": target})
        if len(issues) == before:
            counts["anchored_connectors"] += 1
            start = number(child(props, "stCxn"), "id")
            end = number(child(props, "endCxn"), "id")
            pairs = list(arrow_pairs(connector, start, end))
            directions.update(pairs)
            if complete and len(pairs) > 1:
                issues.append({"code": "double_headed_arrow", "connector": ident})

    expected_arrows = list(expected_arrows)
    expected = {tuple(pair) for pair in expected_arrows} if complete else set()
    for source, target in expected_arrows:
        if not source.strip() or not target.strip() or source == target:
            raise ValueError("请提供两个不同且非空的对象名")
        if len(named[source]) != 1 or len(named[target]) != 1:
            code = "missing_or_ambiguous_node"
        else:
            a, b = named[source][0], named[target][0]
            if (a, b) in directions and ((b, a) not in directions or (target, source) in expected):
                continue
            if (a, b) in directions:
                code = "both_directions"
            elif (b, a) in directions:
                code = "reversed_arrow"
            else:
                code = "missing_arrow"
        issues.append({"code": code, "source": source, "target": target})

    if complete:
        # A diagram that contains extra arrows may assert a link unsupported by the source.
        for a, b in sorted(directions):
            source, target = names.get(a), names.get(b)
            if (source, target) not in expected and (target, source) not in expected:
                issues.append({"code": "unplanned_arrow", "source": source or a, "target": target or b})
        native = set(texts)
        missing = [s for s in dict.fromkeys(labels) if "".join(s.split()) not in native]
    else:
        missing = [s for s in dict.fromkeys(labels) if not any("".join(s.split()) in t for t in texts)]
    if not texts:
        issues.append({"code": "no_native_text", "hint": "未检出形状或表格单元格中的原生文字"})
    if counts["pictures"] and (not labels or missing or len(texts) < 2):
        hint = "请人工核对关键节点是否只出现在图片中"
        if not labels and not complete:
            hint += "。可用 --expect-label 指定关键节点文字再检查"
        issues.append({"code": "check_pictures", "hint": hint})
    return {"page": page, "status": "review" if issues or missing else "ok", "counts": counts,
            "missing_labels": missing, "issues": issues,
            "scope": "仅查所选页对象、端点引用与指定直连的显式箭头。装饰线可不绑定。未核验视觉、业务真实性或实机拖动效果。"}


def check_plan(deck, items):
    """Audit an authored plan, without guessing missing requirements from the finished file."""
    rows = []
    for item, plan in zip(items, plan_pages(items, "audit")):
        page = plan["page"]
        if page > len(deck.slides):
            raise ValueError(f"清单第 {page} 页不存在，演示稿共 {len(deck.slides)} 页")
        labels, arrows = plan.get("labels", []), plan.get("arrows", [])
        kind = item.get("relation", "").strip()
        if not (labels or arrows) and (kind not in VIEWS or item.get("locked")):
            rows.append({"page": page, "status": "skip", "issues": [], "missing_labels": []})
            continue
        report = check(deck, page, labels, arrows, complete=True)
        issues = report["issues"]
        if not labels and kind in VIEWS:
            issues.append({"code": "labels_not_planned", "hint": "请从材料列出必须保留的原生文字"})
        if kind in ("flow", "handoff", "loop", "dependency") and not arrows:
            issues.append({"code": "arrows_not_planned", "hint": "请核对直连清单或人工确认无箭头的表达"})
        if kind in VIEWS and plan["status"] in ("check_source", "review_gap", "review_exception"):
            issues.append({"code": plan["status"]})
        if report["missing_labels"]:
            issues.append({"code": "missing_labels", "labels": report["missing_labels"]})
        report.update(expected_labels=len(labels), expected_arrows=len(arrows),
                      status="review" if issues else "ok")
        rows.append(report)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--page", type=int, help="从 1 开始的演示顺序")
    selection.add_argument("--pages", type=Path, help="按制稿前的 JSON 清单逐页核对标签和直连")
    parser.add_argument("--expect-label", action="append", default=[], help="可重复，去空白后在单个形状或单元格内查找")
    parser.add_argument("--expect-arrow", nargs=2, action="append", default=[], metavar=("起点", "终点"),
                        help="用选择窗格中两个唯一对象名核对单向直连，可重复")
    args = parser.parse_args()
    if args.pages and (args.expect_label or args.expect_arrow):
        parser.error("--pages 使用清单内的 labels 和 arrows，不能另传单页检查项")
    try:
        with zipfile.ZipFile(args.deck) as archive:
            deck = Deck(archive)
            if args.pages:
                pages = check_plan(deck, json.loads(args.pages.read_text(encoding="utf-8-sig")))
                status = "review" if any(p["status"] == "review" for p in pages) else "ok"
                report = {"status": status, "pages": pages,
                          "checked_pages": sum(p["status"] != "skip" for p in pages)}
            else:
                report = check(deck, args.page, args.expect_label, args.expect_arrow)
    except (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, zipfile.BadZipFile) as exc:
        report = {"status": "error", "error": str(exc)}
    sys.stdout.buffer.write((json.dumps(report, ensure_ascii=False) + "\n").encode("utf-8"))
    return {"ok": 0, "review": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
