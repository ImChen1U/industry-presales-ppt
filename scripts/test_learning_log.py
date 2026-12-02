#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from learning_log import record, snapshot

class LearningLogTests(unittest.TestCase):
    def test_append_without_overwrite_and_no_extra_chat(self):
        with tempfile.TemporaryDirectory() as d:
            e = dict(kind='preference', scope='project', status='confirmed', observation='保留图片区域', change='只扩展文字宽度', evidence=['review-1'], validation='用户明确指示', applies_when='本页', raw_chat='do not persist')
            a, b = record(d,e), record(d,e)
            events = [json.loads(x) for x in (Path(d)/'learning/feedback.jsonl').read_text().splitlines()]
            self.assertEqual(len(events),2); self.assertNotEqual(a['id'],b['id']); self.assertNotIn('raw_chat',events[0])
    def test_reject_missing_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): record(d, {'kind':'defect','status':'confirmed','scope':'skill'})
            self.assertFalse((Path(d)/'learning/feedback.jsonl').exists())
    def test_snapshot_preserves_hashes_and_excludes_private_runtime(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'sample'; root.mkdir(); (root/'SKILL.md').write_text('sample')
            (root/'learning').mkdir(); (root/'learning/private.jsonl').write_text('private')
            for name in ('work.db.skill', 'work.db.profiles/user-a'):
                private = root / name
                private.mkdir(parents=True)
                (private / 'SKILL.md').write_text('private')
            out=Path(d)/'backup.zip'; snapshot(root,out)
            with zipfile.ZipFile(out) as z:
                self.assertEqual(z.read('sample/SKILL.md'), b'sample')
                self.assertEqual(sorted(z.namelist()), ['SNAPSHOT-SHA256.json', 'sample/SKILL.md'])
            with self.assertRaises(ValueError): snapshot(root,out)
            with self.assertRaises(ValueError): snapshot(root,root/'nested.zip')

if __name__=='__main__': unittest.main()
