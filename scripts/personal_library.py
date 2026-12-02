#!/usr/bin/env python3
"""Keep an individual's approved presentation preferences and slide references locally."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import posixpath
import sqlite3
import sys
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


def run(args):
    default = Path.home() / ".local" / "share" / "industry-presales-ppt" / "library.sqlite3"
    db_path = Path(os.environ.get("ENTERPRISE_PPT_LIBRARY") or default).expanduser().resolve()
    if args.command in ("list", "recall"):
        if not db_path.exists():
            return contents(None, args)
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return contents(db, args)
    if args.command == "forget" and not db_path.exists():
        return {"id": args.id, "deleted": False}
    values = None
    if args.command == "sample":
        path, digest = sample_reference(args.file, args.page)
        values = (args.id, "sample", "", args.page_type, args.reason, path, args.page, digest)
    elif args.command == "prefer":
        values = (args.id, "preference", args.scene or "", "", args.text, None, None, None)
    db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(db_path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(SCHEMA)
        if args.command == "forget":
            removed = db.execute("DELETE FROM entries WHERE id=?", (args.id,)).rowcount
            return {"id": args.id, "deleted": bool(removed)}
        old = db.execute("SELECT kind FROM entries WHERE id=?", (args.id,)).fetchone()
        if old and old[0] != values[1]:
            raise ValueError("此 ID 已被另一类别使用，请另选 ID")
        db.execute("INSERT OR REPLACE INTO entries (id, kind, scene, page_type, note, path, page, sha256) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", values)
        return {"id": args.id, "saved": True}


if __name__ == "__main__":
    try:
        print(json.dumps(run(parser().parse_args()), ensure_ascii=False, indent=2))
    except (OSError, sqlite3.Error, ValueError, BadZipFile, KeyError, ET.ParseError) as error:
        sys.exit(f"个人 PPT 库操作失败：{error}")
