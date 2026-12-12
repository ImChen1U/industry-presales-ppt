"""Offline checks using synthetic releases and in-memory HTTP responses."""
from hashlib import sha256
from io import BytesIO
import json
import stat
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from zipfile import BadZipFile, ZipFile, ZipInfo

if __package__:
    from . import update_package as pkg
else:
    import update_package as pkg


VERSION = "2.10.0"
TAG = pkg.GITHUB + "/tag/v" + VERSION
ZIP_URL = pkg.GITHUB + "/download/v" + VERSION + "/" + pkg.NAME + ".zip"
HUB_PATH = "/api/v1/skills/global/" + pkg.NAME + "/versions/" + VERSION + "/download"
SKILL = f'---\nname: {pkg.NAME}\nmetadata:\n  version: "{VERSION}"\n---\n'.encode()


def release(channel="github", **changes):
    files = dict.fromkeys(pkg.REQUIRED, b"")
    files["LICENSE" if channel == "github" else "LICENSE.txt"] = b"test"
    files["SKILL.md"] = SKILL
    files.update(changes)
    spec = {"format": 1, "name": pkg.NAME, "version": VERSION, "channel": channel,
            "files": {k: sha256(v).hexdigest() for k, v in files.items() if v is not None}}
    files[pkg.MANIFEST] = json.dumps(spec).encode()
    return {k: v for k, v in files.items() if v is not None}


def archive(files, flat=False):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for name, content in files.items():
            z.writestr(name if flat else pkg.NAME + "/" + name, content)
    return data.getvalue()


def response(data):
    stream = BytesIO(data)
    stream.status = 200
    return stream


def redirect(url):
    return HTTPError("", 302, "Found", {"Location": url}, BytesIO())


class TransportTests(unittest.TestCase):
    def setUp(self):
        opener = patch.object(pkg.urllib.request, "build_opener")
        self.open = opener.start().return_value.open
        self.addCleanup(opener.stop)
        self.open.side_effect = AssertionError("unexpected request")

    def test_github_latest_and_verified_attachment(self):
        files = release()
        blob = archive(files)
        note = f"{sha256(blob).hexdigest()}  {pkg.NAME}.zip\n".encode()
        asset = "https://release-assets.githubusercontent.com/example"
        self.open.side_effect = [redirect(TAG), response(note), redirect(asset), response(blob)]
        info = pkg.latest("github")
        self.assertEqual(info, {"version": VERSION})
        self.assertEqual(pkg.download("github", info), files)
        requests = [call.args[0] for call in self.open.call_args_list]
        self.assertEqual([(r.get_method(), r.full_url) for r in requests], [
            ("HEAD", pkg.GITHUB + "/latest"), ("GET", ZIP_URL + ".sha256"),
            ("GET", ZIP_URL), ("GET", asset)])
        self.assertTrue(all(not r.has_header("Authorization") for r in requests))

    def test_latest_requires_official_stable_tag(self):
        for target in (TAG + "-rc.1", TAG + "?a", TAG.replace(VERSION, "02.1.0"),
                       TAG.replace("ImChen1U", "elsewhere")):
            with self.subTest(target=target), self.assertRaises(pkg.Invalid):
                self.open.side_effect = [redirect(target)]
                pkg.latest("github")

    def test_disallowed_origins_redirects_and_size(self):
        for url in ("http://skills.lwops.cn/api/test", "https://skills.lwops.cn.example/api/test",
                    "https://objects.githubusercontent.com/untrusted", ZIP_URL + "#fragment"):
            self.assertRaises(pkg.Invalid, pkg.get, url)
        self.open.assert_not_called()
        self.open.side_effect = [redirect("https://objects.githubusercontent.com.example/file")]
        self.assertRaises(pkg.Invalid, pkg.get, ZIP_URL)
        self.assertEqual(self.open.call_count, 1)
        self.open.side_effect = [response(b"abc"), response(b"abcd")]
        self.assertEqual(pkg.get(ZIP_URL, limit=3), b"abc")
        self.assertRaises(pkg.Invalid, pkg.get, ZIP_URL, limit=3)

    def test_sidecar_requires_digest_filename_and_matching_bytes(self):
        valid = f"{'0' * 64}  {pkg.NAME}.zip".encode()
        for note in (b"", valid[1:], valid + b".old", valid + b" extra"):
            self.open.side_effect = [response(note)]
            self.assertRaises(pkg.Invalid, pkg.download, "github", {"version": VERSION})
        self.open.side_effect = [response(valid), response(archive(release()))]
        self.assertRaises(pkg.Invalid, pkg.download, "github", {"version": VERSION})

    def test_hub_resolution_pinned_url_and_fingerprint(self):
        files = release("lwops")
        blob = archive(files, flat=True)
        info = {"namespace": "global", "slug": pkg.NAME, "version": VERSION,
                "downloadUrl": HUB_PATH + "?skillId=17", "fingerprint": pkg.hub_fingerprint(files)}
        self.open.side_effect = [response(json.dumps({"code": 0, "data": info}).encode()), response(blob)]
        self.assertEqual(pkg.download("lwops", pkg.latest("lwops")), files)
        self.assertEqual([call.args[0].full_url for call in self.open.call_args_list],
                         [pkg.RESOLVE, pkg.HUB + info["downloadUrl"]])
        for url in ("https://example.org" + HUB_PATH, HUB_PATH + "?other=1", HUB_PATH + "/extra"):
            self.assertRaises(pkg.Invalid, pkg.download, "lwops", dict(info, downloadUrl=url))
        self.open.side_effect = [response(blob)]
        self.assertRaises(pkg.Invalid, pkg.download, "lwops", dict(info, fingerprint="sha256:" + "0" * 64))
        for key in ("namespace", "slug"):
            payload = {"code": 0, "data": dict(info, **{key: "other"})}
            self.open.side_effect = [response(json.dumps(payload).encode())]
            self.assertRaises(pkg.Invalid, pkg.latest, "lwops")

    def test_hub_fingerprint_sorts_by_utf16_units(self):
        # U+20000 sorts before U+FF21 under the registry's UTF-16 ordering.
        lines = f"𠀀:{sha256(b'a').hexdigest()}\nＡ:{sha256(b'b').hexdigest()}\n"
        self.assertEqual(pkg.hub_fingerprint({"Ａ": b"b", "𠀀": b"a"}),
                         "sha256:" + sha256(lines.encode()).hexdigest())


class PackageTests(unittest.TestCase):
    def test_zip_paths_links_and_limits(self):
        for name in ("../README.md", "/README.md", "scripts/../x.py", "scripts\\x.py",
                     "scripts/NUL.py", ".env", "scripts/unknown.exe", "unknown/"):
            with self.subTest(path=name), self.assertRaises(pkg.Invalid):
                pkg.read_package(archive(release(**{name: b""})), VERSION)
        link = ZipInfo("scripts/link.py")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        files = release("lwops", **{link.filename: b"x"})
        files[link] = files.pop(link.filename)
        self.assertRaises(pkg.Invalid, pkg.read_package, archive(files, flat=True), VERSION, flat=True)
        self.assertRaises(BadZipFile, pkg.read_package, b"not a ZIP", VERSION)
        blob = archive(release())
        for limit in ("MAX_BYTES", "MAX_TOTAL"):
            with patch.object(pkg, limit, 1):
                self.assertRaises(pkg.Invalid, pkg.read_package, blob, VERSION)

    def test_channel_matches_both_archive_layout_and_manifest(self):
        for channel, flat in (("github", False), ("lwops", True)):
            files = release(channel)
            self.assertRaises(pkg.Invalid, pkg.read_package, archive(files, flat), VERSION, flat=not flat)
            self.assertRaises(pkg.Invalid, pkg.read_package, archive(files, not flat), VERSION, flat=not flat)

    def test_entry_and_manifest_identity_even_when_hashes_match(self):
        for entry in (SKILL.replace(pkg.NAME.encode(), b"other"), SKILL.replace(b"2.10.0", b"2.9.0"),
                      SKILL.replace(b"metadata:", b"metadata:\n  version: 2.10.0"), b"# no header"):
            self.assertRaises(pkg.Invalid, pkg.read_package, archive(release(**{"SKILL.md": entry})), VERSION)
        for changes in ({"scripts/diagram_plan.py": None}, {"LICENSE": None},
                        {"scripts/a.py": b"", "scripts/A.py": b""}):
            self.assertRaises(pkg.Invalid, pkg.read_package, archive(release(**changes)), VERSION)
        self.assertRaises(pkg.Invalid, pkg.read_package, archive(release()), "2.9.0")

    def test_manifest_covers_precise_files_and_scripts_compile_without_running(self):
        for name in ("README.md", "references/extra.md"):
            files = release()
            files[name] = b"changed"
            self.assertRaises(pkg.Invalid, pkg.read_package, archive(files), VERSION)
        broken = release(**{"scripts/check.py": b"if :"})
        self.assertRaises(SyntaxError, pkg.read_package, archive(broken), VERSION)
        inert = release(**{"scripts/check.py": b"raise AssertionError"})
        self.assertEqual(pkg.read_package(archive(inert), VERSION), inert)


if __name__ == "__main__":
    unittest.main()
