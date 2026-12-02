#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("provider_install.py").resolve()
FAKE_INSTALLER = """
import argparse
import json
import os
from pathlib import Path

parser = argparse.ArgumentParser()
for key in ('repo', 'ref', 'path', 'name', 'dest'):
    parser.add_argument('--' + key, required=True)
parser.add_argument('--method')
args = parser.parse_args()
with Path(os.environ['CALL_LOG']).open('a', encoding='utf-8') as stream:
    stream.write(json.dumps(vars(args)) + '\\n')
if os.getenv('TRUNCATE_NAME') == args.name and args.method != 'git':
    raise SystemExit('http.client.IncompleteRead')
target = Path(args.dest) / args.name
target.mkdir(parents=True)
if os.getenv('OMIT_ENTRY') != args.name:
    (target / 'SKILL.md').write_text('---\\nname: ' + args.name + '\\n---\\n')
if args.repo == 'tristan-mcinnis/pptx-from-layouts-skill':
    paths = ['.claude/skills/' + name + '/SKILL.md' for name in
             ('pptx-from-layouts', 'pptx-profile', 'pptx-author')]
    paths += ['.claude/skills/pptx-from-layouts/scripts/generate.py',
              '.claude/skills/pptx-from-layouts/lib/replace.py',
              '.claude/skills/pptx-from-layouts/schemas/layout_plan.py',
              '.claude/skills/pptx-from-layouts/rules/editing.md',
              '.claude/skills/pptx-profile/scripts/catalog.py',
              '.claude/skills/pptx-author/scripts/lint_hints.py',
              'templates/inner-chapter.pptx', 'templates/inner-chapter-config.json', 'LICENSE', 'requirements.txt']
    for path in paths:
        if path != os.getenv('OMIT_RESOURCE'):
            (target / path).parent.mkdir(parents=True, exist_ok=True)
            (target / path).write_text(path)
if os.getenv('FAIL_INSTALL') == args.name:
    raise SystemExit('fixture failed after writing files')
"""


class ProviderInstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dest = self.root / "new" / "skills"
        self.log = self.root / "calls.jsonl"
        self.installer = self.root / "fixture installer.py"
        self.installer.write_text(FAKE_INSTALLER, encoding="utf-8")
        self.env = dict(os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / "codex"),
                        CALL_LOG=str(self.log), PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="ascii")

    def run_cli(self, *args, code=0, **env):
        result = subprocess.run([sys.executable, str(SCRIPT), "--dest", str(self.dest),
                                 "--installer", str(self.installer), *args],
                                env=dict(self.env, **env), cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout.decode("utf-8"))

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_default_plan_is_read_only_and_host_skills_are_separate(self):
        report = self.run_cli()
        self.assertEqual(report["mode"], "plan")
        self.assertEqual(len(report["providers"]), 11)
        self.assertEqual({s["name"] for s in report["host_managed"]}, {"presentations:Presentations", "imagegen"})
        for item in report["providers"]:
            self.assertRegex(item["ref"], r"^[0-9a-f]{40}$")
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.dest.parent.exists())
        report = self.run_cli("--apply", "imagegen")
        self.assertEqual(report["providers"], [])
        self.assertFalse(self.dest.parent.exists())

    def test_installs_pinned_packages_and_skips_on_repeat(self):
        report = self.run_cli("--apply", "huashu-design", "pptx-from-layouts")
        self.assertEqual([p["status"] for p in report["providers"]], ["installed", "installed"])
        huashu, layouts = self.calls()
        self.assertEqual((huashu["repo"], huashu["ref"], huashu["path"]),
                         ("alchaincyf/huashu-design", "59065698ad63f87ea1532c126c87f488d4f93fd6", "."))
        self.assertEqual(layouts["path"], ".")
        self.assertEqual(layouts["name"], "46e7c6638305bcb424f257b5c49dcd2603dc71ea")
        entry = self.dest / "huashu-design" / "SKILL.md"
        entry.write_text("local changes")
        report = self.run_cli("huashu-design", "--apply")
        self.assertEqual(report["providers"][0]["status"], "already-installed")
        self.assertEqual(entry.read_text(), "local changes")
        self.assertEqual(len(self.calls()), 2)

    def test_layout_bundle_preserves_templates_and_repairs_partial_links(self):
        report = self.run_cli("--apply", "pptx-from-layouts")
        bundle = Path(report["providers"][0]["bundle"]).resolve()
        for name in ("pptx-from-layouts", "pptx-profile", "pptx-author"):
            link = self.dest / name
            self.assertTrue(link.is_symlink())
            self.assertFalse(Path(os.readlink(link)).is_absolute())
            self.assertEqual(link.resolve(), bundle / ".claude" / "skills" / name)
            self.assertTrue((link.resolve().parents[2] / "templates" / "inner-chapter.pptx").is_file())
        (self.dest / "pptx-author").unlink()
        plan = self.run_cli("pptx-from-layouts")["providers"][0]
        self.assertEqual(plan["links_to_create"], ["pptx-author"])
        self.run_cli("--apply", "pptx-from-layouts")
        self.assertTrue((self.dest / "pptx-author" / "SKILL.md").is_file())
        report = self.run_cli("--apply", "pptx-from-layouts")
        self.assertEqual(report["providers"][0]["status"], "already-installed")
        self.assertEqual(len(self.calls()), 1)

    def test_flat_layout_skill_and_incomplete_upstream_are_reported(self):
        report = self.run_cli("--apply", "pptx-from-layouts", OMIT_RESOURCE="templates/inner-chapter.pptx", code=1)
        self.assertEqual(report["providers"][0]["status"], "failed")
        self.assertFalse((self.dest / "pptx-from-layouts").exists())
        flat = self.dest / "pptx-from-layouts"
        flat.mkdir()
        (flat / "SKILL.md").write_text("local edition")
        report = self.run_cli("--apply", "pptx-from-layouts", code=1)
        self.assertEqual(report["providers"][0]["status"], "conflict")
        self.assertEqual((flat / "SKILL.md").read_text(), "local edition")
        self.assertFalse((self.dest / "pptx-profile").exists())
        self.assertEqual(len(self.calls()), 1)

    def test_manual_entry_when_directory_links_unavailable(self):
        shim = self.root / "host-without-symlinks"
        shim.mkdir()
        (shim / "sitecustomize.py").write_text(
            "import os\ndef unavailable(*args, **kwargs):\n    raise PermissionError('fixture')\nos.symlink = unavailable\n"
        )
        report = self.run_cli("--apply", "pptx-from-layouts", code=1, PYTHONPATH=str(shim))
        provider = report["providers"][0]
        self.assertEqual(provider["status"], "failed")
        self.assertIn("直接从资源目录读取技能入口", provider["detail"])
        self.assertTrue((Path(provider["bundle"]) / ".claude/skills/pptx-author/SKILL.md").is_file())
        self.run_cli("--apply", "pptx-from-layouts")
        self.assertEqual(len(self.calls()), 1)

    def test_qifei_license_and_companion(self):
        report = self.run_cli("--apply", "qifei-proposal-v2", code=1)
        self.assertEqual([p["status"] for p in report["providers"]], ["license-required"] * 2)
        self.assertFalse(self.dest.exists())
        self.run_cli("--apply", "qifei-proposal-v2", "--qifei-allowed")
        self.assertEqual([c["name"] for c in self.calls()], ["grill-me-lite", "qifei-proposal-v2"])
        self.assertEqual([c["path"] for c in self.calls()], ["skills/grill-me-lite", "skills/qifei-proposal-v2"])

    def test_all_skips_license_restricted_names(self):
        report = self.run_cli("--apply", "all")
        self.assertEqual([p["name"] for p in report["providers"] if p["status"] == "license-required"],
                         ["grill-me-lite", "qifei-proposal-v2"])
        self.assertEqual(len(self.calls()), 9)

    def test_existing_abnormal_directory_and_broken_link_are_protected(self):
        empty = self.dest / "pptx"
        empty.mkdir(parents=True)
        (self.dest / "dashi-ppt").symlink_to(self.root / "nowhere")
        report = self.run_cli("--apply", "pptx", "dashi-ppt", code=1)
        self.assertEqual([p["status"] for p in report["providers"]], ["conflict"] * 2)
        self.assertEqual(list(empty.iterdir()), [])
        self.assertTrue((self.dest / "dashi-ppt").is_symlink())
        self.assertEqual(self.calls(), [])

    def test_partial_install_is_cleaned_and_retryable_and_other_skills_continue(self):
        report = self.run_cli("--apply", "qifei-proposal-v2", "ppt-visual", "--qifei-allowed",
                              code=1, FAIL_INSTALL="grill-me-lite")
        self.assertEqual([p["status"] for p in report["providers"]], ["failed", "failed", "installed"])
        self.assertEqual({p.name for p in self.dest.iterdir()}, {"ppt-visual"})
        self.run_cli("--apply", "qifei-proposal-v2", "--qifei-allowed")
        report = self.run_cli("--apply", "pptx", OMIT_ENTRY="pptx", code=1)
        self.assertEqual(report["providers"][0]["status"], "failed")
        self.assertFalse((self.dest / "pptx").exists())

    def test_interrupted_archive_uses_host_git_mode_once(self):
        report = self.run_cli("--apply", "huashu-design", TRUNCATE_NAME="huashu-design")
        self.assertEqual(report["providers"][0]["status"], "installed")
        self.assertEqual([call["method"] for call in self.calls()], [None, "git"])


if __name__ == "__main__":
    unittest.main()
