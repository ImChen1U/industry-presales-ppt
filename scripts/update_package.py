"""FolioWeave release identity, constrained ZIP reader and public, anonymous transports."""
import hashlib
import io
import json
import re
import stat
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import PurePosixPath

NAME = "industry-presales-ppt"
MANIFEST = "release-manifest.json"
GITHUB = "https://github.com/ImChen1U/" + NAME + "/releases"
HUB = "https://skills.lwops.cn"
RESOLVE = HUB + "/api/cli/v1/skills/global/" + NAME + "/resolve"
MAX_BYTES = 24 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
REQUIRED = {"SKILL.md", "README.md", "agents/openai.yaml",
            "scripts/skill_routes.py", "scripts/skill_update.py", "scripts/update_package.py",
            "scripts/personal_methods.py", "scripts/revision_learning.py", "scripts/personal_edition.py",
            "scripts/personal_library.py", "scripts/diagram_plan.py", "scripts/diagram_check.py",
            "scripts/inspect_pptx.py", "scripts/visual_review.py", "scripts/pptx_guard.py",
            "references/industry-design.md", "references/design.md", "references/delivery-review.md",
            "references/diagrams.md", "references/updates.md", "assets/architecture-examples.pptx"}
SEMVER = r"(?:0|[1-9]\d{0,6})(?:\.(?:0|[1-9]\d{0,6})){2}"


class Invalid(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def version(s):
    require(isinstance(s, str) and re.fullmatch(SEMVER, s, re.ASCII), "仅支持三段数字正式版本")
    return tuple(map(int, s.split(".")))


def skill_version(data):
    header = data.decode("utf-8-sig").replace("\r\n", "\n").split("\n---\n", 1)
    require(len(header) == 2 and header[0].startswith("---\n"), "缺少技能元数据")
    require(re.findall(r"^name:[ \t]*(\S+)[ \t]*$", header[0], re.M) == [NAME], "技能名不符")
    values = re.findall(r"""^  version:[ \t]*["']?([0-9.]+)["']?[ \t]*$""", header[0], re.M)
    require(len(values) == 1, "版本不唯一")
    version(values[0])
    return values[0]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def validate_name(name):
    require(isinstance(name, str) and 0 < len(name) <= 220, "文件名无效")
    pattern = r"[\w一-鿿.-]+"
    parts = name.split("/")
    for part in parts:
        require(re.fullmatch(pattern, part) and not part.startswith(".") and not part.endswith(".")
                and not re.fullmatch(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])", part.split(".")[0], re.I),
                "不安全的文件路径")
    allowed = {"agents": {".yaml"}, "evals": {".json", ".md", ".pptx"},
               "assets": {".pptx", ".jpg", ".png"}, "references": {".md", ".jpg", ".png"},
               "scripts": {".py"}}
    require(name in ("LICENSE", "LICENSE.txt", "README.md", "SKILL.md", "使用指南-发给AI.md", MANIFEST)
            or (len(parts) in (2, 3) and (len(parts) == 2 or parts[:2] == ["evals", "fixtures"])
                and PurePosixPath(name).suffix in allowed.get(parts[0], set())), "文件不属于技能公开目录")


def parse_manifest(data):
    require(len(data) < 256 * 1024, "清单过大")
    spec = json.loads(data)
    require(isinstance(spec, dict) and spec.get("format") == 1 and spec.get("name") == NAME,
            "发布清单不匹配")
    version(spec.get("version"))
    files = spec.get("files")
    require(isinstance(files, dict) and REQUIRED.issubset(files) and MANIFEST not in files
            and len(files) <= 300, "缺少关键组件或文件数过多")
    require(spec.get("channel") in ("github","lwops") and
            ("LICENSE.txt" if spec["channel"] == "lwops" else "LICENSE") in files, "未标明发布渠道或许可证")
    seen = set()
    for key, digest in files.items():
        validate_name(key)
        norm = unicodedata.normalize("NFC", key).casefold()
        require(norm not in seen and isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest),
                "清单存在重名或无效摘要")
        seen.add(norm)
    return spec


def read_package(blob, expected, *, flat=False):
    version(expected)
    require(len(blob) <= MAX_BYTES, "更新包过大")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        rows = archive.infolist()
        require(0 < len(rows) <= 330 and sum(r.file_size for r in rows) <= MAX_TOTAL, "解压大小超限")
        files = {}
        for item in rows:
            require(item.orig_filename == item.filename and not item.flag_bits & 1, "不支持加密或异常路径")
            name = item.filename
            if not flat:
                require(name.startswith(NAME + "/"), "压缩包根目录不匹配")
                name = name[len(NAME)+1:]
            if item.is_dir():
                require(name in ("", "scripts/", "evals/", "evals/fixtures/", "assets/", "agents/", "references/"),
                        "包含未识别目录")
                continue
            validate_name(name)
            require(stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                    and name not in files and item.file_size <= MAX_BYTES, "拒绝链接、重复或超限文件")
            files[name] = archive.read(item)
    spec = parse_manifest(files.get(MANIFEST, b"{}"))
    require(spec["channel"] == ("lwops" if flat else "github"), "包结构与发布渠道不一致")
    require(spec["version"] == expected and skill_version(files["SKILL.md"]) == expected,
            "发布版本、清单与入口版本不符")
    require({k: sha(v) for k, v in files.items() if k != MANIFEST} == spec["files"], "文件集或摘要不一致")
    for name, data in files.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
    return files


def hub_fingerprint(files):
    lines = "".join(k + ":" + sha(files[k]) + "\n" for k in sorted(files, key=lambda k: k.encode("utf-16-be")))
    return "sha256:" + sha(lines.encode())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get(url, *, head=False, limit=MAX_BYTES):
    """Never follow an arbitrary Location or pass local credentials to a release server."""
    client = urllib.request.build_opener(NoRedirect)
    start = time.monotonic()
    for hop in range(4):
        q = urllib.parse.urlsplit(url)
        allowed = ("release-assets.githubusercontent.com", "objects.githubusercontent.com")
        require(q.scheme == "https" and not q.fragment and
                ((hop == 0 and (url.startswith(GITHUB + "/") or url.startswith(HUB + "/api/")))
                 or (hop and q.netloc in allowed)), "下载地址不在可信范围")
        req = urllib.request.Request(url, method="HEAD" if head else "GET",
                                     headers={"User-Agent": "FolioWeave-release-check"})
        remaining = (6 if head or limit < MAX_BYTES else 22) - (time.monotonic()-start)
        require(remaining > 0, "检查更新超时")
        try:
            response = client.open(req, timeout=min(remaining, 5))
        except urllib.error.HTTPError as error:
            with error:
                if error.code not in (301, 302, 303, 307, 308):
                    raise
                target = urllib.parse.urljoin(url, error.headers.get("Location", ""))
                if head:
                    return target
                url = target
                continue
        with response:
            require(response.status == 200 and not head, "未取得正式发布版本")
            chunks = bytearray()
            while len(chunks) <= limit:
                require(time.monotonic()-start < (6 if limit < MAX_BYTES else 22), "下载超时")
                part = response.read1(min(65536, limit+1-len(chunks)))
                if not part:
                    break
                chunks.extend(part)
            require(len(chunks) <= limit, "下载超限")
            return bytes(chunks)
    raise Invalid("下载重定向过多")


def latest(source):
    if source == "github":
        location = get(GITHUB + "/latest", head=True)
        require(location.startswith(GITHUB + "/tag/v"), "无法确认正式发布来源")
        v = location[len(GITHUB + "/tag/v"):]
        version(v)
        return {"version": v}
    require(source == "lwops", "未知更新源")
    payload = json.loads(get(RESOLVE, limit=65536))
    require(payload.get("code") == 0, "注册中心查询失败")
    info = payload["data"]
    require(info["slug"] == NAME and info["namespace"] == "global", "返回了其他技能")
    version(info["version"])
    return info


def download(source, info):
    v = info["version"]
    version(v)
    if source == "github":
        url = GITHUB + "/download/v" + v + "/" + NAME + ".zip"
        note = get(url + ".sha256", limit=300).decode("ascii").strip().split()
        require(len(note) == 2 and note[1] == NAME + ".zip" and re.fullmatch("[a-f0-9]{64}", note[0]),
                "发布方未提供有效的 SHA-256 文件")
        blob = get(url)
        require(sha(blob) == note[0], "发布附件 SHA-256 不匹配")
        return read_package(blob, v)
    require(source == "lwops", "未知更新源")
    expected = HUB + "/api/v1/skills/global/" + NAME + "/versions/" + v + "/download"
    target = urllib.parse.urljoin(HUB, info["downloadUrl"])
    require(target == expected or re.fullmatch(re.escape(expected) + r"\?skillId=[0-9]+", target),
            "注册中心返回异常下载地址")
    files = read_package(get(target), v, flat=True)
    require(info["fingerprint"] == hub_fingerprint(files), "注册中心文件指纹不匹配")
    return files
