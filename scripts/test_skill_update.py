"""Use only isolated home directories and simulated release responses."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import skill_update as app, update_package as pkg
else:
    import skill_update as app, update_package as pkg

HERE = Path(__file__).resolve().parent


def fixture(v, source="github"):
    original = (HERE.parent/"SKILL.md").read_bytes()
    current = pkg.skill_version(original)
    data = {p: (HERE.parent/p).read_bytes() for p in pkg.REQUIRED}
    data["LICENSE" if source == "github" else "LICENSE.txt"] = b"example"
    data["SKILL.md"] = original.replace(current.encode(), v.encode())
    data["README.md"] = ("example " + v).encode()
    data["references/v" + v + ".md"] = b"replace me"
    return index(data, v, source)


def index(data, v, source="github"):
    obj = {"format":1, "version":v, "name":pkg.NAME, "channel":source,
           "files":{k:pkg.sha(val) for k,val in data.items() if k != pkg.MANIFEST}}
    data[pkg.MANIFEST] = json.dumps(obj).encode()
    return data


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        host = self.home / ".codex"
        self.root = host/"skills"/pkg.NAME
        self.folder = app.location
        self.prefs = self.home/".local"/"share"/pkg.NAME/"library.sqlite3"
        self.prefs.parent.mkdir(parents=True)
        self.prefs.write_bytes(b"personal preferences placeholder")
        self.initial = fixture("2.1.0")
        self.install(self.initial)
        env = patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                         CODEX_HOME=str(host), FOLIOWEAVE_OFFLINE="")
        env.start()
        self.addCleanup(env.stop)
        for func, default in [("latest", {"version":"2.2.0"}), ("download",fixture("2.2.0"))]:
            m = patch.object(pkg,func,return_value=default)
            setattr(self,func,m.start())
            self.addCleanup(m.stop)

    def install(self, files):
        for name, contents in files.items():
            p = self.root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(contents)

    def check_original(self):
        self.assertEqual(self.prefs.read_bytes(),b"personal preferences placeholder")
        for name, data in self.initial.items():
            self.assertEqual((self.root/name).read_bytes(),data,name)
        self.assertFalse((self.root/"references/v2.2.0.md").exists())

    def act(self, cmd="auto", **kw):
        return app.run(self.root,cmd,**kw)

    def test_daily_check_backup_recovery_and_pin(self):
        extra = self.root/"references/private.md"
        extra.write_bytes(b"not published")
        self.assertEqual(self.act()["status"],"updated")
        self.assertEqual(self.act()["status"],"already_checked")
        self.assertEqual(self.act("status")["previous"],"2.1.0")
        self.latest.assert_called_once_with("github")
        self.assertEqual(self.act("rollback")["version"],"2.1.0")
        self.assertEqual(self.act()["status"],"pinned")
        self.check_original()
        self.assertEqual(extra.read_bytes(),b"not published")
        self.act("unpin")
        self.assertEqual(self.act()["status"],"updated")

    def test_never_install_a_downgrade_or_unapproved_major(self):
        self.latest.return_value={"version":"1.9.9"}
        self.assertEqual(self.act()["status"],"ahead")
        self.act("mode",mode="auto")
        self.latest.return_value={"version":"3.0.0"}
        self.assertEqual(self.act()["status"],"major_available")
        with self.assertRaises(pkg.Invalid):
            self.act("apply",target="3.0.1")
        self.download.assert_not_called()
        self.download.return_value=fixture("3.0.0")
        self.assertEqual(self.act("apply",target="3.0.0")["version"],"3.0.0")

    def test_pin_off_notify_offline_and_check_only(self):
        self.act("pin")
        self.assertEqual(self.act()["status"],"pinned")
        with self.assertRaises(pkg.Invalid):
            self.act("apply",target="2.2.0")
        self.act("unpin")
        self.act("mode",mode="off")
        self.assertEqual(self.act()["status"],"off")
        self.act("mode",mode="notify")
        with patch.dict(os.environ,FOLIOWEAVE_OFFLINE="1"):
            for op in ("auto","check","apply"):
                self.assertEqual(self.act(op)["status"],"offline")
        self.latest.assert_not_called()
        self.assertEqual(self.act()["status"],"available")
        self.assertEqual(self.act("check")["status"],"available")
        self.download.assert_not_called()
        self.check_original()

    def test_failure_does_not_repeat_or_print_remote_url(self):
        self.latest.side_effect=TimeoutError("private-data")
        result=app.execute(self.root,"auto")
        self.assertEqual(result["status"],"unavailable")
        self.assertNotIn("private-data",str(result))
        self.assertEqual(self.act()["status"],"already_checked")
        self.latest.assert_called_once()
        self.check_original()

    def test_preserve_local_edit_even_when_upstream_unchanged(self):
        file = self.root/"references/diagrams.md"
        file.write_text("自己的版本")
        with self.assertRaisesRegex(pkg.Invalid,"本地"):
            self.act()
        self.assertEqual(file.read_text(),"自己的版本")
        self.assertEqual(self.act("status")["version"],"2.1.0")

    def test_rollback_on_bad_new_personal_entry(self):
        bad = fixture("2.2.0")
        bad["scripts/personal_library.py"]=b"raise RuntimeError('simulated')"
        self.download.return_value=index(bad,"2.2.0")
        with self.assertRaisesRegex(pkg.Invalid,"已自动恢复"):
            self.act()
        self.check_original()
        self.assertFalse((self.folder(self.root)/"pending.json").exists())

    def test_interrupted_write_recovered_without_network(self):
        with patch.object(app, "smoke", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.act()
        self.assertTrue((self.folder(self.root)/"pending.json").exists())
        with patch.dict(os.environ,FOLIOWEAVE_OFFLINE="1"):
            self.assertEqual(self.act()["status"],"recovered")
        self.latest.assert_called_once()
        self.check_original()

    def test_rollback_keeps_later_manual_edits(self):
        self.act()
        (self.root/"README.md").write_bytes(b"my edit")
        with self.assertRaisesRegex(pkg.Invalid,"本地改动"):
            self.act("rollback")
        self.assertEqual((self.root/"README.md").read_bytes(),b"my edit")
        self.assertEqual(self.act("status")["version"],"2.2.0")

    def test_managed_install_stays_in_origin(self):
        self.install(fixture("2.1.0","lwops"))
        meta = {"namespace":"global","version":"2.1.0","registry":pkg.HUB,"slug":pkg.NAME}
        self.install({".skillhub/metadata.json":json.dumps(meta).encode()})
        out=self.act()
        self.latest.assert_called_once_with("lwops")
        self.assertEqual(out["status"],"managed_update")
        self.assertIn("--check",out["preview"])
        self.download.assert_not_called()
        meta["registry"]="https://example.invalid"
        self.install({".skillhub/metadata.json":json.dumps(meta).encode()})
        with self.assertRaises(pkg.Invalid):
            self.act("check")
        self.latest.assert_called_once()

    def test_avoid_other_directories(self):
        self.assertEqual(app.run(self.home, "auto")["status"],"not_installed")
        (self.root/".git").mkdir()
        self.assertEqual(self.act()["status"],"not_installed")
        self.latest.assert_not_called()

    def test_router_stays_usable_when_update_component_is_missing(self):
        (self.root/"scripts/update_package.py").unlink()
        route = [sys.executable, "-B", str(self.root/"scripts/skill_routes.py")]
        reply = json.loads(subprocess.check_output(route + ["choose", "native", "--offline"]))
        self.assertEqual(reply["skill_update"]["status"], "review")
        self.assertTrue(reply["stages"])

    def test_router_checks_only_when_installed_and_used(self):
        route=[sys.executable,"-B",str(self.root/"scripts/skill_routes.py")]
        self.act("mode",mode="off")
        choose=["choose","native"]
        self.assertNotIn("skill_update",json.loads(subprocess.check_output(route+["list"])))
        self.assertNotIn("skill_update",json.loads(subprocess.check_output(route+choose+["--root",str(self.home)])))
        self.assertEqual(json.loads(subprocess.check_output(route+choose))["skill_update"]["status"],"off")
        self.assertEqual(json.loads(subprocess.check_output(route+choose+["--offline"]))["skill_update"]["status"],"offline")


if __name__=="__main__":
    unittest.main()
