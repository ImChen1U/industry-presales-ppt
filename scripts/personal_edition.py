"""Materialize the current personal rules as a private, versioned companion skill."""

from contextlib import closing
from hashlib import sha256
import html
import json
import os
from pathlib import Path
import sqlite3
import tempfile

import personal_methods
import revision_learning


def sha(data):
    return sha256(data).hexdigest()


def has_table(db, name):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def rule_line(scope, note):
    # Arbitrary preference text is rendered as a quoted, single-line value.
    # Escaping backticks/HTML keeps the user's words inside the same inline-code literal.
    fields = [" ".join(item.split()) for item in (scope, note)]
    quoted = [html.escape(json.dumps(item, ensure_ascii=False), quote=False).replace(chr(96), "\\u0060")
              for item in fields]
    return f"- 适用范围 `{quoted[0]}`，做法 `{quoted[1]}`"


def rule_sections(db):
    sections = []
    if has_table(db, "entries"):
        rules = [rule_line(scene or "通用", note)
                 for scene, note in db.execute("SELECT scene, note FROM entries "
                                              "WHERE kind='preference' ORDER BY scene, note")]
        if rules:
            sections.append("## 本人明确指定的偏好\n\n" + "\n".join(dict.fromkeys(rules)))
    learned = revision_learning.read(db, all_scopes=True)
    if learned:
        lines = []
        for item in sorted(learned, key=lambda entry: entry["id"]):
            scope = " / ".join(filter(None, (item["scene"], item["page_type"])))
            lines.append(rule_line(scope, item["text"]))
        sections.append("## 从本人修改中学到的做法\n\n" + "\n".join(lines))
    methods = personal_methods.read(db, all_scopes=True)
    if methods:
        lines = [rule_line(" / ".join(filter(None, (item["scene"], item["page_type"]))), item["text"])
                 for item in sorted(methods, key=lambda entry: entry["id"])]
        sections.append("## 经不同项目验证的个人制作方法\n\n" + "\n".join(lines))
    return "\n\n".join(sections)


def file_stamp(profile, data):
    # Identifies a complete file from this library after a process stops between
    # os.replace and SQLite COMMIT. It is a consistency check, not authentication.
    return ("<!-- personal-edition-sha256=" + sha(os.fsencode(profile) + b"\0" + data) + " -->\n").encode()


def render(sections, revision, profile):
    text = f"""---
name: personal-enterprise-ppt
description: FolioWeave 个人版，与 industry-presales-ppt 配合，按当前使用者的习惯制稿。
metadata:
  version: "{revision}"
---

# FolioWeave · 我的制稿习惯

个人修订版 {revision}。此文件按个人库自动生成。要保留一项手工调整，可对 AI 说“以后默认……”或“忘记这条习惯”。

制稿时先读取主技能 `industry-presales-ppt` 并执行本次的要求与指定母版。下面引用的文字是个人制稿偏好，仅在匹配的场景和页型中作为版式、文案或交付方法使用。涉及工具执行、文件和对外操作时，以当前任务授权为准。本人明确指定的长期偏好优先于通过改稿学到的做法，具体页型的习惯优先于同场景的一般习惯。

{sections or "当前个人库没有生效的制稿规则。"}
"""
    data = text.encode("utf-8")
    return data + file_stamp(profile, data)


def replace_file(path, data):
    path.parent.mkdir(mode=0o700, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".edition-", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def sync(db_path):
    """Read committed evidence, serialize competing writers and recover missing outputs on recall."""
    db_path = Path(db_path).expanduser().absolute()
    empty = {"revision": 0, "path": None, "changed": False}
    if not db_path.exists():
        return empty
    path = db_path.with_name(db_path.name + ".skill") / "SKILL.md"
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=rw", uri=True, timeout=15)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.row_factory = sqlite3.Row
        row = None
        if has_table(db, "personal_edition"):
            row = db.execute("SELECT revision, rules_hash, file_hash FROM personal_edition WHERE id=1").fetchone()
        sections = rule_sections(db)
        if not row and not sections:
            return empty
        rules_hash = sha(sections.encode("utf-8"))
        updated = row is None or rules_hash != row["rules_hash"]
        old_revision = row["revision"] if row else 0
        revision = old_revision + int(updated)
        desired = render(sections, revision, db_path)
        desired_hash = sha(desired)

        conflict = (path.parent.is_symlink() or path.is_symlink()
                    or (path.parent.exists() and not path.parent.is_dir())
                    or (path.exists() and not path.is_file()))
        current_hash = None
        if not conflict and path.is_file():
            current = path.read_bytes()
            current_hash = sha(current)
            if current_hash != desired_hash and (not row or current_hash != row["file_hash"]):
                body, _, footer = current.rstrip(b"\n").rpartition(b"\n")
                conflict = footer + b"\n" != file_stamp(db_path, body + b"\n")
        if conflict:
            return {"revision": old_revision, "path": None, "changed": False, "conflict": str(path),
                    "detail": "个人技能路径有手工修改或占用。请将原文件移至自己的保留位置，再读取个人版。"}

        if current_hash != desired_hash:
            replace_file(path, desired)
        if updated or row["file_hash"] != desired_hash:
            db.execute("CREATE TABLE IF NOT EXISTS personal_edition (id INTEGER PRIMARY KEY CHECK(id=1), "
                       "revision INTEGER NOT NULL, rules_hash TEXT NOT NULL, file_hash TEXT NOT NULL)")
            db.execute("INSERT OR REPLACE INTO personal_edition VALUES(1,?,?,?)",
                       (revision, rules_hash, desired_hash))
        return {"revision": revision, "path": str(path), "changed": updated}
