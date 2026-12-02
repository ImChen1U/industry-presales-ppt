#!/usr/bin/env python3
"""Read and evolve the current person’s presentation skill from scoped revisions."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import posixpath
import sqlite3
import sys
import unicodedata

import personal_edition
import personal_methods
import revision_learning
from contextlib import closing
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('preference', 'sample')),
    scene TEXT NOT NULL DEFAULT '',
    page_type TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL,
    path TEXT,
    page INTEGER,
    sha256 TEXT
)
"""


def nonempty(value):
    value = value.strip()
    if not value:
        raise argparse.ArgumentTypeError("请填写非空文字")
    return value


def parser():
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("--profile", type=nonempty, help="共享系统登录时使用的稳定个人档案代号；也可设置 ENTERPRISE_PPT_PROFILE")
    sub = command.add_subparsers(dest="command", required=True)
    recall = sub.add_parser("recall", help="读取当前场景的偏好和指定页型的样板")
    recall.add_argument("--scene", type=nonempty)
    recall.add_argument("--page-type", type=nonempty)
    pref = sub.add_parser("prefer", help="保存或更新已明确的个人偏好")
    pref.add_argument("--id", required=True, type=nonempty)
    pref.add_argument("--scene", type=nonempty)
    pref.add_argument("--text", required=True, type=nonempty)
    sample = sub.add_parser("sample", help="索引一张已经认可的本地 PPTX 页面")
    sample.add_argument("--id", required=True, type=nonempty)
    sample.add_argument("--page-type", required=True, type=nonempty)
    sample.add_argument("--file", required=True, type=Path)
    sample.add_argument("--page", required=True, type=int)
    sample.add_argument("--reason", required=True, type=nonempty)
    sub.add_parser("list", help="查看本人的全部记录")
    forget = sub.add_parser("forget", help="删除指定 ID 的记录")
    forget.add_argument("--id", required=True, type=nonempty)
    sub.add_parser("edition", help="查看或恢复本人的当前技能文件与修订版号")
    revision_learning.register(sub)
    personal_methods.register(sub)
    return command


def hash_stream(stream):
    result = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        result.update(chunk)
    return result.hexdigest()


def sample_reference(path, page):
    path = path.expanduser().resolve(strict=True)
    if path.suffix.casefold() != ".pptx":
        raise ValueError("请选择 .pptx 演示文稿")
    with path.open("rb") as stream:
        with ZipFile(stream) as deck:
            presentation = ET.fromstring(deck.read("ppt/presentation.xml"))
            order = presentation.findall("{*}sldIdLst/{*}sldId")
            if not 1 <= page <= len(order):
                raise ValueError(f"页码应在 1 至 {len(order)} 之间")
            rid = next((v for k, v in order[page - 1].attrib.items() if k.endswith("}id")), None)
            relationships = ET.fromstring(deck.read("ppt/_rels/presentation.xml.rels"))
            link = next((r for r in relationships if r.get("Id") == rid), None)
            if link is None or link.get("TargetMode") == "External" or not link.get("Type", "").endswith("/slide"):
                raise ValueError("指定页面的文稿内部引用无效")
            target = link.get("Target", "")
            member = posixpath.normpath(posixpath.join("/ppt", target)).lstrip("/")
            deck.getinfo(member)
        stream.seek(0)
        digest = hash_stream(stream)
    return str(path), digest


def status(path, digest):
    try:
        with Path(path).open("rb") as source:
            return "ready" if hash_stream(source) == digest else "changed"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"


def contents(db, args):
    report = {"preferences": [], "samples": []}
    if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entries'").fetchone():
        return report
    query = "SELECT * FROM entries"
    params = ()
    if args.command == "recall":
        query += " WHERE (kind='preference' AND scene IN ('', ?)) OR (kind='sample' AND page_type=?)"
        params = (args.scene or "", args.page_type)
    checked = {}
    for row in db.execute(query + " ORDER BY scene, page_type, id", params):
        if row["kind"] == "preference":
            report["preferences"].append({"id": row["id"], "scene": row["scene"], "text": row["note"]})
        else:
            key = (row["path"], row["sha256"])
            if key not in checked:
                checked[key] = status(*key)
            report["samples"].append({"id": row["id"], "page_type": row["page_type"],
                                      "file": row["path"], "page": row["page"], "reason": row["note"],
                                      "sha256": row["sha256"], "source_status": checked[key]})
    return report


def library_path(profile):
    default = Path.home() / ".local" / "share" / "industry-presales-ppt" / "library.sqlite3"
    base = Path(os.environ.get("ENTERPRISE_PPT_LIBRARY") or default).expanduser().absolute()
    who = profile or os.environ.get("ENTERPRISE_PPT_PROFILE")
    if who is None:
        return base
    who = unicodedata.normalize("NFC", who.strip())
    if not who or len(who) > 256 or any(unicodedata.category(c).startswith("C") for c in who):
        raise ValueError("请使用稳定、非空且不含控制字符的个人档案代号")
    code = hashlib.sha256(who.encode("utf-8")).hexdigest()
    return base.with_name(base.name + ".profiles") / code / "library.sqlite3"


def lookup(db_path, args):
    def report(db):
        if args.command == "method-candidates":
            return {"candidates": personal_methods.candidates(db, args.scene, args.page_type)}
        result = contents(db, args)
        scene = getattr(args, "scene", None)
        page_type = getattr(args, "page_type", None)
        all_scopes = args.command == "list"
        for key, module in (("learned", revision_learning), ("methods", personal_methods)):
            items = module.read(db, scene, page_type, all_scopes=all_scopes)
            if items:
                result[key] = items
        return result
    if not db_path.exists():
        return report(None)
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=15)) as db:
        db.row_factory = sqlite3.Row
        return report(db)


def update(db, args, values):
    db.execute("BEGIN IMMEDIATE")
    db.row_factory = sqlite3.Row
    if args.command in ("observe", "retract"):
        return revision_learning.write(db, args)
    if args.command in ("method-observe", "method-retract"):
        return personal_methods.write(db, args)
    db.execute(SCHEMA)
    if args.command == "forget":
        # Preserve v1.4 user-defined IDs, even if one resembles a generated ID.
        removed = db.execute("DELETE FROM entries WHERE id=?", (args.id,)).rowcount
        removed = revision_learning.forget(db, args.id) or bool(removed)
        removed = personal_methods.forget(db, args.id) or removed
        return {"id": args.id, "deleted": removed}
    old = db.execute("SELECT kind FROM entries WHERE id=?", (args.id,)).fetchone()
    if not old and args.id.startswith(("learned-", "method-")):
        raise ValueError("此 ID 前缀用于自动记录，请换一个个人偏好或样板 ID")
    if old and old[0] != values[1]:
        raise ValueError("此 ID 已被另一类别使用，请另选 ID")
    db.execute("INSERT OR REPLACE INTO entries (id, kind, scene, page_type, note, path, page, sha256) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", values)
    return {"id": args.id, "saved": True}


def current_edition(db_path):
    try:
        return personal_edition.sync(db_path)
    except (PermissionError, sqlite3.OperationalError, OSError) as err:
        # A v1.4 database may be provided as a read-only resource. Its existing
        # preferences still work even if a companion skill cannot be materialized.
        if isinstance(err, sqlite3.OperationalError):
            readonly = "readonly" in str(err).lower() or "read-only" in str(err).lower()
        else:
            readonly = err.errno in (errno.EROFS, errno.EACCES, errno.EPERM)
        if not readonly:
            raise
        return {"path": None, "changed": False, "status": "read-only",
                "detail": "个人库或个人技能目录只读；可使用已存规则，恢复写权限后再生成个人技能文件。"}


def run(args):
    if args.command == "catalog":
        return revision_learning.catalog()
    db_path = library_path(args.profile)
    if args.command == "edition":
        return current_edition(db_path)
    if args.command in ("list", "recall", "method-candidates"):
        result = lookup(db_path, args)
        if args.command != "method-candidates":
            # Also repair an interrupted materialization on the next task.
            edition = current_edition(db_path)
            skill_applies = (edition.get("path") and (args.command == "list" or any(result.values())))
            if skill_applies or edition.get("conflict") or edition.get("status"):
                result["edition"] = edition
        return result
    if args.command == "forget" and not db_path.exists():
        return {"id": args.id, "deleted": False}
    values = None
    if args.command in ("observe", "retract", "method-observe", "method-retract"):
        module = personal_methods if args.command.startswith("method-") else revision_learning
        module.validated(args)
        if args.command.endswith("retract") and not db_path.exists():
            return {"retracted": False}
    elif args.command == "sample":
        path, digest = sample_reference(args.file, args.page)
        values = (args.id, "sample", "", args.page_type, args.reason, path, args.page, digest)
    elif args.command == "prefer":
        values = (args.id, "preference", args.scene or "", "", args.text, None, None, None)
    db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(db_path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(db_path, timeout=15)) as db, db:
        result = update(db, args, values)
    edition = current_edition(db_path)
    if edition["path"] or edition.get("conflict") or edition.get("status"):
        result["edition"] = edition
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(run(parser().parse_args()), ensure_ascii=False, indent=2))
    except (OSError, sqlite3.Error, ValueError, BadZipFile, KeyError, ET.ParseError) as error:
        sys.exit(f"个人 PPT 库操作失败：{error}")
