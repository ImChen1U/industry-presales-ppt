#!/usr/bin/env python3
"""查看可选制稿技能的安装计划，或调用 Codex 的 skill-installer 安装指定版本。"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import NamedTuple

from skill_routes import HOST_MANAGED, QIFEI_TERMS


class Source(NamedTuple):
    repo: str
    ref: str
    path: str


QIFEI = ("chenxupeng1990-eng/qifei-proposal-skill", "46efce6c024ca6675da43d338a79dc2259073a9c")
ANTHROPIC = ("anthropics/skills", "6e83444ffacecd38b93d1be8381967de84a427f6")
SOURCES = {
    "ppt-master": Source("hugohe3/ppt-master", "36da87803977e55bb6ea5de6ec1deab18f4656c2", "skills/ppt-master"),
    "ppt-visual": Source("claude-office-skills/skills", "9c4c7d5cd2813a8936bf2c9fdb174ea883b85a11", "ppt-visual"),
    "motion-design": Source("LottieFiles/motion-design-skill", "d77a9fc8cb371cab1ba5420df5bfd232cd14c9bb", "skills/motion-design"),
    "pptx-motion-lite": Source("yinzige/pptx-motion-lite", "b8ebca1fa6ce7d3aa7e1af50c3d5523323b466bd", "."),
    "grill-me-lite": Source(*QIFEI, "skills/grill-me-lite"),
    "qifei-proposal-v2": Source(*QIFEI, "skills/qifei-proposal-v2"),
    "theme-factory": Source(*ANTHROPIC, "skills/theme-factory"),
    "pptx": Source(*ANTHROPIC, "skills/pptx"),
    "huashu-design": Source("alchaincyf/huashu-design", "59065698ad63f87ea1532c126c87f488d4f93fd6", "."),
    "dashi-ppt": Source("chuspeeism/dashi-ppt-skill", "d2b75389ca056a3a8fb5b997b79a098acce0c189", "skills/dashi-ppt"),
    "pptx-from-layouts": Source("tristan-mcinnis/pptx-from-layouts-skill", "46e7c6638305bcb424f257b5c49dcd2603dc71ea", "."),
}
LAYOUT_SKILLS = ("pptx-from-layouts", "pptx-profile", "pptx-author")
LAYOUT_FILES = tuple(f".claude/skills/{name}/SKILL.md" for name in LAYOUT_SKILLS) + (
    ".claude/skills/pptx-from-layouts/scripts/generate.py",
    ".claude/skills/pptx-from-layouts/lib/replace.py",
    ".claude/skills/pptx-from-layouts/schemas/layout_plan.py",
    ".claude/skills/pptx-from-layouts/rules/editing.md",
    ".claude/skills/pptx-profile/scripts/catalog.py",
    ".claude/skills/pptx-author/scripts/lint_hints.py",
    "templates/inner-chapter.pptx", "templates/inner-chapter-config.json", "LICENSE", "requirements.txt",
)


def existing(target):
    if (target / "SKILL.md").is_file():
        return {"status": "already-installed", "entrypoint": str(target / "SKILL.md")}
    if os.path.lexists(target):
        return {"status": "conflict", "detail": "目标已存在且缺少有效 SKILL.md，请检查该路径。"}
    return None


def run_command(argv):
    return subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace")


def install(name, source, dest, installer, required=(), checkout_paths=()):
    if not installer.is_file():
        return {"status": "failed", "detail": "未找到宿主安装器。可用 --installer 指定 install-skill-from-github.py。"}
    target = dest / name
    try:
        dest.mkdir(parents=True, exist_ok=True)
        # 安装器先向同卷临时目录写入。失败或缺少入口时丢弃临时结果，下一次可重新运行。
        with tempfile.TemporaryDirectory(dir=dest, prefix=".provider-install-") as staging:
            command = [sys.executable, str(installer), "--repo", source.repo, "--ref", source.ref,
                       "--path", source.path, "--name", name, "--dest", staging]
            if checkout_paths:
                command.extend(["--method", "git"])
            result = run_command(command)
            if result.returncode and "IncompleteRead" in result.stderr and "--method" not in command:
                result = run_command([*command, "--method", "git"])
            if result.returncode:
                return {"status": "failed", "detail": result.stderr.strip()[-1000:] or
                        f"安装器退出码 {result.returncode}"}
            package = Path(staging) / name
            if source.path == "." and (package / ".git").is_dir():
                # 对 --path . 宿主只检出仓根文件。母版技能按仓内位置取配套技能和模板。
                git = ["git", "-C", str(package)]
                revision = run_command([*git, "rev-parse", "HEAD"])
                if revision.returncode or revision.stdout.strip() != source.ref:
                    return {"status": "failed", "detail": "临时 Git 检出的提交与固定版本不符。"}
                checkout = ["set", *checkout_paths] if checkout_paths else ["disable"]
                full = run_command([*git, "sparse-checkout", *checkout])
                if full.returncode:
                    return {"status": "failed", "detail": full.stderr.strip()[-1000:]}
                shutil.rmtree(package / ".git")
            for relative in ("SKILL.md", *required):
                if not (package / relative).is_file():
                    return {"status": "failed", "detail": f"安装器返回成功，但暂存目录缺少 {relative}。"}
            state = existing(target)
            if state:
                return state
            package.rename(target)
        return {"status": "installed", "entrypoint": str(target / "SKILL.md")}
    except OSError as exc:
        return existing(target) or {"status": "failed", "detail": str(exc)}


def pinned_layout_root(root, ref):
    if not all((root / relative).is_file() for relative in LAYOUT_FILES):
        return False
    if root.name == ref:
        return True
    # 一个已有的合法入口也可能指向用户自己的固定版本 Git 检出目录。
    if (root / ".git").exists():
        try:
            result = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                                    capture_output=True, encoding="ascii", errors="replace")
            return result.returncode == 0 and result.stdout.strip() == ref
        except OSError:
            pass
    return False


def layout_bundle(dest, installer, apply):
    source = SOURCES["pptx-from-layouts"]
    bundle = dest / ".industry-presales-ppt" / "pptx-from-layouts" / source.ref
    linked_root = None
    missing = []
    for name in LAYOUT_SKILLS:
        link = dest / name
        if not os.path.lexists(link):
            missing.append(name)
            continue
        try:
            real = link.resolve(strict=True)
        except (OSError, RuntimeError):
            return {"status": "conflict", "detail": f"已有入口 {link} 无法解析，请检查原路径。"}
        root = real.parent.parent.parent
        if real != root / ".claude" / "skills" / name or not pinned_layout_root(root, source.ref):
            return {"status": "conflict", "detail": f"{link} 已存在。请保留原文件，核对固定版本仓内的模板及三个技能入口。"}
        if linked_root is not None and linked_root != root:
            return {"status": "conflict", "detail": "已有技能入口来自不同的资源目录，请核对三个入口的实际指向。"}
        linked_root = root
    if linked_root is not None:
        bundle = linked_root
    info = {"bundle": str(bundle),
            "entrypoints": {name: str(dest / name / "SKILL.md") for name in LAYOUT_SKILLS}}
    if not missing:
        return {**info, "status": "already-installed", "entrypoint": info["entrypoints"]["pptx-from-layouts"]}
    if os.path.lexists(bundle) and not pinned_layout_root(bundle, source.ref):
        return {**info, "status": "conflict", "detail": "已有资源目录缺少固定版本所需的技能或模板，请检查目录。"}
    if not apply:
        return {**info, "status": "planned", "links_to_create": missing}
    if not bundle.is_dir():
        state = install(source.ref, source, bundle.parent, installer, required=LAYOUT_FILES,
                        checkout_paths=(".claude/skills", "templates"))
        if state["status"] not in ("installed", "already-installed") or not pinned_layout_root(bundle, source.ref):
            return {**info, "status": "failed", "detail": state.get("detail", "固定版本资源目录不完整。")}
    for name in missing:
        link = dest / name
        target = bundle / ".claude" / "skills" / name
        try:
            link.symlink_to(os.path.relpath(target.resolve(), dest.resolve()), target_is_directory=True)
        except (OSError, ValueError, NotImplementedError) as exc:
            if link.is_symlink() and link.resolve() == target.resolve():
                continue
            return {**info, "status": "failed", "detail": f"创建 {link} 失败：{exc}。请保留仓内 .claude/skills 与 templates 的相对位置，直接从资源目录读取技能入口。"}
    return {**info, "status": "installed", "entrypoint": info["entrypoints"]["pptx-from-layouts"]}


def run(args):
    dest = args.dest.expanduser().absolute()
    installer = args.installer.expanduser().absolute()
    all_requested = not args.names or "all" in args.names
    requested = list(SOURCES) + list(HOST_MANAGED) if all_requested else args.names
    # 配套技能在提案主技能之前准备。保持其他显式选择的顺序。
    names = []
    for name in requested:
        if name == "qifei-proposal-v2" and "grill-me-lite" not in names:
            names.append("grill-me-lite")
        if name not in names:
            names.append(name)
    records = {}
    host = []
    failed = False
    for name in names:
        if name in HOST_MANAGED:
            host.append({"name": name, "status": "host-managed", "check": HOST_MANAGED[name]})
            continue
        source = SOURCES[name]
        target = dest / name
        state = layout_bundle(dest, installer, args.apply) if name == "pptx-from-layouts" else existing(target)
        if state is None:
            if source.repo == QIFEI[0] and not args.qifei_allowed:
                state = {"status": "license-required", "detail": QIFEI_TERMS}
            elif name == "qifei-proposal-v2" and records["grill-me-lite"]["status"] in ("failed", "conflict"):
                state = {"status": "failed", "detail": "配套技能 grill-me-lite 尚未就绪。"}
            elif args.apply:
                state = install(name, source, dest, installer)
            else:
                state = {"status": "planned"}
        records[name] = {"name": name, **source._asdict(), "target": str(target), **state}
        if source.repo == QIFEI[0]:
            records[name]["condition"] = QIFEI_TERMS
        if state["status"] in ("conflict", "failed") or (state["status"] == "license-required" and not all_requested):
            failed = True
    report = {"mode": "apply" if args.apply else "plan", "destination": str(dest),
              "installer": str(installer), "providers": list(records.values()), "host_managed": host}
    sys.stdout.buffer.write((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return int(args.apply and failed)


def main():
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    skills = codex / "skills"
    parser = argparse.ArgumentParser(description=__doc__, epilog="可选名称：" + ", ".join([*SOURCES, *HOST_MANAGED]))
    parser.add_argument("names", metavar="NAME", nargs="*", help="一个或多个技能名，或 all。默认查看全部计划。")
    parser.add_argument("--apply", action="store_true", help="执行安装，须写明名称或 all。")
    parser.add_argument("--dest", type=Path, default=skills, help="技能安装目录，默认 $CODEX_HOME/skills。")
    parser.add_argument("--installer", type=Path, default=skills / ".system/skill-installer/scripts/install-skill-from-github.py",
                        help="宿主安装器 Python 文件。")
    parser.add_argument("--qifei-allowed", action="store_true", help=QIFEI_TERMS)
    args = parser.parse_args()
    if args.apply and not args.names:
        parser.error("--apply 需要一个技能名、多个技能名或 all")
    if "all" in args.names and len(args.names) > 1:
        parser.error("all 应单独使用")
    unknown = set(args.names) - set(SOURCES) - set(HOST_MANAGED) - {"all"}
    if unknown:
        parser.error("未知技能：" + ", ".join(sorted(unknown)))
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
