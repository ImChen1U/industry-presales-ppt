#!/usr/bin/env python3
"""只读检查指定演示页的原生文字和连接符。退出码 0 无提示，1 需复核，2 无法检查。"""
import argparse
import json
import sys
import zipfile
from collections import Counter, defaultdict
from xml.etree import ElementTree as ET

if __package__:
    from .inspect_pptx import Deck, child, local, text_in
else:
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


def check(deck, page, labels, expected_arrows=()):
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
    named, directions = defaultdict(list), set()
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
            if name:
                named[name].append(ident)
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
            directions.update(arrow_pairs(connector, start, end))

    for source, target in expected_arrows:
        if not source.strip() or not target.strip() or source == target:
            raise ValueError("请提供两个不同且非空的对象名")
        if len(named[source]) != 1 or len(named[target]) != 1:
            code = "missing_or_ambiguous_node"
        else:
            a, b = named[source][0], named[target][0]
            if (a, b) in directions and (b, a) not in directions:
                continue
            if (a, b) in directions:
                code = "both_directions"
            elif (b, a) in directions:
                code = "reversed_arrow"
            else:
                code = "missing_arrow"
        issues.append({"code": code, "source": source, "target": target})


    missing = [s for s in dict.fromkeys(labels) if not any("".join(s.split()) in t for t in texts)]
    if not texts:
        issues.append({"code": "no_native_text", "hint": "未检出形状或表格单元格中的原生文字"})
    if counts["pictures"] and (not labels or missing or len(texts) < 2):
        hint = "请人工核对关键节点是否只出现在图片中"
        if not labels:
            hint += "。可用 --expect-label 指定关键节点文字再检查"
        issues.append({"code": "check_pictures", "hint": hint})
    return {"page": page, "status": "review" if issues or missing else "ok", "counts": counts,
            "missing_labels": missing, "issues": issues,
            "scope": "仅查所选页对象、端点引用与指定直连的显式箭头。装饰线可不绑定。未核验视觉、业务真实性或实机拖动效果。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck")
    parser.add_argument("--page", type=int, required=True, help="从 1 开始的演示顺序")
    parser.add_argument("--expect-label", action="append", default=[], help="可重复，去空白后在单个形状或单元格内查找")
    parser.add_argument("--expect-arrow", nargs=2, action="append", default=[], metavar=("起点", "终点"),
                        help="用选择窗格中两个唯一对象名核对单向直连，可重复")
    args = parser.parse_args()
    try:
        with zipfile.ZipFile(args.deck) as archive:
            report = check(Deck(archive), args.page, args.expect_label, args.expect_arrow)
    except (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, zipfile.BadZipFile) as exc:
        report = {"status": "error", "error": str(exc)}
    sys.stdout.buffer.write((json.dumps(report, ensure_ascii=False) + "\n").encode("utf-8"))
    return {"ok": 0, "review": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
