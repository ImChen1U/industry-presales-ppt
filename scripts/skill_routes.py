#!/usr/bin/env python3
"""按单项制稿任务推荐技能。已安装版本在 choose 时按配置检查更新。list、--offline 和 --root 不联网。"""

import argparse
import json
import os
from pathlib import Path
import sys
import subprocess
sys.dont_write_bytecode = True
from typing import NamedTuple

if __package__:
    from .diagram_plan import planning_step, plan_pages
else:
    from diagram_plan import planning_step, plan_pages


class Stage(NamedTuple):
    role: str
    candidates: tuple
    verify: str
    fallback: str


# 候选顺序表示同一阶段内的优先级。多个阶段按序配合。
ROUTES = {
    "outline": ("组织逐页提纲并判断哪些关系需要画图", [
        Stage("plan", (), "检查故事线、主图与依据，不额外产出整稿。", "按听众问题选主图、证据和次序。"),
    ]),
    "diagram": ("设计架构与关系图", [
        Stage("plan", (), "逐条核对关系方向、范围、依据和主次。", "在指定页内设计关系，随后用目标工具制作原生节点。"),
    ]),
    "review": ("仅审阅现稿", [
        Stage("review", (), "说明页码、问题和修改建议。", "对照材料检查成稿，保留原文件。"),
    ]),
    "proposal": ("竞争性提案和比稿叙事", [
        Stage("plan", ("qifei-proposal-v2",),
              "核对提案阶段与客户材料。选用 qifei 时，须确认当前用途已有适用授权。",
              "用主技能的会议目标、证据和逐页结论组织提案。"),
    ]),
    "theme": ("建立或调整主题", [
        Stage("plan", ("theme-factory",),
              "核对指定品牌、字体和母版，检查主题能否用于目标格式。",
              "从指定母版或已认可样板提取色板、字体与版式。"),
    ]),
    "style-preview": ("比较视觉方向或制作风格预览", [
        Stage("plan", ("huashu-design", "ppt-visual"),
              "检查预览工具能否呈现同一段内容，并遵守本轮要求的方向数量。",
              "选一张代表页，用相同内容制作本轮需要的风格预览。"),
    ]),
    "layout": ("设计单页版式与视觉层级", [
        Stage("plan", ("ppt-visual",),
              "核对页面比例、素材与要保留的可编辑对象。",
              "根据本页结论、证据与既定母版直接排版。"),
    ]),
    "native": ("制作原生可编辑 PPTX", [
        Stage("execute", ("ppt-master", "pptx"),
              "检查本机生成和渲染工具，回读文字、表格、图形等原生对象。",
              "使用当前已验证的演示工具制作可编辑稿，并回读对象。"),
    ]),
    "template": ("沿用指定母版与真实版式", [
        Stage("execute", ("pptx-from-layouts", "ppt-master"),
              "读取源母版、版式与占位符，检查新页实际绑定的版式。",
              "在指定母版的副本上使用现有版式，核对占位符和品牌元素。"),
    ]),
    "edit": ("编辑既有 PPTX", [
        Stage("execute", ("pptx", "ppt-master"),
              "读取原稿目标对象，验证指定修改及其他受保护区域。",
              "用已有演示工具在原稿副本修改指定页或对象，回读并对照。"),
    ]),
    "browser-edit": ("制作浏览器可编辑的 Dashi 演示，或修改 Dashi 原稿", [
        Stage("execute", ("dashi-ppt",),
              "仅对新制 Dashi 稿或已确认的 Dashi 原稿使用其完整工具链，实测浏览器编辑、保存与回读。",
              "核实已有工具能否保存该格式。缺少编辑能力时说明限制及可交付的改稿方案。"),
    ]),
    "live-edit": ("在当前绑定的在线演示稿点选改稿", [
        Stage("execute", ("presentations:Presentations",),
              "核实当前会话有演示编辑工具、目标稿已绑定且可写，修改后回读选中对象。",
              "先核对宿主是否有等效绑定编辑入口。无法绑定时说明限制，提供目标对象的修改说明。"),
    ]),
    "motion": ("规划讲解节奏并制作原生放映动效", [
        Stage("plan", ("motion-design",),
              "确认讲解顺序、触发方式和对象终态。",
              "按讲解步骤写明每次触发、目标对象与终态。"),
        Stage("execute", ("pptx-motion-lite",),
              "检查离线编辑工具及目标对象，验证原生动画结构与实际播放效果。",
              "在支持原生动画的演示工具中实施已确定的步骤，按实际播放证据交付。"),
    ]),
    "illustration": ("为演示生成独立插图", [
        Stage("execute", ("imagegen",),
              "检查当前会话可调用的生成工具，并确认插图与用户提供的实图边界。",
              "优先使用已授权的现成素材，或制作原生可编辑示意图。需要生成实物图时说明能力缺口。"),
    ]),
}

HOST_MANAGED = {
    "presentations:Presentations": "在当前宿主技能清单中查找 presentations:Presentations 并读取其入口。",
    "imagegen": "在当前宿主技能和工具清单中核对 imagegen 的读取入口及生成工具。",
}
QIFEI_TERMS = ("qifei-proposal-v2 使用 PolyForm Noncommercial 1.0.0。仅在当前用途已获适用授权时"
               "为本次命令传入 --qifei-allowed。")
LOCAL_ENTRY = Path(__file__).resolve().parents[1] / "SKILL.md"


def default_roots():
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    return [codex / "skills", Path.home() / ".agents" / "skills", codex / "skills" / ".system"]


def key(value):
    """支持宿主命名空间、字段大小写和 Dashi PPT 等名称写法。"""
    return "-".join(value.rsplit(":", 1)[-1].casefold().replace("_", " ").split())


def declared_name(path):
    # SKILL.md 的顶层 name 是单行标量。仅查看前置元数据。
    with path.open(encoding="utf-8-sig") as source:
        if source.readline().strip() != "---":
            return ""
        for line in source:
            if line.strip() in ("---", "..."):
                break
            field, separator, value = line.partition(":")
            if separator and field.rstrip() == "name":
                return value.split("#", 1)[0].strip().strip("\"'")
    return ""


def entries(root, names):
    # 优先标准目录，兼容单个技能目录、非标准目录名及显式指定的插件技能包。
    yield root / "SKILL.md"
    for name in names:
        yield root / key(name) / "SKILL.md"
    for pattern in ("*/SKILL.md", "skills/*/SKILL.md", "*/skills/*/SKILL.md",
                    "plugins/*/skills/*/SKILL.md"):
        yield from sorted(root.glob(pattern))


def discover(roots, names):
    """只解析所选任务的候选；根目录按命令行顺序，重叠目录中的入口只读取一次。"""
    wanted = {key(name): name for name in names}
    found = {}
    visited = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in entries(root, names):
            if not path.is_file():
                continue
            physical = path.resolve()
            if physical in visited:
                continue
            visited.add(physical)
            try:
                declared = declared_name(path)
            except (OSError, UnicodeError):
                continue
            name = wanted.get(key(declared)) or wanted.get(key(path.parent.name))
            if name:
                found.setdefault(name, str(path.absolute()))
            if len(found) == len(wanted):
                return found
    return found


def candidate(name, found, qifei_allowed):
    path = found.get(name)
    item = {"skill": name, "entrypoint": path, "status": "found" if path else "missing"}
    if name in HOST_MANAGED:
        item["host_check"] = HOST_MANAGED[name]
        if not path:
            item["status"] = "check-host"
    if name == "qifei-proposal-v2":
        item["condition"] = QIFEI_TERMS
        item["use_authorized"] = qifei_allowed
    return item


def visual_review(task):
    """Keep built-in design checks independent of the installed production tool."""
    modes = {
        "native": "compose", "browser-edit": "compose", "layout": "compose", "diagram": "compose",
        "style-preview": "compare", "theme": "theme", "template": "template",
        "edit": "local", "live-edit": "local", "motion": "playback",
    }
    scope = modes.get(task)
    if scope is None:
        return None
    refs = LOCAL_ENTRY.parent / "references"
    actions = {
        "compose": "关键页用同一证据试两种实质不同的构图，渲染比较后择优。修正后复看，已有稿遵守改动范围。",
        "compare": "不同方案沿用相同内容和原图，检查阅读顺序、图文比例或分组的实质变化。",
        "theme": "在同一张真实内容页上对照颜色、字形和层次。",
        "template": "用认可的同类页核对母版、标题、基线和保留区。",
        "local": "仅对照改动对象、相邻排版和锁定区，保留原有风格。",
        "playback": "检查初态、分步揭示和终态的视觉主次，静态渲染不能验证播放。",
    }
    result = {"scope": scope, "action": actions[scope],
              "design": str(refs / "design.md"), "review": str(refs / "delivery-review.md")}
    if scope in ("compose", "compare"):
        result["industry"] = str(refs / "industry-design.md")
        result["comparison"] = str(LOCAL_ENTRY.parent / "scripts" / "visual_review.py")
    return result


def choose(task, roots, qifei_allowed, *, local=False):
    if local and task != "browser-edit":
        raise ValueError("--local 仅适用于 browser-edit 的原稿局部修改")
    purpose, stages = ROUTES[task]
    names = [name for stage in stages for name in stage.candidates]
    found = discover(roots, names) if names else {}
    plan = []
    for stage in stages:
        options = [candidate(name, found, qifei_allowed) for name in stage.candidates]
        builtin = {"skill": "industry-presales-ppt", "entrypoint": str(LOCAL_ENTRY),
                   "status": "built-in", "action": stage.fallback}
        eligible = [item for item in options
                    if item["status"] in ("found", "check-host") and item.get("use_authorized", True)]
        # check-host 是等待宿主确认的推荐。在确认失败时取下一候选或主技能。
        ordered = eligible + [builtin]
        plan.append({"role": stage.role, "selected": ordered[0], "fallbacks": ordered[1:],
                     "candidates": options, "capability_status": "unverified", "verify": stage.verify})
    result = {"task": task, "purpose": purpose}
    # Dashi 局改仍由原工具执行，仅复用既有稿件的局部核对范围。
    review_task = "edit" if local else task
    step = planning_step(review_task, LOCAL_ENTRY.parent)
    if step:
        result["diagram_plan"] = step
    if review_task in ("native","layout","template","diagram","review","proposal","edit","live-edit","browser-edit","style-preview","theme","motion"):
        scripts = LOCAL_ENTRY.parent / "scripts"
        result["deck_review"] = {
            "entry": str(scripts / "review_deck.py"),
            "profile": str(scripts / "layout_check.py"),
            "guide": str(scripts.parent / "references" / "delivery-review.md"),
            "goal": "在可读取的最终 PPTX 上检查版面和必需关系，再看渲染。限审不改，限改不扩页。",
        }
        if review_task in ("native", "layout", "diagram", "style-preview", "template"):
            result["deck_review"]["pairs"] = str(scripts.parent / "references" / "design-pairs.md")
    result["stages"] = plan
    review = visual_review(review_task)
    if review:
        result["visual_review"] = review
    return result


def main():
    parser = argparse.ArgumentParser(description="列出制稿任务或按需定位技能入口。输出用于选择和回退，实际能力由调用方核验。")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="仅列出任务、阶段和候选技能，不探查本机")
    pick = commands.add_parser("choose", help="按一项任务定位入口并输出回退路径")
    pick.add_argument("task", choices=ROUTES, help="任务标识，见 list")
    pick.add_argument("--root", action="append", type=Path, metavar="DIR",
                      help="写在 choose 之后，可重复。替代所有默认目录，可传技能集合、插件目录或技能目录。")
    pick.add_argument("--qifei-allowed", action="store_true", help=QIFEI_TERMS)
    pick.add_argument("--local", action="store_true", help="仅用于 browser-edit 局部修改 Dashi 原稿，保留其余对象和版式")
    pick.add_argument("--offline", action="store_true", help="本次不检查更新")
    pick.add_argument("--pages", type=Path, help="可选，本地 JSON 页清单，见 references/diagrams.md")
    args = parser.parse_args()
    if args.command == "list":
        result = {"tasks": [
            {"task": task, "purpose": purpose,
             "stages": [{"role": stage.role, "candidates": stage.candidates} for stage in stages]}
            for task, (purpose, stages) in ROUTES.items()
        ]}
    else:
        roots = [p.expanduser() for p in args.root] if args.root else default_roots()
        try:
            result = choose(args.task, roots, args.qifei_allowed, local=args.local)
        except ValueError as e:
            parser.error(str(e))
        if args.pages is not None:
            step = result.get("diagram_plan")
            if not step:
                parser.error("当前任务不涉及结构选图")
            try:
                items = json.loads(args.pages.read_text(encoding="utf-8-sig"))
                step["pages"] = plan_pages(items, step["scope"])
                if "deck_review" in result:
                    result["deck_review"]["pages_file"] = str(args.pages.resolve())
            except (ValueError, OSError) as e:
                parser.error(str(e))
        if not args.root:
            update = None
            try:
                if __package__:
                    from . import skill_update
                else:
                    import skill_update
                if args.offline:
                    os.environ["FOLIOWEAVE_OFFLINE"] = "1"
                if skill_update.installed(LOCAL_ENTRY.parent):
                    update = skill_update.execute(LOCAL_ENTRY.parent, "auto")
            except (ImportError, SyntaxError, OSError):
                update = {"status": "review", "message": "更新组件不可用，保留本地制稿入口，请核对原安装包。"}
            if update is not None:
                if update.get("reload"):
                    # Recompute from the new version once, without a second network request.
                    try:
                        raw = subprocess.check_output([sys.executable, "-B", str(Path(__file__).resolve()),
                                                       *sys.argv[1:], "--offline"], timeout=25)
                        result = json.loads(raw)
                    except (ValueError, OSError, subprocess.SubprocessError):
                        update["rerun"] = "请重新读取安装入口并用 --offline 选择本次任务"
                result["skill_update"] = update
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
