#!/usr/bin/env python3
"""Daily, on-use updates for an installed FolioWeave. No background process."""
import argparse
from contextlib import contextmanager
from datetime import date
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4
import zipfile

sys.dont_write_bytecode = True
if __package__:
    from . import update_package as pkg
else:
    import update_package as pkg

ROOT = Path(__file__).resolve().parents[1]
MODES = ("auto", "notify", "off")


def write_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    try:
        if path.exists():
            tmp.chmod(path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, value):
    write_file(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


@contextmanager
def exclusive(folder):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (folder/"update.lock").open("a+b") as f:
        if os.name == "nt":
            import msvcrt
            if f.tell() == 0:
                f.write(b"0")
                f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def content(root, name):
    pkg.validate_name(name)
    p = root / name
    pkg.require(p.resolve() == p and not p.is_symlink(), "技能中存在符号链接，已保留原稿")
    if not p.exists():
        return None
    pkg.require(p.is_file() and p.stat().st_size <= pkg.MAX_BYTES, "目标不是普通技能文件")
    return p.read_bytes()


def fingerprint(data):
    return None if data is None else pkg.sha(data)


def restore(root, archive):
    """Restore only touched files. Do not overwrite edits made since this transaction."""
    with zipfile.ZipFile(archive) as z:
        changes = json.loads(z.read("changes.json"))
        prepared = {}
        for name, (before, after) in changes.items():
            existing = fingerprint(content(root, name))
            if existing == before:
                continue
            pkg.require(existing == after, "检测到更新后又手工修改的文件，未强制覆盖")
            data = None if before is None else z.read("old/" + name)
            pkg.require(fingerprint(data) == before, "备份内容与记录不一致")
            prepared[name] = data
    for name, data in prepared.items():
        if data is None:
            (root / name).unlink(missing_ok=True)
        else:
            write_file(root / name, data)


def smoke(root, expected):
    pkg.require(pkg.skill_version((root/"SKILL.md").read_bytes()) == expected, "安装后的版本不匹配")
    result = subprocess.run([sys.executable, "-B", str(root/"scripts"/"skill_routes.py"), "list"],
                            cwd=root, timeout=12, capture_output=True,
                            env=dict(os.environ, FOLIOWEAVE_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1"))
    pkg.require(result.returncode == 0 and "native" in {t["task"] for t in json.loads(result.stdout)["tasks"]},
                "更新后的制稿入口不可用")
    for script, op in (("personal_library.py","catalog"), ("skill_update.py","--help")):
        check = subprocess.run([sys.executable, "-B", str(root/"scripts"/script), op],
                               cwd=root, timeout=10, capture_output=True,
                               env=dict(os.environ, FOLIOWEAVE_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1"))
        pkg.require(check.returncode == 0, "技能组件导入失败")


def transact(root, folder, files, state):
    old_index = content(root, pkg.MANIFEST)
    spec = pkg.parse_manifest(old_index)
    pkg.require(spec["version"] == pkg.skill_version(content(root, "SKILL.md")), "当前入口与本地清单不匹配")
    new = pkg.parse_manifest(files[pkg.MANIFEST])
    pkg.require(spec["channel"] == new["channel"], "不能串用其他发布渠道")
    base = {**spec["files"], pkg.MANIFEST: pkg.sha(old_index)}
    before, changes = {}, {}
    for name in sorted(set(base) | set(files), key=lambda n: (n == pkg.MANIFEST, n == "SKILL.md", n)):
        wanted = fingerprint(files.get(name))
        data = content(root, name)
        if base.get(name) == wanted:
            pkg.require(fingerprint(data) == wanted, "本地受管文件缺失或已修改，保留现状：" + name)
            continue
        pkg.require(fingerprint(data) == base.get(name), "本地同名文件有改动，已保留，需先合并：" + name)
        before[name] = data
        changes[name] = [fingerprint(data), wanted]
    ident = uuid4().hex
    backup = folder / (ident + ".zip")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("changes.json", json.dumps(changes, ensure_ascii=False))
        for name, data in before.items():
            if data is not None:
                out.writestr("old/" + name, data)
    write_file(backup, buf.getvalue())
    with zipfile.ZipFile(backup) as z:
        pkg.require(z.testzip() is None, "备份校验失败")
    record = dict(channel=spec["channel"], id=ident, old=spec["version"], new=new["version"], digest=pkg.sha(buf.getvalue()))
    pending = folder/"pending.json"
    save(pending, record)
    try:
        for name, (original, _) in changes.items():
            pkg.require(fingerprint(content(root, name)) == original, "安装期间文件发生变化")
            if name in files:
                write_file(root/name, files[name])
            else:
                (root/name).unlink()
        for name in set(base) | set(files):
            pkg.require(fingerprint(content(root, name)) == fingerprint(files.get(name)), "写入后摘要不一致")
        smoke(root, new["version"])
        updated = dict(state, backup=record, checked=str(date.today()))
        save(folder/"state.json", updated)
    except Exception as exc:
        restore(root, backup)
        smoke(root, spec["version"])
        pending.unlink()
        raise pkg.Invalid("新版验证失败，已自动恢复 " + spec["version"]) from exc
    pending.unlink()
    return new["version"]


def rollback(root, folder, state, *, recovering):
    pending = folder/"pending.json"
    record = json.loads(pending.read_bytes()) if recovering else state.get("backup")
    pkg.require(record and len(record["id"]) == 32 and all(c in "0123456789abcdef" for c in record["id"]),
                "没有可用的上一个版本备份")
    pkg.require(not managed_source(root) and
                pkg.parse_manifest(content(root, pkg.MANIFEST))["channel"] == record["channel"],
                "安装渠道已变，不能套用原备份")
    backup = folder/(record["id"] + ".zip")
    pkg.require(pkg.sha(backup.read_bytes()) == record["digest"], "备份摘要不一致，未改动原版")
    if not recovering:
        pkg.require(pkg.skill_version(content(root,"SKILL.md")) == record["new"], "当前版与最近备份不匹配")
        # First verify conflicts without writing. Interrupted recovery allows either snapshot.
        with zipfile.ZipFile(backup) as z:
            for name, (_, digest) in json.loads(z.read("changes.json")).items():
                pkg.require(fingerprint(content(root, name)) == digest, "上次更新后有本地改动，未回退")
        save(pending, record)
    restore(root, backup)
    smoke(root, record["old"])
    if state.get("backup", {}).get("id") == record["id"]:
        state.pop("backup")
    state["pin"] = record["old"]
    save(folder/"state.json", state)
    pending.unlink()
    return {"status": "recovered" if recovering else "rolled_back", "version": record["old"],
            "pin": record["old"], "reload": True}


def managed_source(root):
    if not (root/".skillhub").exists():
        return False
    marker = root/".skillhub"/"metadata.json"
    pkg.require(marker.is_file() and marker.resolve() == marker, "无法核对注册中心元数据")
    meta = json.loads(marker.read_bytes())
    pkg.require(meta.get("registry", "").rstrip("/") == pkg.HUB and meta.get("namespace") == "global"
                and meta.get("slug") == pkg.NAME, "托管来源不匹配，未跨源查询")
    return meta


def location(root):
    key = pkg.sha(os.fsencode(str(root)))[:20]
    return Path.home()/".local"/"share"/pkg.NAME/"updates"/key


def installed(root):
    codex = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser()
    parents = (codex/"skills", Path.home()/".agents"/"skills", Path.home()/".claude"/"skills")
    return (root.name == pkg.NAME and root.parent in [p.resolve() for p in parents]
            and not (root/".git").exists() and (root/pkg.MANIFEST).is_file())


def run(root, action, *, mode=None, target=None):
    root = root.resolve()
    if action == "auto" and not installed(root):
        return {"status":"not_installed"}
    pkg.require(root.name == pkg.NAME and not (root/".git").exists(), "仅操作安装副本，保留开发仓库")
    folder = location(root)
    with exclusive(folder):
        config = folder/"state.json"
        state = json.loads(config.read_bytes()) if config.is_file() else {}
        pkg.require(isinstance(state, dict) and state.get("mode","auto") in MODES, "更新设置不完整")
        meta = managed_source(root)
        managed = bool(meta)
        if (folder/"pending.json").exists():
            pkg.require(not managed, "存在旧版恢复记录。托管安装请先核对官方清单")
            if action in ("auto", "rollback","apply"):
                return rollback(root, folder, state, recovering=True)
            return {"status":"recovery_required"}
        current = pkg.skill_version(content(root, "SKILL.md"))
        spec = pkg.parse_manifest(content(root, pkg.MANIFEST))
        pkg.require(spec["version"] == current, "技能版本与清单不符")
        if managed:
            pkg.require(spec["channel"] == "lwops" and meta.get("version") == current,
                        "托管安装记录与发布包不一致，请核对原安装工具")
        source = spec["channel"]
        if action == "mode":
            pkg.require(mode in MODES, "无效更新模式")
            state["mode"] = mode
        elif action == "pin":
            state["pin"] = current
        elif action == "unpin":
            state.pop("pin", None)
        elif action == "rollback":
            pkg.require(not managed, "托管安装请用原安装工具回退")
            return rollback(root, folder, state, recovering=False)
        if action in ("mode", "pin", "unpin"):
            state.pop("checked", None)
            save(config, state)
        info = {"version":current, "source":source, "managed":managed, "mode":state.get("mode","auto"),
                "pin":state.get("pin"), "checked":state.get("checked"), "previous":state.get("backup",{}).get("old")}
        if action in ("status", "mode", "pin", "unpin"):
            return dict(info, status="settings")
        pkg.require(action in ("auto","apply","check"), "未知操作")
        if os.environ.get("FOLIOWEAVE_OFFLINE") == "1":
            return dict(info,status="offline")
        if action == "auto":
            if info["mode"] == "off" or info["pin"]:
                return dict(info, status="pinned" if info["pin"] else "off")
            if state.get("checked") == str(date.today()):
                return dict(info,status="already_checked")
            state["checked"] = info["checked"] = str(date.today())
            save(config, state)  # one attempt per local day, including failed checks
        if action == "apply":
            pkg.version(target)
            pkg.require(not info["pin"], "已锁定当前版本，请先解除锁定")
        release = pkg.latest(source)
        new = release["version"]
        info["latest"] = new
        if action == "apply":
            pkg.require(target == new, "远端版本与获准版本不同，请重新核对版本")
        if pkg.version(new) <= pkg.version(current):
            return dict(info, status="current" if new == current else "ahead")
        if managed:
            return dict(info, status="managed_update",
                        preview=["skillhub","upgrade","@global/"+pkg.NAME, "--registry",pkg.HUB,
                                 "--dir",str(root),"--check","--json"],
                        message="由原注册中心的官方 CLI 核对、升级并同步安装清单。")
        if action == "check" or (action == "auto" and info["mode"] == "notify"):
            return dict(info, status="available")
        if action == "auto" and pkg.version(new)[0] != pkg.version(current)[0]:
            return dict(info,status="major_available")
        files = pkg.download(source, release)
        actual = transact(root, folder, files, state)
        return dict(info,status="updated",version=actual,previous=current,reload=True)


def execute(root, action, **opts):
    try:
        return run(root,action,**opts)
    except pkg.Invalid as exc:
        return {"status":"review", "message":str(exc)}
    except Exception as exc:
        # No tokens, HTTP bodies, private URLs or local paths in the automatic result.
        return {"status":"unavailable", "detail":type(exc).__name__,
                "message":"更新检查未完成。仅继续使用已验证的本地入口，不在本次制稿中反复重试。"}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="action",required=True)
    for op in ("status","check","auto","rollback","pin","unpin"):
        subs.add_parser(op)
    subs.add_parser("mode").add_argument("mode",choices=MODES)
    subs.add_parser("apply").add_argument("--version",required=True,dest="target")
    args=vars(parser.parse_args())
    out=execute(ROOT,**args)
    sys.stdout.buffer.write((json.dumps(out,ensure_ascii=False)+"\n").encode())
    return int(out["status"] in ("review","unavailable","recovery_required"))


if __name__ == "__main__":
    sys.exit(main())
