#!/usr/bin/env python3
"""Read-only OOXML layout checks and design inventory. Does not render slides."""
import argparse
from collections import Counter
import json
import math
import sys
import zipfile
from xml.etree import ElementTree as ET

if __package__:
    from .inspect_pptx import Deck, local
else:
    from inspect_pptx import Deck, local

PT = 12700
YES = {"true", "1", "on"}
LIMIT = 200000
SCOPE = "基于对象外框和显式样式，不能验证实际字形、自动换行、图片透明度或播放状态。请另看渲染图。"


def _related(deck, part, relation):
    return next((p for _, kind, p in deck.relationships(part)
                 if kind == relation and p in deck.parts), None) if part is not None else None


def _size(deck):
    part = _related(deck, "", "officeDocument")
    size = deck.xml(part).find("./{*}sldSz") if part else None
    if size is not None:
        w, h = int(size.get("cx", 0)), int(size.get("cy", 0))
        if w > 0 and h > 0:
            return w, h
    return None


def _inherited(deck, slide, ph):
    """A slide placeholder uses its layout index, then the master's role."""
    layout = _related(deck, slide, "slideLayout")
    if not layout:
        return None
    for obj in deck.xml(layout).findall("./{*}cSld/{*}spTree/{*}sp"):
        slot = obj.find("./{*}nvSpPr/{*}nvPr/{*}ph")
        if slot is None or slot.get("idx", "0") != ph.get("idx", "0"):
            continue
        pose = obj.find("./{*}spPr/{*}xfrm")
        if pose is not None:
            return pose
        role = slot.get("type", "obj")
        role = {"ctrTitle": "title", "obj": "body", "subTitle": "body"}.get(role, role)
        master = _related(deck, layout, "slideMaster")
        if not master:
            return None
        for base in deck.xml(master).findall("./{*}cSld/{*}spTree/{*}sp"):
            base_ph = base.find("./{*}nvSpPr/{*}nvPr/{*}ph")
            if base_ph is not None and base_ph.get("type", "obj") == role:
                return base.find("./{*}spPr/{*}xfrm")
    return None


def _transform(pose, parent, group):
    """Map object-local coordinates into slide EMUs. Flip, then rotate around centre."""
    def pair(tag, a, b):
        node = pose.find("./{*}"+tag)
        if node is None:
            raise ValueError("缺少变换参数")
        return int(node.attrib[a]), int(node.attrib[b])

    x, y = pair("off", "x", "y")
    w, h = pair("ext", "cx", "cy")
    left, top = pair("chOff", "x", "y") if group else (0, 0)
    width, height = pair("chExt", "cx", "cy") if group else (w, h)
    if min(width, height, w, h) <= 0:
        raise ValueError("空外框")
    angle = math.radians(int(pose.get("rot", "0")) / 60000)
    c, s = math.cos(angle), math.sin(angle)
    sx = (-w if pose.get("flipH") in YES else w) / width
    sy = (-h if pose.get("flipV") in YES else h) / height

    def apply(u, v):
        dx = (u - left - width / 2) * sx
        dy = (v - top - height / 2) * sy
        return parent(x + w / 2 + dx * c - dy * s, y + h / 2 + dx * s + dy * c)

    if group:
        return apply
    xs, ys = zip(*(apply(u, v) for u in (0, w) for v in (0, h)))
    if not all(math.isfinite(v) and abs(v) <= 1e16 for v in xs + ys):
        raise ValueError("无效几何")
    return min(xs), min(ys), max(xs), max(ys)


def _styles(node):
    sizes, fonts = [], set()
    for para in node.findall(".//{*}txBody/{*}p"):
        default = para.find("./{*}pPr/{*}defRPr")
        for run in para:
            if local(run.tag) not in ("fld", "r") or not run.findtext("./{*}t", "").strip():
                continue
            style = run.find("./{*}rPr")
            for item in (style, default):
                if item is None:
                    continue
                fonts.update(v.get("typeface") for v in item if v.get("typeface"))
                value = item.get("sz", "")
                if value.isascii() and value.isdigit() and 0 < len(value) <= 7 and int(value):
                    sizes.append(int(value) / 100)
                    break
    return sizes, fonts


def _opaque(node):
    geom = node.find("./{*}spPr/{*}prstGeom")
    fill = node.find("./{*}spPr/{*}solidFill")
    if geom is None or geom.get("prst") not in ("rect", "roundRect") or fill is None:
        return False
    return all(n.get("val") == "100000" for n in fill.iter() if local(n.tag).startswith("alpha"))


def _objects(deck, page):
    if type(page) is not int or not 1 <= page <= len(deck.slides):
        raise ValueError("页码超出范围")
    part = deck.slides[page-1]
    tree = deck.xml(part).find("./{*}cSld/{*}spTree")
    if tree is None:
        raise ValueError("缺少图形树")
    rows = []

    def visit(children, transform, depth):
        if depth > 48:
            raise ValueError("组合层数过多")
        for node in children:
            tag = local(node.tag)
            if tag not in ("grpSp", "sp", "pic", "graphicFrame", "AlternateContent"):
                continue
            nv = node.find("./*/{*}cNvPr")
            attrs = nv.attrib if nv is not None else {}
            if attrs.get("hidden") in YES:
                continue
            ident = attrs.get("id", "")
            name = attrs.get("name") or tag + " " + ident
            group = tag == "grpSp"
            prefix = {"grpSp": "{*}grpSpPr/", "graphicFrame": ""}.get(tag, "{*}spPr/")
            pose = node.find("./"+prefix+"{*}xfrm")
            if pose is None and depth == 0:
                ph = node.find("./*/{*}nvPr/{*}ph")
                if ph is not None:
                    pose = _inherited(deck, part, ph)
            frame = None
            if pose is not None and transform is not None:
                try:
                    frame = _transform(pose, transform, group)
                except (KeyError, ValueError, OverflowError):
                    pass
            if group:
                visit(node, frame, depth+1)
                continue
            chars = sum(len("".join((t.text or "").split())) for t in node.findall(".//{*}txBody//{*}t"))
            if tag == "sp" and not chars:
                geom = node.find("./{*}spPr/{*}prstGeom")
                if geom is not None and geom.get("prst") in ("line", "straightConnector1"):
                    continue
            sizes, fonts = _styles(node) if chars else ([], set())
            colors = {n.get("val") for n in node.findall("./{*}spPr/{*}solidFill/{*}srgbClr")
                      + node.findall(".//{*}rPr/{*}solidFill/{*}srgbClr") if n.get("val")}
            rows.append(dict(name=name, id=ident, kind=tag, box=frame, chars=chars,
                             sizes=sizes, fonts=fonts, colors=colors, cover=tag == "pic" or _opaque(node)))

    visit(tree, lambda x, y: (x, y), 0)
    return rows


def _area(box):
    return max(0, box[2]-box[0]) * max(0, box[3]-box[1])


def _intersection(a, b):
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def check_layout(deck, page, min_pt=12):
    """Inspect bounding boxes in paint order, independently of diagram annotations."""
    if type(min_pt) not in (int, float) or not math.isfinite(min_pt) or min_pt < 0:
        raise ValueError("最小字号须为非负有限数")
    rows, size = _objects(deck, page), _size(deck)
    issues = []

    def add(code, row, severity="warning", **extra):
        issues.append(dict(code=code, severity=severity, object=row["name"], id=row["id"], **extra))

    if not size:
        add("unknown_canvas", {"name":"页面", "id":""})
    comparisons = 0
    for i, row in enumerate(rows):
        box = row["box"]
        if row["sizes"] and min(row["sizes"]) < min_pt:
            add("small_text", row, pt=min(row["sizes"]), threshold=min_pt)
        if not box:
            add("geometry_unresolved", row)
            continue
        if size:
            w, h = size
            spill = max(-box[0], -box[1], box[2]-w, box[3]-h)
            if spill > PT / 2:
                outside = not _intersection(box, (0, 0, w, h))
                if outside or row["chars"] or row["kind"] in ("pic","graphicFrame"):
                    add("out_of_bounds", row, "error" if outside or row["chars"] else "warning",
                        outside=outside, spill_pt=round(spill / PT, 2))
        if not row["chars"] or comparisons > LIMIT:
            continue
        for j in range(i+1, len(rows)):
            comparisons += 1
            if comparisons > LIMIT:
                add("overlap_scan_limit", row)
                break
            front = rows[j]
            other = front["box"]
            if not other or not (front["cover"] or front["chars"]):
                continue
            common = _intersection(box, other)
            if not common:
                continue
            fraction = common / _area(box)
            if front["cover"] and fraction >= .80:
                code = "covered_text"
            elif front["chars"] and fraction >= .40 and common / _area(other) >= .40:
                code = "text_overlap"
            else:
                continue
            add(code, row, front=front["name"], front_id=front["id"], percent=round(100*fraction))
            break
    return dict(page=page, status="review" if issues else "ok", issues=issues, scope=SCOPE,
                counts=dict(objects=len(rows), text_objects=sum(bool(r["chars"]) for r in rows),
                            measured=sum(bool(r["box"]) for r in rows)))


def _theme(deck, part):
    tree = deck.xml(part)
    colors, fonts = {}, {}
    for scheme in tree.findall("./{*}themeElements/{*}clrScheme"):
        for slot in scheme:
            for color in slot:
                if local(color.tag) in ("srgbClr", "sysClr"):
                    colors[local(slot.tag)] = color.get("lastClr", color.get("val", ""))
    for role in ("majorFont", "minorFont"):
        fonts[role] = {n.get("script", local(n.tag)): n.get("typeface")
                       for n in tree.findall("./{*}themeElements/{*}fontScheme/{*}"+role+"/*")
                       if n.get("typeface") and n.get("script", "Hans") in ("Hans", "Hant")}
    return dict(name=tree.get("name",""), colors=colors, fonts=fonts)


def profile(deck):
    """Summarize slide objects and linked layouts, masters and themes, including hidden pages."""
    size = _size(deck)
    pages, themes, layouts, masters, repeats = [], {}, {}, {}, []
    fonts, pts, anchors, colors = Counter(), Counter(), Counter(), Counter()
    previous, start = None, 1
    for page, part in enumerate(deck.slides, 1):
        layout = _related(deck, part, "slideLayout")
        if layout and layout not in layouts:
            xml = deck.xml(layout)
            content = xml.find("./{*}cSld")
            master = _related(deck, layout, "slideMaster")
            layouts[layout] = dict(name=content.get("name","") if content is not None else "",
                                   type=xml.get("type",""), master=master, pages=[])
            if master and master not in masters:
                theme = _related(deck, master, "theme")
                masters[master] = {"theme":theme}
                if theme and theme not in themes:
                    themes[theme] = _theme(deck, theme)
        if layout:
            layouts[layout]["pages"].append(page)
        rows = _objects(deck, page)
        signature, left = [], set()
        for row in rows:
            fonts.update(sorted(row["fonts"]))
            colors.update(sorted(row["colors"]))
            pts.update(row["sizes"])
            box = row["box"]
            if size and box and (row["chars"] or row["kind"] in ("pic", "graphicFrame")):
                coords = tuple(round(20*n/size[i%2]) for i,n in enumerate(box))
                signature.append((row["kind"], coords))
                if row["chars"]:
                    left.add(round(100*box[0]/size[0]))
        anchors.update(sorted(left))
        pages.append(dict(page=page, layout=layout, objects=len(rows), text_characters=sum(r["chars"] for r in rows),
                          text_objects=sum(bool(r["chars"]) for r in rows),
                          pictures=sum(r["kind"] == "pic" for r in rows)))
        current = sorted(signature)
        if not current or current != previous:
            start = page
        if page - start == 2:
            repeats.append({"first":start,"last":page})
        if page - start > 2:
            repeats[-1]["last"] = page
        previous = current
    return dict(slide_count=len(pages), size_pt=[round(x/PT,2) for x in size] if size else None,
                layouts=layouts, masters=masters, themes=themes, pages=pages, repeated_runs=repeats,
                explicit_colors=dict(colors.most_common(12)), fonts=dict(fonts.most_common(12)),
                run_sizes_pt={str(k):v for k,v in pts.most_common(12)},
                left_edges_pct=[dict(pct=k,pages=v) for k,v in anchors.most_common(10)])


def main():
    ap = argparse.ArgumentParser(description="只读核对版面及模板。退出码 0 无提示，1 需复核，2 无法检查。")
    ap.add_argument("deck")
    ap.add_argument("--page", action="append", type=int)
    ap.add_argument("--min-pt", type=float, default=12)
    ap.add_argument("--profile", action="store_true", help="同时读取全稿模板与页面节奏")
    args = ap.parse_args()
    try:
        with zipfile.ZipFile(args.deck) as archive:
            deck = Deck(archive)
            numbers = args.page or range(1, len(deck.slides)+1)
            if not deck.slides:
                raise ValueError("演示稿为空")
            pages = [check_layout(deck, p, args.min_pt) for p in numbers]
            report = dict(status="review" if any(p["issues"] for p in pages) else "ok", pages=pages)
            if args.profile:
                report["profile"] = profile(deck)
    except (OSError, KeyError, ValueError, RuntimeError, OverflowError, ET.ParseError, zipfile.BadZipFile) as exc:
        report = {"status":"error", "error":str(exc)}
    sys.stdout.buffer.write((json.dumps(report, ensure_ascii=False, indent=2)+"\n").encode())
    return {"ok":0, "review":1, "error":2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
