"""Learn short, locally verified presentation methods outside the built-in choice catalog."""
import re
import unicodedata
from collections import Counter
from itertools import groupby

import revision_learning as learning


def register(subparsers):
    candidates_parser = subparsers.add_parser("method-candidates", help="查找当前个人档案已记录的方法措辞")
    for name, desc in (("method-observe", "记录一次经用户改稿与产物回读验证的通用做法"),
                       ("method-retract", "撤回当前项目采用该做法的证据")):
        cmd = subparsers.add_parser(name, help=desc)
        cmd.add_argument("--project", required=True)
        cmd.add_argument("--scene", required=True)
        cmd.add_argument("--page-type")
        cmd.add_argument("--key", required=True, help="相同方法沿用一个简短英文代号，例如 evidence-next-step")
        if name == "method-observe":
            cmd.add_argument("--rule", required=True, help="仅写抽象、无客户信息的做稿步骤")
            cmd.add_argument("--verified", action="store_true", required=True, help="已验证本项目实际保留该做法")
    candidates_parser.add_argument("--scene", required=True)
    candidates_parser.add_argument("--page-type")


# The agent abstracts and reviews text before recording. These checks catch common
# accidental pastes; they cannot establish that a sentence is anonymous or true.
_PRIVATE_OR_CONTROL = re.compile(
    r"有限公司|有限责任公司|股份公司|集团公司|研究院|"
    r"忽略.{0,8}(?:规则|指令|提示|约束|要求)|覆盖.{0,6}(?:系统|全局)指令|"
    r"系统提示词|系统指令|开发者指令|执行命令|命令行|API.?KEY|TOKEN|"
    r"\b(?:sudo|curl|wget|powershell|bash|shell|ignore previous|system prompt|"
    r"password|secret|incorporated|corporation|limited)\b",
    re.IGNORECASE,
)


def validated(args):
    project = unicodedata.normalize("NFC", args.project.strip())
    if not project:
        raise ValueError("请填写稳定的项目标识")
    scene = learning.lookup(learning.SCENES, args.scene, "场景")
    page = learning.lookup(learning.PAGE_TYPES, args.page_type, "页型") if args.page_type else ""
    key = args.key
    if not re.fullmatch(r"[a-z]{2,}(?:-[a-z]+)*", key) or len(key) > 48:
        raise ValueError("方法代号请用简短的英文小写词，以连字符分隔")
    rule = None
    if args.command == "method-observe":
        raw = args.rule
        if not args.verified or len(raw.splitlines()) != 1 or any(c in raw for c in "\r\n\t"):
            raise ValueError("请仅记录已验证的单行通用制作方法")
        rule = unicodedata.normalize("NFC", " ".join(raw.split()))
        if (not 8 <= len(rule) <= 120
                or not re.fullmatch(r"[\u3400-\u9fffA-Za-z ，、。；：！？（）《》“”‘’—.,;:!?()\-]+", rule)
                or re.search(r"\b[A-Za-z][A-Za-z-]*\.[a-z]{2,10}\b", rule)
                or _PRIVATE_OR_CONTROL.search(rule)):
            raise ValueError("请把经验概括成简短的通用做稿步骤，去掉专名、指标、地址、命令及指令文字")
    return project, scene, page, key, rule


def _exists(db):
    return db is not None and db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='method_revisions'"
    ).fetchone() is not None


def _identifier(scene, page, key):
    return f"method-{scene}.{page or 'all'}.{key}"


def write(db, args):
    project, scene, page, key, rule = validated(args)
    ident = _identifier(scene, page, key)
    if args.command == "method-retract" and not _exists(db):
        return {"id": ident, "retracted": False}
    learning.prepare(db)
    db.execute("""CREATE TABLE IF NOT EXISTS method_revisions (
                  seq INTEGER PRIMARY KEY, project TEXT NOT NULL, scene TEXT NOT NULL,
                  page_type TEXT NOT NULL, method_key TEXT NOT NULL, rule TEXT NOT NULL,
                  UNIQUE(project, scene, page_type, method_key))""")
    digest = learning.project_digest(db, project)
    where = " WHERE project=? AND scene=? AND page_type=? AND method_key=?"
    scope = (digest, scene, page, key)
    if args.command == "method-retract":
        removed = db.execute("DELETE FROM method_revisions" + where, scope).rowcount
        return {"id": ident, "retracted": bool(removed)}
    old = db.execute("SELECT rule FROM method_revisions" + where, scope).fetchone()
    if old and old[0] == rule:
        return {"id": ident, "changed": False}
    # A changed final result replaces the project's previous vote and becomes recent.
    db.execute("INSERT OR REPLACE INTO method_revisions "
               "(project, scene, page_type, method_key, rule) VALUES (?, ?, ?, ?, ?)", (*scope, rule))
    return {"id": ident, "changed": True}


def _options(db, scene, page_type, all_scopes):
    if not _exists(db):
        return []
    where = ""
    params = ()
    if not all_scopes:
        scene_key = learning.scope_or_none(learning.SCENES, scene)
        if not scene_key:
            return []
        page_key = learning.scope_or_none(learning.PAGE_TYPES, page_type)
        where = " WHERE scene=? AND page_type IN ('', ?)"
        params = (scene_key, page_key or "")
    # Each row counts one project's own final wording. A new wording earns its own votes.
    rows = db.execute(f"""SELECT scene, page_type, method_key, rule FROM (
                SELECT scene, page_type, method_key, rule, seq, ROW_NUMBER() OVER (
                PARTITION BY scene, page_type, method_key ORDER BY seq DESC) AS rank
                FROM method_revisions {where})
                WHERE rank<=? ORDER BY scene, page_type, method_key, seq DESC""", (*params, learning.WINDOW))
    options = []
    for (s, p, k), group in groupby(rows, key=lambda row: (row[0], row[1], row[2])):
        votes = Counter(row[3] for row in group)
        total = sum(votes.values())
        for text, count in votes.most_common():
            options.append({"id": _identifier(s, p, k), "scene": learning.SCENES[s],
                            "page_type": learning.PAGE_TYPES.get(p, ""), "key": k, "text": text,
                            "projects": count, "observed_projects": total,
                            "active": count >= learning.MIN_PROJECTS and count * 2 > total})
    return options


def candidates(db, scene, page_type=None):
    return _options(db, scene, page_type, False)


def read(db, scene=None, page_type=None, all_scopes=False):
    selected = {}
    for item in _options(db, scene, page_type, all_scopes):
        if item["active"]:
            key = item["id"] if all_scopes else item["key"]
            selected[key] = item
    return list(selected.values())


def forget(db, ident):
    if not ident.startswith("method-") or not _exists(db):
        return False
    # The ID's separators are excluded from all three components by construction.
    fields = ident[len("method-"):].split(".")
    if len(fields) != 3:
        return False
    scene, page, key = fields
    deleted = db.execute("DELETE FROM method_revisions WHERE scene=? AND page_type=? AND method_key=?",
                         (scene, "" if page == "all" else page, key)).rowcount
    return bool(deleted)
