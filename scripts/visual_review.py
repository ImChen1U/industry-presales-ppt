#!/usr/bin/env python3
"""从已有的 PNG/JPEG 导出页生成单文件离线审片页。仅需 Python 3.9+。"""
import argparse
import base64
import shutil
import re
import struct
import tempfile
from html import escape
from pathlib import Path

MIB = 1024 * 1024
MAX_PAGES, MAX_FILE, MAX_TOTAL = 200, 16 * MIB, 160 * MIB
FORMATS = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}


def pages(folder):
    if not folder.is_dir():
        raise ValueError(f"找不到图片目录 {folder}")
    result = {}
    for path in folder.iterdir():
        if path.name.startswith(".") or path.is_dir():
            continue
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in FORMATS:
            raise ValueError(f"目录中只允许普通 PNG/JPEG 文件，请检查 {path}")
        match = re.search(r"([0-9]+)$", path.stem)
        if not match or int(match[1]) == 0:
            raise ValueError(f"页码不明，请用正整数结尾，例如 slide-2.png。请检查 {path}")
        n = int(match[1])
        if n in result:
            raise ValueError(f"第 {n} 页重复，{result[n].name} 与 {path.name}")
        result[n] = path
        if len(result) > MAX_PAGES:
            raise ValueError(f"每个目录最多 {MAX_PAGES} 页，请分批审片")
    if not result:
        raise ValueError(f"目录内没有 PNG/JPEG 图片 {folder}")
    return result


def dimensions(data, fmt):
    """仅核对文件签名、结束标志和常规尺寸，像素解码交给浏览器。"""
    if fmt == "png" and data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        if len(data) > 45 and data.endswith(b"IEND\xaeB\x60\x82") and b"IDAT" in data:
            return struct.unpack_from(">II", data, 16)
    if fmt == "jpeg" and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        # 按段长跳过 EXIF 缩略图，读取主图的 SOF 尺寸。
        pos = 2
        while pos + 10 < len(data) and data[pos] == 255:
            marker, length = struct.unpack_from(">BH", data, pos + 1)
            if marker == 255:
                pos += 1
                continue
            if length < 2 or pos + 2 + length >= len(data) - 2:
                break
            if marker in (0xC0, 0xC1, 0xC2) and length >= 11 and b"\xff\xda" in data[pos+2+length:]:
                h, w = struct.unpack_from(">HH", data, pos + 5)
                return w, h
            pos += 2 + length
    return 0, 0


HEAD = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'">
<title>见章 · 审片</title>
<style>
*{box-sizing:border-box}
body{--blue:#1643d4;--line:#dedede;margin:0;color:#191919;background:white;
 font:15px/1.5 "PingFang SC","Microsoft YaHei",sans-serif}
header{height:4rem;position:sticky;top:0;z-index:3;display:flex;gap:1em;align-items:center;
 padding:0 4vw;background:white;border-bottom:1px solid currentColor}
h1{font:700 1.28rem "Songti SC",serif;letter-spacing:.1em}
#gray{position:fixed;opacity:0}
label{margin-left:auto;cursor:pointer;padding:.4rem 0}
label:before{content:"";display:inline-block;width:.75em;height:.75em;border:1px solid;
 vertical-align:-.04em;margin-right:.45em}
#gray:checked~header label{color:var(--blue)}
#gray:checked~header label:before{background:currentColor;box-shadow:inset 0 0 0 2px white}
#gray:focus-visible~header label,a:focus-visible{outline:2px solid var(--blue)}
#gray:checked~main img{filter:grayscale(1)}
main{display:grid;padding:2rem 4vw;gap:2rem;grid-template-columns:repeat(auto-fill,minmax(min(100%,22rem),1fr))}
main.pair{grid-template-columns:100%}
section{min-width:0;scroll-margin-top:5rem;border-top:1px solid var(--line)}
.pair section{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 2vw}
h2{grid-column:1/-1;margin:.65em 0;color:var(--blue);font-size:1rem;font-variant-numeric:tabular-nums}
figure{margin:0;min-width:0}
img{display:block;width:100%;height:auto;border:1px solid var(--line)}
figure:not(:target) img{cursor:zoom-in}
figure:not(:target) img:hover{outline:2px solid var(--blue)}
figcaption{display:flex;align-items:baseline;gap:.7em;margin-top:.55em;font-size:.87rem}
span{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;color:#555}
b{white-space:nowrap}b:empty{display:none}
.close{display:none}
body:has(figure:target){overflow:hidden}
figure:target{position:fixed;inset:4rem 0 0;z-index:2;background:white;padding:1rem 3vw;
 display:grid;grid-template-rows:minmax(0,1fr) auto;grid-template-columns:100%}
figure:target img{height:100%;object-fit:contain;border:0}
figure:target .close{display:block;color:var(--blue);margin-left:auto;white-space:nowrap}
.close:after{content:"";position:absolute;inset:0;cursor:zoom-out}
@media(max-width:540px){.pair section{grid-template-columns:100%;row-gap:.65rem}header{gap:.6rem}}
</style>
<body><input id="gray" type="checkbox"><header><h1>见章</h1>"""


def write_image(out, path, key, n, label, remaining):
    fmt = FORMATS[path.suffix.lower()]
    with path.open("rb") as f:
        data = f.read(min(MAX_FILE, remaining) + 1)
    if len(data) > MAX_FILE:
        raise ValueError(f"单图不得超过 {MAX_FILE // MIB} MiB，请压缩 {path}")
    if len(data) > remaining:
        raise ValueError(f"图片合计不得超过 {MAX_TOTAL // MIB} MiB，请分批审片")
    w, h = dimensions(data, fmt)
    if not w or not h:
        raise ValueError(f"图片损坏、格式不符或不支持，请检查 {path}")
    if w * h > 36_000_000 or max(w, h) > 16_384:
        raise ValueError(f"图片尺寸过大，请将 {path} 缩至 3600 万像素且单边不超过 16384 像素")
    out.write(f'<figure id="{key}{n}"><a href="#{key}{n}">'
              f'<img loading="lazy" width="{w}" height="{h}" alt="放大第 {n} 页{label}" src="data:image/{fmt};base64,')
    out.write(base64.b64encode(data).decode("ascii"))
    out.write(f'"></a><figcaption><b>{label}</b><span dir="auto">{escape(path.name)}</span>'
              f'<a class="close" href="#p{n}">收起</a></figcaption></figure>\n')
    return remaining - len(data)


def review(folder, output, before=None):
    if output.suffix.lower() not in (".html", ".htm"):
        raise ValueError("--out 需要 .html 或 .htm 文件名")
    if output.exists() or output.is_symlink():
        raise ValueError(f"输出已存在，保留原文件，请换一个文件名 {output}")
    current = pages(folder)
    old = pages(before) if before is not None else {}
    if old and current.keys() != old.keys():
        missing = [f"{label}缺少第 {', '.join(map(str, sorted(nums)))} 页"
                   for label, nums in (("改前", current.keys() - old.keys()),
                                       ("改后", old.keys() - current.keys())) if nums]
        raise ValueError("配对失败，" + "，".join(missing))
    # 暂存完整页面，输入校验通过后才独占创建输出文件。
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        pending = Path(tmp) / "proof.html"
        with pending.open("w", encoding="utf-8") as out:
            mode = "对照" if old else "通览"
            out.write(HEAD + f'{mode} · {len(current)} 页<label for="gray">灰度检查</label></header>'
                      f'<main class="{"pair" if old else "solo"}">\n')
            remaining = MAX_TOTAL
            for n in sorted(current):
                out.write(f'<section id="p{n}"><h2>第 {n:02} 页</h2>\n')
                if old:
                    remaining = write_image(out, old[n], "old", n, "改前", remaining)
                remaining = write_image(out, current[n], "new", n, "改后" if old else "", remaining)
                out.write("</section>\n")
            out.write("</main></body></html>\n")
        with pending.open("rb") as source, output.open("xb") as target:
            try:
                shutil.copyfileobj(source, target)
                target.flush()
            except OSError:
                target.close()
                output.unlink(missing_ok=True)
                raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("renders", type=Path, help="文件名以正整数页码结尾的图片目录")
    parser.add_argument("--out", type=Path, required=True, help="新建的 HTML 文件路径")
    parser.add_argument("--before", type=Path, help="改前图片目录，与当前版本按页码配对")
    args = parser.parse_args()
    try:
        review(args.renders, args.out, args.before)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(f"已生成离线审片页 {args.out}")
