#!/usr/bin/env python3
"""List named slide objects and compare PPTX packages. Use beside pptx_guard.py."""
import argparse
import hashlib
import json
import posixpath
import sys
import zipfile
from collections import Counter
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

if __package__:
    from .pptx_guard import MAX_ENTRIES, MAX_PART_BYTES, MAX_TOTAL_BYTES, REL_NS, internal_target, local
else:
    from pptx_guard import MAX_ENTRIES, MAX_PART_BYTES, MAX_TOTAL_BYTES, REL_NS, internal_target, local


COMPARISON_SCOPE = ("页号为从 1 开始的演示顺序。按部件路径和解包字节比较，"
                    "共享依赖列入所有关联页。未归属的全局部件也可能影响全稿。视觉变化请另行渲染核对。")


def rel_part(part):
    folder, filename = posixpath.split(part)
    return posixpath.join(folder, "_rels", filename + ".rels")


def child(node, tag):
    return next((item for item in node if local(item.tag) == tag), None)


def text_in(body):
    """PowerPoint runs may split a word; preserve paragraph and break boundaries."""
    paragraphs = []
    for paragraph in body.iter():
        if local(paragraph.tag) == "p":
            paragraphs.append("".join((node.text or "") if local(node.tag) == "t" else "\n"
                                      for node in paragraph.iter() if local(node.tag) in {"t", "br"}))
    return "\n".join(paragraphs)


def objects(nodes, parents=()):
    kinds = {"sp": "形状", "cxnSp": "连接线", "pic": "图片", "grpSp": "组合",
             "graphicFrame": "图形框", "contentPart": "内容部件"}
    for node in nodes:
        tag = local(node.tag)
        if tag == "AlternateContent":
            for branch in node:
                yield from objects(branch, parents + (local(branch.tag),))
        if tag not in kinds:
            continue
        nv = next((item for item in node if local(item.tag).startswith("nv")), None)
        props = child(nv, "cNvPr") if nv is not None else None
        name = props.get("name", "") if props is not None else ""
        obj_id = props.get("id", "") if props is not None else ""
        body = child(node, "txBody")
        label = kinds[tag]
        text = text_in(body) if body is not None else ""
        if tag == "graphicFrame":
            data = next((n for n in node.iter() if local(n.tag) == "graphicData"), None)
            if data is not None:
                subtype = data.get("uri", "").rsplit("/", 1)[-1]
                label = {"table": "表格", "chart": "图表", "diagram": "SmartArt"}.get(subtype, label)
                if label == "表格":
                    text = text_in(data)
        elif tag == "sp" and nv is not None:
            shape_props = child(nv, "cNvSpPr")
            if shape_props is not None and shape_props.get("txBox") in {"1", "true"}:
                label = "文本框"
        path = parents + (f"{name} [{obj_id}]",)
        yield {"path": list(path), "name": name, "id": obj_id, "type": label, "text": text}
        if tag == "grpSp":
            yield from objects(node, path)


class Deck:
    def __init__(self, archive):
        self.archive = archive
        entries = [i for i in archive.infolist() if not i.is_dir()]
        sizes = [i.file_size for i in entries]
        if len(entries) > MAX_ENTRIES or sum(sizes) > MAX_TOTAL_BYTES or max(sizes, default=0) > MAX_PART_BYTES:
            raise ValueError("PPTX 超出 pptx_guard 的离线读取上限")
        self.parts = {entry.filename for entry in entries}
        if len(self.parts) != len(entries):
            raise ValueError("PPTX 含重名 ZIP 部件")
        rels = self.relationships("")
        presentation = next((p for _, kind, p in rels if kind == "officeDocument"), None)
        if not presentation:
            raise ValueError("缺少演示文稿主部件")
        root = self.xml(presentation)
        order = child(root, "sldIdLst")
        links = {rid: p for rid, kind, p in self.relationships(presentation) if kind == "slide"}
        self.slides = []
        for item in order if order is not None else []:
            if local(item.tag) == "sldId":
                rid = next((item.get(f"{{{ns}}}id") for ns in REL_NS if f"{{{ns}}}id" in item.attrib), None)
                if rid not in links:
                    raise ValueError(f"页序引用缺失 {rid}")
                self.slides.append(links[rid])

    def xml(self, name):
        data = self.archive.read(name)
        if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
            raise ValueError(f"XML 含未支持的 DTD 或实体声明 {name}")
        return ET.fromstring(data)

    @lru_cache(maxsize=None)
    def relationships(self, part):
        name = rel_part(part)
        if name not in self.parts:
            return ()
        return tuple((n.get("Id"), n.get("Type", "").rsplit("/", 1)[-1], internal_target(part, n.get("Target", "")))
                     for n in self.xml(name) if n.get("TargetMode", "").lower() != "external")

    def scope(self, slide):
        """Follow the slide's internal dependencies, without other slides or sibling layouts."""
        visited = set()
        pending = [slide]
        while pending:
            part = pending.pop()
            if part in visited or part not in self.parts:
                continue
            visited.add(part)
            relations = rel_part(part)
            if relations in self.parts:
                visited.add(relations)
            for _, kind, target in self.relationships(part):
                if kind == "slide" or (kind == "slideLayout" and part != slide):
                    continue
                pending.append(target)
        return visited

    def inventory(self, part):
        root = self.xml(part)
        content = child(root, "cSld")
        tree = child(content, "spTree") if content is not None else None
        if tree is None:
            raise ValueError(f"缺少幻灯片图形树 {part}")
        return list(objects(tree))

    def digest(self, part):
        h = hashlib.sha256()
        with self.archive.open(part) as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(chunk)
        return h.digest()


def compare(old, new):
    added = new.parts - old.parts
    removed = old.parts - new.parts
    modified = {p for p in new.parts & old.parts if new.digest(p) != old.digest(p)}
    changes = added | removed | modified
    old_index = {s: i for i, s in enumerate(old.slides, 1)}
    new_index = {s: i for i, s in enumerate(new.slides, 1)}
    pages = []
    assigned = set()
    for slide in dict.fromkeys(new.slides + old.slides):
        parts = set()
        if slide in old_index:
            parts.update(old.scope(slide))
        if slide in new_index:
            parts.update(new.scope(slide))
        hits = parts & changes
        left, right = old_index.get(slide), new_index.get(slide)
        if hits or left != right:
            pages.append({"part": slide, "old_page": left, "new_page": right, "changed_parts": sorted(hits)})
            assigned.update(hits)
    return {"scope": COMPARISON_SCOPE, "pages": pages, "added": sorted(added), "removed": sorted(removed), "modified": sorted(modified),
            "unassigned_changes": sorted(changes - assigned)}


def main():
    parser = argparse.ArgumentParser(description="按演示顺序列出页和可选的对象树，可比较两份文件的本地部件差异。")
    parser.add_argument("deck", type=Path, help="要检查的现稿")
    parser.add_argument("--page", action="append", type=int, help="只查看指定页的对象，可重复，页码从 1 开始")
    parser.add_argument("--objects", action="store_true", help="列出各页对象和完整组合路径")
    parser.add_argument("--compare", type=Path, metavar="OLD.pptx", help="对比旧稿和现稿，整稿按 PPTX 部件对照")
    parser.add_argument("--json", action="store_true", help="结果以 JSON 输出到标准输出")
    args = parser.parse_args()
    try:
        with zipfile.ZipFile(args.deck) as z:
            deck = Deck(z)
            if any(page < 1 or page > len(deck.slides) for page in args.page or []):
                parser.error(f"--page 须在 1 至 {len(deck.slides)} 之间")
            rows = []
            for i, part in enumerate(deck.slides, 1):
                if args.page and i not in args.page:
                    continue
                items = deck.inventory(part)
                row = {"page": i, "part": part, "object_counts": dict(Counter(obj["type"] for obj in items))}
                if args.objects or args.page:
                    row["objects"] = items
                rows.append(row)
            report = {"slide_count": len(deck.slides), "slides": rows}
            if args.compare:
                with zipfile.ZipFile(args.compare) as oz:
                    report["comparison"] = compare(Deck(oz), deck)
    except (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, zipfile.BadZipFile) as exc:
        parser.exit(2, f"无法检查：{exc}\n")
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    print(f"共 {report['slide_count']} 页")
    for row in rows:
        counts = "，".join(f"{k} {v}" for k, v in row["object_counts"].items())
        print(f"第 {row['page']} 页  {row['part']}  {counts}")
        for obj in row.get("objects", []):
            excerpt = obj["text"].replace("\n", " ↵ ")
            print(f"  {' / '.join(obj['path'])}  {obj['type']}  {excerpt}")
    if args.compare:
        diff = report["comparison"]
        print(COMPARISON_SCOPE)
        print("按部件路径匹配的受影响页（旧稿 → 现稿，含共享依赖）")
        if not diff["pages"]:
            print("  无")
        for page in diff["pages"]:
            print(f"  {page['old_page'] or '—'} → {page['new_page'] or '—'}  {page['part']}  "
                  + (", ".join(page["changed_parts"]) or "页序变化"))
        for field, label in (("added", "新增部件"), ("removed", "移除部件"), ("modified", "字节变更"), ("unassigned_changes", "未归属页的部件")):
            print(f"{label}  " + (", ".join(diff[field]) or "无"))


if __name__ == "__main__":
    main()
