"""Infer scoped slide-design preferences from the user's actual revisions."""
import hashlib
import hmac
import os
import unicodedata
from collections import Counter
from itertools import groupby


WINDOW = 5
MIN_PROJECTS = 2

# A source attests that this specific choice survived in the final deck. It is
# not another vote, and changing the attribution must not refresh a project.
SOURCES = {
    "user-edit": "本人亲自修改并保留", "user-request": "本人明确要求并已落实",
    "user-selection": "本人从方案中选定并保留",
}
# Existing 2.0 clients sent no source. Require it for new dimensions only.
SOURCE_REQUIRED = ("typography", "image-ratio")

# Only these public presentation terms may become observations. The surface label
# and English key are equivalent inputs. Customer-specific prose stays in the deck.
SCENES = {
    "release": "现场发布", "management": "管理决策", "review": "经营复盘",
    "presales": "行业售前", "project-review": "项目评审", "acceptance": "项目验收",
    "self-read": "书面评审", "training": "培训授课", "general": "通用汇报",
}
PAGE_TYPES = {
    "architecture": "架构图", "flow": "流程图", "case": "应用成效", "cover": "封面",
    "overview": "总览页", "data": "数据页", "comparison": "对比页", "product": "产品页",
    "summary": "总结页", "agenda": "目录页", "timeline": "时间线", "text": "正文页",
}
ASPECTS = {
    "density": ("信息密度", {
        "concise": "突出结论，精简页内细节", "balanced": "结论与关键依据并列",
        "detailed": "保留分组细节，方便读者自阅",
    }),
    "architecture": ("架构表达", {
        "layers": "按层级呈现架构和对应模块", "flow": "沿业务或数据流向呈现架构",
        "hub": "以核心平台和外围系统的关系呈现架构",
    }),
    "title": ("标题方式", {
        "conclusion": "标题写清本页结论", "topic": "标题采用简洁的主题名称",
        "question": "标题使用听众要解决的问题",
    }),
    "body": ("正文形式", {
        "bullets": "正文分条列出要点", "paragraphs": "每个主题用一段短文说明",
        "captions": "正文用图旁短注说明要点",
    }),
    "motion": ("放映动效", {
        "static": "采用静态排版", "fade": "切页使用短淡化",
        "steps": "按讲解顺序点击揭示信息",
    }),
    "imagery": ("图片素材", {
        "screenshots": "优先用真实产品界面说明功能", "photography": "优先使用真实场景照片",
        "diagrams": "用可编辑示意图解释关系",
    }),
    "composition": ("图文构图", {
        "image-left": "主图在左，说明在右", "image-right": "说明在左，主图在右",
        "hero": "以一幅主视觉配简短图注", "grid": "用对齐的分栏并列展示内容",
    }),
    "palette": ("配色倾向", {
        "light": "使用浅色底和深色字", "dark": "使用深色底和浅色字",
        "monochrome": "以单一主色的明度区分层级",
    }),
    "typography": ("字体搭配", {
        "sans": "标题和正文均用无衬线字体", "serif": "标题和正文均用衬线字体",
        "serif-title": "标题用衬线字体，正文用无衬线字体",
        "sans-title": "标题用无衬线字体，正文用衬线字体",
    }),
    "image-ratio": ("图文比例", {
        "image-led": "图比文字占用更多版面", "equal": "图文各占约一半版面",
        "text-led": "文字比图占用更多版面",
    }),
    "chart": ("图表表达", {
        "direct-labels": "将数值直接标在图形旁", "table": "使用可查阅精确值的表格",
        "trend": "用趋势图呈现随时间的变化",
    }),
    "evidence": ("依据位置", {
        "inline": "在相关结论旁给出数据口径或依据", "footnotes": "在页脚统一列出来源",
        "appendix": "把支撑明细整理到附页",
    }),
}


def token(value):
    return unicodedata.normalize("NFKC", value).strip().casefold()


def lookup(labels, value, field):
    value = token(value)
    for key, label in labels.items():
        if value in (key, token(label)):
            return key
    raise ValueError(f"{field}请使用 catalog 中的通用选项")


def register(subparsers):
    subparsers.add_parser("catalog", help="查看允许自动学习的通用场景、页型与制作选择")
    for name, help_text in (("observe", "记录本项目最终保留的一项用户修改"),
                            ("retract", "撤回本项目对某项习惯的证据")):
        parser = subparsers.add_parser(name, help=help_text)
        parser.add_argument("--project", required=True, help="同一独立项目沿用同一标识")
        parser.add_argument("--scene", required=True, help="通用场景，见 catalog")
        parser.add_argument("--page-type", help="仅在某类页面适用时填写，见 catalog")
        parser.add_argument("--aspect", required=True, help="修改维度，见 catalog")
        if name == "observe":
            parser.add_argument("--choice", required=True, help="这次最终保留的做法，见 catalog")
            parser.add_argument("--source", help="已核实的本人选择来源，见 catalog。字体搭配和图文比例必填")


def catalog():
    return {
        "scenes": SCENES, "page_types": PAGE_TYPES,
        "aspects": {key: {"label": label, "choices": choices}
                    for key, (label, choices) in ASPECTS.items()},
        "sources": SOURCES, "source_required_for": list(SOURCE_REQUIRED),
        "window_projects": WINDOW, "minimum_support": MIN_PROJECTS,
        "majority": "strict",
    }


def table_exists(db):
    return db is not None and db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='revision_choices'"
    ).fetchone() is not None


def prepare(db):
    db.execute("CREATE TABLE IF NOT EXISTS revision_identity ("
               "id INTEGER PRIMARY KEY CHECK (id=1), salt BLOB NOT NULL)")
    db.execute("INSERT OR IGNORE INTO revision_identity VALUES (1, ?)", (os.urandom(32),))
    db.execute("""CREATE TABLE IF NOT EXISTS revision_choices (
                   seq INTEGER PRIMARY KEY, project TEXT NOT NULL, scene TEXT NOT NULL,
                   page_type TEXT NOT NULL, aspect TEXT NOT NULL, choice TEXT NOT NULL,
                   UNIQUE(project, scene, page_type, aspect))""")
    db.execute("CREATE INDEX IF NOT EXISTS revision_scope_order "
               "ON revision_choices(scene, page_type, aspect, seq DESC)")


def learned_id(scene, page_type, aspect):
    # Public vocabulary only. Choice is intentionally excluded so changes have a stable handle.
    return "learned-" + "-".join((scene, page_type or "all", aspect))


def validated(args):
    project = unicodedata.normalize("NFC", args.project.strip())
    if not project:
        raise ValueError("项目标识不能为空")
    scene = lookup(SCENES, args.scene, "场景")
    page = lookup(PAGE_TYPES, args.page_type, "页型") if args.page_type else ""
    aspect = lookup({key: item[0] for key, item in ASPECTS.items()}, args.aspect, "修改维度")
    choice = None
    if args.command == "observe":
        choice = lookup(ASPECTS[aspect][1], args.choice, "最终选择")
        source = getattr(args, "source", None)
        if source is not None:
            lookup(SOURCES, source, "本人选择来源 --source")
        elif aspect in SOURCE_REQUIRED:
            raise ValueError("请用 --source 标明已核实的本人选择来源，见 catalog")
    return project, scene, page, aspect, choice


def project_digest(db, project):
    """Hash a normalized stable project handle using this library's own salt."""
    project = unicodedata.normalize("NFC", project.strip())
    if not project:
        raise ValueError("项目标识不能为空")
    salt = db.execute("SELECT salt FROM revision_identity WHERE id=1").fetchone()[0]
    return hmac.new(salt, project.encode("utf-8"), hashlib.sha256).hexdigest()


def write(db, args):
    project, scene, page, aspect, choice = validated(args)
    ident = learned_id(scene, page, aspect)
    if args.command == "retract" and not table_exists(db):
        return {"id": ident, "retracted": False}
    prepare(db)
    # Salt differs between people's libraries; paths and filenames never enter SQLite.
    scope = (project_digest(db, project), scene, page, aspect)
    match = " WHERE project=? AND scene=? AND page_type=? AND aspect=?"
    if args.command == "retract":
        removed = db.execute("DELETE FROM revision_choices" + match, scope).rowcount
        return {"id": ident, "retracted": bool(removed)}
    previous = db.execute("SELECT choice FROM revision_choices" + match, scope).fetchone()
    if previous and previous[0] == choice:
        return {"id": ident, "changed": False}
    if previous:
        db.execute("DELETE FROM revision_choices" + match, scope)
    db.execute("INSERT INTO revision_choices(project, scene, page_type, aspect, choice) "
               "VALUES (?, ?, ?, ?, ?)", (*scope, choice))
    return {"id": ident, "changed": True}


def forget(db, ident):
    """Discard all past project votes in a scope, including currently inactive ones."""
    if not ident.startswith("learned-") or not table_exists(db):
        return False
    scopes = db.execute("SELECT DISTINCT scene, page_type, aspect FROM revision_choices")
    for scene, page_type, aspect in scopes:
        if ident == learned_id(scene, page_type, aspect):
            db.execute("DELETE FROM revision_choices WHERE scene=? AND page_type=? AND aspect=?",
                       (scene, page_type, aspect))
            return True
    return False


def scope_or_none(labels, value):
    if value:
        try:
            return lookup(labels, value, "")
        except ValueError:
            pass
    return None


def read(db, scene=None, page_type=None, all_scopes=False):
    if not table_exists(db):
        return []
    where = ""
    params = ()
    if not all_scopes:
        scene = scope_or_none(SCENES, scene)
        if not scene:
            return []
        page_type = scope_or_none(PAGE_TYPES, page_type)
        where = "WHERE scene=? AND page_type IN ('', ?)"
        params = (scene, page_type or "")
    # One row per distinct project in each group; unchanged retries keep their order.
    rows = db.execute(f"""SELECT scene, page_type, aspect, choice FROM (
                       SELECT scene, page_type, aspect, choice, seq,
                              row_number() OVER
                                (PARTITION BY scene, page_type, aspect ORDER BY seq DESC) AS rank
                       FROM revision_choices {where})
                       WHERE rank <= ? ORDER BY scene, page_type, aspect, seq DESC""",
                      (*params, WINDOW))
    result = {}
    for (s, p, a), group in groupby(rows, key=lambda row: (row[0], row[1], row[2])):
        tally = Counter(row[3] for row in group)
        total = sum(tally.values())
        winner, votes = tally.most_common(1)[0]
        if votes < MIN_PROJECTS or votes * 2 <= total:
            continue
        # During recall the matching page-specific rule follows the general rule in SQL order.
        key = (s, p, a) if all_scopes else a
        result[key] = {
            "id": learned_id(s, p, a), "scene": SCENES[s], "page_type": PAGE_TYPES.get(p, ""),
            "aspect": a, "choice": winner, "text": ASPECTS[a][1][winner],
            "projects": votes, "observed_projects": total,
        }
    return list(result.values())
