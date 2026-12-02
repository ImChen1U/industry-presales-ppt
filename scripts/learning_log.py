#!/usr/bin/env python3
"""Local feedback ledger and rollback snapshots; no model calls or auto-promotion."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import uuid
import zipfile

KINDS = {'preference', 'defect', 'tool-limit', 'product-fact'}
STATUSES = {'candidate', 'confirmed', 'rejected'}
REQUIRED = ('observation', 'change', 'validation', 'applies_when')


def record(project, event):
    if not isinstance(event, dict):
        raise ValueError('event must be a JSON object')
    if event.get('kind') not in KINDS or event.get('status') not in STATUSES:
        raise ValueError('invalid kind or status')
    if event.get('scope') not in {'project', 'skill'}:
        raise ValueError('scope must be project or skill')
    if any(not isinstance(event.get(k), str) or not event[k].strip() for k in REQUIRED):
        raise ValueError('observation/change/validation/applies_when must be non-empty strings')
    evidence = event.get('evidence')
    if not isinstance(evidence, list) or not evidence or any(not isinstance(x, str) or not x.strip() for x in evidence):
        raise ValueError('evidence must contain references; this script does not verify them')
    # Store only the documented fields, not arbitrary supplied chat dumps.
    item = {k: event[k] for k in ('kind', 'scope', 'status', *REQUIRED, 'evidence')}
    item.update(id=str(uuid.uuid4()), recorded_at=datetime.now(timezone.utc).isoformat())
    ledger = Path(project) / 'learning' / 'feedback.jsonl'
    if ledger.is_symlink() or ledger.parent.is_symlink():
        raise ValueError('refusing a symlink ledger')
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open('a', encoding='utf-8') as f:
        f.write(json.dumps(item, ensure_ascii=False) + '\n')
    return item


def snapshot(skill, output):
    root, out = Path(skill).resolve(), Path(output).resolve()
    if not (root / 'SKILL.md').is_file():
        raise ValueError('skill must contain SKILL.md')
    if out == root or root in out.parents:
        raise ValueError('snapshot must be outside the skill directory')
    if out.exists():
        raise ValueError('snapshot already exists; choose a new filename')
    skipped = {'learning', 'backups', '.git', '__pycache__', '.venv', 'node_modules'}
    files = []
    for p in sorted(root.rglob('*')):
        if not p.is_file() or any(x in skipped or x.endswith(('.profiles', '.skill')) for x in p.relative_to(root).parts):
            continue
        if p.is_symlink():
            raise ValueError('refusing symlink in snapshot: ' + str(p.relative_to(root)))
        if p.suffix.lower() not in {'.md', '.py', '.json', '.yaml', '.yml', '.txt'} and p.name != 'LICENSE':
            continue
        files.append((p, p.read_bytes()))
    manifest = {str(p.relative_to(root)): hashlib.sha256(data).hexdigest() for p, data in files}
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for p, data in files:
            z.writestr(root.name + '/' + p.relative_to(root).as_posix(), data)
        z.writestr('SNAPSHOT-SHA256.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    return {'snapshot': str(out), 'files': len(files), 'privacy_review_required_before_sharing': True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('record'); p.add_argument('--project', required=True); p.add_argument('--input', required=True)
    p = sub.add_parser('show'); p.add_argument('--project', required=True)
    p = sub.add_parser('snapshot'); p.add_argument('--skill', required=True); p.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'record':
            result = record(args.project, json.loads(Path(args.input).read_text(encoding='utf-8')))
        elif args.command == 'snapshot':
            result = snapshot(args.skill, args.out)
        else:
            p = Path(args.project) / 'learning' / 'feedback.jsonl'
            result = [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()] if p.exists() else []
        print(json.dumps(result, ensure_ascii=False, indent=2)); return 0
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr); return 2


if __name__ == '__main__':
    sys.exit(main())
