#!/usr/bin/env python3
"""Build only an explicit set of public files from a source checkout. Does not publish."""
import argparse
import io
import json
from pathlib import Path
import sys
import zipfile

sys.dont_write_bytecode = True
if __package__:
    from . import update_package as pkg
else:
    import update_package as pkg

# Review additions by name. Never include a local profile, backup or arbitrary working file.
PUBLIC = """LICENSE
README.md
SKILL.md
agents/openai.yaml
assets/architecture-examples.pptx
assets/architecture-variants.pptx
assets/局部改稿练习.pptx
assets/放映交互与动效练习.pptx
evals/evals.json
evals/fixtures/diagram-pages.json
evals/fixtures/architecture-review.json
evals/fixtures/variant-review.json
evals/fixtures/审稿练习-会议材料.md
evals/fixtures/审稿练习-待审稿.pptx
references/architecture-gallery.jpg
references/architecture.jpg
references/compatibility.md
references/content.md
references/delivery-review.md
references/design.md
references/diagrams.md
references/editorial.md
references/healthcare-ops.md
references/industry-design.md
references/layout-check.md
references/design-pairs.md
references/learning.md
references/lerwee-product-manager.md
references/live-editing.md
references/personalization.md
references/project-brief-template.md
references/research-sources.md
references/skill-integrations.md
references/storytelling.md
references/updates.md
references/variant-1.jpg
references/variant-2.jpg
references/variant-3.jpg
references/visual-examples.jpg
references/visual-experience.md
scripts/build_release.py
scripts/diagram_check.py
scripts/diagram_plan.py
scripts/inspect_pptx.py
scripts/learning_log.py
scripts/layout_check.py
scripts/review_deck.py
scripts/personal_edition.py
scripts/personal_library.py
scripts/personal_methods.py
scripts/pptx_guard.py
scripts/provider_install.py
scripts/revision_learning.py
scripts/skill_routes.py
scripts/skill_update.py
scripts/test_diagram_check.py
scripts/test_diagram_plan.py
scripts/test_learning_log.py
scripts/test_layout_check.py
scripts/test_review_deck.py
scripts/test_personal_edition.py
scripts/test_personal_library.py
scripts/test_personal_methods.py
scripts/test_pptx_guard.py
scripts/test_provider_install.py
scripts/test_revision_learning.py
scripts/test_skill_routes.py
scripts/test_skill_update.py
scripts/test_update_package.py
scripts/test_visual_review.py
scripts/update_package.py
scripts/visual_review.py
使用指南-发给AI.md""".splitlines()


def bundle(root, channel):
    pkg.require(channel in ("github", "lwops"), "未知发布渠道")
    paths = {}
    for name in PUBLIC:
        data = (root/name)
        pkg.validate_name(name)
        pkg.require(data.is_file() and not data.is_symlink() and data.resolve() == data, "请检查公开文件 " + name)
        rel = "LICENSE.txt" if name == "LICENSE" and channel == "lwops" else name
        paths[rel] = data.read_bytes()
    if channel == "lwops":
        paths["README.md"] = paths["README.md"].replace(b"](LICENSE)", b"](LICENSE.txt)")
    v = pkg.skill_version(paths["SKILL.md"])
    meta = {"format": 1, "name": pkg.NAME, "version": v, "channel": channel,
            "files": {k: pkg.sha(val) for k, val in paths.items()}}
    paths[pkg.MANIFEST] = (json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True)+"\n").encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, value in sorted(paths.items()):
            row = zipfile.ZipInfo((pkg.NAME + "/" if channel=="github" else "") + name)
            row.create_system = 3
            row.external_attr = 0o100644 << 16
            z.writestr(row, value, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    raw = buf.getvalue()
    pkg.read_package(raw, v, flat=(channel == "lwops"))
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--channel", choices=("github","lwops"), default="github")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if not (root/".git").exists() or root in [args.out.resolve(), *args.out.resolve().parents]:
        parser.error("仅从开发仓库打包，请输出到仓库外")
    raw = bundle(root, args.channel)
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out / (pkg.NAME + (".zip" if args.channel=="github" else "-lwops.zip"))
    checksum = dest.with_suffix(".zip.sha256")
    if dest.exists() or checksum.exists():
        parser.error("目标已存在，请另选空目录")
    dest.write_bytes(raw)
    checksum.write_text(pkg.sha(raw) + "  " + dest.name + "\n",encoding="ascii")
    print(dest.name, pkg.sha(raw))


if __name__ == "__main__":
    main()
