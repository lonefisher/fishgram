#!/usr/bin/env python3
"""Publish one pinned test-identity package as a GitHub prerelease.

This is not the product-candidate publisher. It does not sign, does not
promote updater indexes, and does not accept a fishgram main candidate.
The only bytes it can publish are the reviewed tdesktop artifact described
by config/beta-test-package.json. publish_externally stays off unless the
protected release environment sets the approval marker.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import posixpath
import re
import subprocess
import tempfile
import zipfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from github_release_transport import PRODUCT_REPOSITORY, GitHubReleaseTransport, TransportError

PUBLISHER_ROOT = Path(__file__).resolve().parents[1]
PIN_RELATIVE = "config/beta-test-package.json"
BETA_TAG_RE = re.compile(r"v\d+\.\d+\.\d+-r\d+-beta")
OFFICIAL_ASSET_RE = re.compile(r"FishGram-\d+\.\d+\.\d+-r\d+-windows-x64\.zip")
IMMUTABLE_TAGS = frozenset({
    "v7.3.3-r11-beta",
    "v7.3.5-r12-beta",
    "v7.4.2-r13-beta",
    "v7.4.7-r12-beta",
})
REDIRECT_HOST_SUFFIXES = (".blob.core.windows.net",)
REDIRECT_HOSTS = frozenset({
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
})
LOCK = {
    "displayedVersion": "7.4.7-r14",
    "version": "7.4.7-r14-beta",
    "tag": "v7.4.7-r14-beta",
    "asset": "FishGram-7.4.7-r14-beta-windows-x64.zip",
    "sourceRepository": "lonefisher/tdesktop",
    "sourceCommit": "b44ac9326084f51d6812efe58cb9cf8328be1933",
    "headBranch": "beta/rtx-integration-r14",
    "pullRequest": 41,
    "workflow": ".github/workflows/fishgram-checks.yml",
    "event": "pull_request",
    "runId": 51781421388,
    "artifactName": "fishgram-windows-test",
    "artifactId": 17856823093,
    "artifactSize": 394830942,
    "artifactSha256": "f5f108e450ea714b711e755ec06906b0cf4ebaae3e63f221d55c774b8e83f49d",
    "wheelVersion": "0.2.0.0",
    "wheelSha256": "5aaf6a42bc6b6dbbf52fcb714194c994a6893cbbf7ada38bc2165a1f83e4a6fc",
    "nvngxVersion": "310.8.0.0",
    "nvngxSha256": "e16bcf15e16e13f527491cdf7845b2fe6521a738d8f7c9c721866a8496e1fc8e",
    "dlls": {
        "vfx/NVVideoEffects.dll": "c6b042fc57bdb6bea88c9c52cb951582377d3f1643acf52a52d197195a1ea8f4",
        "vfx/NVCVImage.dll": "689a64586c804468127647b7ed24acc36a9a9780502ffe95ad11aa4fe3286a39",
        "vfx/nvVFXVideoFrameGeneration.dll": "270cf4fff9329908f9770d306cb51b910ee04323af5520cd02a98a2e22aba795",
        "vfx/nvngxruntime.dll": "d2dbd1993000a2eed2c7ad8cd417ffc738ea180003daacf190e737121869d637",
        "vfx/cudart64_12.dll": "663b5fe65aa6c654b8b085a879f49deb19f2cb033b8f2ff8dffd06cdefe0d1db",
        "ngx/nvngx_dlssnr.dll": "e16bcf15e16e13f527491cdf7845b2fe6521a738d8f7c9c721866a8496e1fc8e",
    },
}
LAUNCHER = (
    '@echo off\r\nsetlocal\r\n'
    'if not exist "%~dp0FishGramData\\" mkdir "%~dp0FishGramData"\r\n'
    'start "" "%~dp0Telegram.exe" -workdir "%~dp0FishGramData"\r\n\r\n'
)
RELEASE_BODY = """FishGram 7.4.7-r14 Beta Test

本版调整 RTX HDR 呈现和设备探测，分离窗口显示比例和 VSR 放大尺寸，修复跳转与片尾重播崩溃，并调整补帧配对、调度及多项增强同时开启时的帧同步。

这是测试身份预发布，不是产品候选。Telegram.exe 没有 Windows Authenticode。
ngx\\nvngx_dlssnr.dll 必须是状态 Valid、主题为 NVIDIA 的签名，否则本入口不创建 Release。
GitHub 上标为 pre-release，不会成为 Latest。正式 fishgram 包和正式非预发布 Release 不由本入口改动。
历史预发布和附件保持不变。

程序包字节就是 tdesktop Actions run 51781421388 的 artifact fishgram-windows-test
（提交 b44ac9326084f51d6812efe58cb9cf8328be1933，PR #41）。
SHA-256 必须是 f5f108e450ea714b711e755ec06906b0cf4ebaae3e63f221d55c774b8e83f49d，大小 394830942。不一致则没有发布。

便携用法：解压到新的可写目录，运行 Start-FishGram.cmd。账号和设置在旁边的 FishGramData。
不要使用 %APPDATA%\\FishGram，不要把 Telegram.exe 拷进已安装的 fishgram 目录，也不要覆盖那份 FishGramData。

Scoop 清单是单独的 fishgram-beta，安装目录和持久化数据都与 fishgram 分开：
scoop install lonefisher/fishgram-beta
scoop update fishgram-beta
Scoop 版沿用原有 FishGramBetaData。更新前请退出 FishGram Beta。

NVIDIA 运行库在 vfx\\ 和 ngx\\，许可在 vfx\\licenses\\，每个文件的哈希在 THIRD_PARTY_NVIDIA.txt。
这些 DLL 不在 git 中。RTX 实机画质还没有验证。
对应源码是上面的公开提交；本预发布不附带产品候选那种 corresponding-source.zip。
"""


class Reject(ValueError):
    """Safe-to-display refusal. Do not attach tokens or redirect URLs."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def load_pin(root: Path) -> dict:
    path = Path(root) / PIN_RELATIVE
    if path.is_symlink() or not path.is_file():
        raise Reject("Pinned beta package file is missing.")
    pin = json.loads(path.read_text(encoding="utf-8"))
    assert_lock(pin)
    return pin


def assert_lock(pin: dict) -> None:
    """The committed pin and the publisher constants must name the same package."""
    if not isinstance(pin, dict) or pin.get("schema") != 1 or pin.get("kind") != "fishgram-beta-test-package":
        raise Reject("Beta pin schema is not the test-package pin.")
    if pin.get("identity") != "test" or pin.get("productCandidate") is not False or pin.get("signed") is not False:
        raise Reject("Beta pin must stay a test identity and must not claim to be a signed product candidate.")
    if pin.get("prerelease") is not True or pin.get("makeLatest") is not False:
        raise Reject("Beta pin must be a prerelease and must not become Latest.")
    displayed = pin.get("displayedVersion")
    shown = re.fullmatch(r"(\d+\.\d+\.\d+)-r(\d+)", displayed or "")
    tagged = re.fullmatch(r"v(\d+\.\d+\.\d+)-r(\d+)-beta", pin.get("tag") or "")
    if not shown or not tagged or tagged.groups() != shown.groups():
        raise Reject("Beta tag must use the version displayed by Telegram.exe, not a newer revision.")
    if pin.get("version") != displayed + "-beta":
        raise Reject("Beta version must be the displayed version plus -beta.")
    for key, expected in LOCK.items():
        if key == "dlls":
            continue
        if pin.get(key) != expected and pin.get("nvidia", {}).get(key) != expected:
            raise Reject("Beta pin does not match the reviewed package lock: " + key)
    tag = pin.get("tag")
    if tag in IMMUTABLE_TAGS or not BETA_TAG_RE.fullmatch(tag or ""):
        raise Reject("Beta tag must be a new vX.Y.Z-rN-beta tag and cannot reuse an existing release tag.")
    asset = pin.get("asset")
    if not isinstance(asset, str) or asset != "FishGram-" + pin["version"] + "-windows-x64.zip":
        raise Reject("Beta asset name must contain the -beta version.")
    if OFFICIAL_ASSET_RE.fullmatch(asset):
        raise Reject("Beta asset name collides with the official non-beta package name.")
    if tag != "v" + pin["version"]:
        raise Reject("Beta tag and version disagree.")
    files = pin.get("files")
    if not isinstance(files, list) or not files:
        raise Reject("Beta pin is missing its file manifest.")
    seen = set()
    dlls = {}
    for entry in files:
        if not isinstance(entry, dict):
            raise Reject("Beta file manifest entry is malformed.")
        name = entry.get("path")
        if name in seen or not _safe_zip_name(name):
            raise Reject("Beta file manifest has a duplicate or unsafe path.")
        seen.add(name)
        if type(entry.get("size")) is not int or entry["size"] < 0:
            raise Reject("Beta file manifest size is malformed.")
        sha = entry.get("sha256")
        if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise Reject("Beta file manifest hash is malformed.")
        if entry.get("role") == "nvidia-dll":
            dlls[name] = sha
            if name.startswith("vfx/") and entry.get("packageVersion") != LOCK["wheelVersion"]:
                raise Reject("VFX runtime package version is not the pinned nvidia-vfx wheel.")
            if name == "ngx/nvngx_dlssnr.dll" and entry.get("fileVersion") != LOCK["nvngxVersion"]:
                raise Reject("nvngx_dlssnr.dll file version is not 310.8.0.0.")
    if dlls != LOCK["dlls"]:
        raise Reject("The six NVIDIA DLL hashes do not match the reviewed lock.")
    nvidia = pin.get("nvidia")
    if (not isinstance(nvidia, dict) or nvidia.get("wheelVersion") != LOCK["wheelVersion"]
            or nvidia.get("wheelSha256") != LOCK["wheelSha256"]
            or nvidia.get("nvngxSha256") != LOCK["nvngxSha256"]
            or nvidia.get("nvngxVersion") != LOCK["nvngxVersion"]):
        raise Reject("NVIDIA wheel or nvngx lock does not match.")
    required_roles = {"program", "launcher", "portable-marker", "nvidia-notice", "readme"}
    roles = {entry.get("role") for entry in files}
    if not required_roles <= roles or not any(entry.get("role") == "nvidia-license" for entry in files):
        raise Reject("Beta package manifest is missing the launcher, portable marker, notice, or license.")


def _safe_zip_name(name) -> bool:
    if not isinstance(name, str) or not name or name.endswith("/") or "\\" in name or ":" in name:
        return False
    pure = posixpath.normpath(name)
    if pure != name or pure.startswith("/") or pure.startswith("../") or pure == ".." or "/../" in "/" + name:
        return False
    return all(part not in {"", ".", ".."} for part in name.split("/"))


def verify_zip(data: bytes, pin: dict) -> dict[str, bytes]:
    """Return file bytes after the archive hash, allowlist, and launcher checks."""
    if len(data) != pin["artifactSize"] or digest(data) != pin["artifactSha256"]:
        raise Reject("Artifact bytes do not match the pinned size and SHA-256. Not publishing.")
    expected = {entry["path"]: entry for entry in pin["files"]}
    found = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        files = [info for info in infos if not info.is_dir()]
        names = [info.filename for info in files]
        if len(names) != len(set(names)) or set(names) != set(expected):
            raise Reject("Beta archive layout does not match the pinned file list.")
        for info in infos:
            mode = (info.external_attr >> 16) & 0o170000
            if info.flag_bits & 1 or mode not in (0, 0o100000, 0o040000) or not _safe_zip_name(info.filename.rstrip("/")):
                raise Reject("Beta archive entry is encrypted, linked, or not a normal path.")
            if info.is_dir():
                continue
            payload = archive.read(info)
            entry = expected[info.filename]
            if len(payload) != entry["size"] or digest(payload) != entry["sha256"]:
                raise Reject("Pinned file hash mismatch: " + info.filename)
            found[info.filename] = payload
    launcher = found["Start-FishGram.cmd"]
    if launcher != LAUNCHER.encode("ascii") or b"APPDATA" in launcher or b"-workdir" not in launcher:
        raise Reject("Start-FishGram.cmd is not the portable FishGramData launcher.")
    marker = found["FishGramData/PORTABLE.txt"]
    if b"Portable data" not in marker or b"APPDATA" not in marker or b"tdata" in marker.lower():
        raise Reject("FishGramData/PORTABLE.txt is not the portable marker.")
    if any(name.lower() == "updater.exe" or "tdata" in name.lower().split("/") for name in found):
        raise Reject("Beta archive contains updater or account data.")
    notice = found["THIRD_PARTY_NVIDIA.txt"].decode("utf-8")
    for path, sha in LOCK["dlls"].items():
        if sha not in notice or path.replace("/", "\\") not in notice:
            raise Reject("THIRD_PARTY_NVIDIA.txt does not list a pinned DLL hash.")
    assert_displayed_version(found["Telegram.exe"], pin.get("displayedVersion"))
    return found


def _version_resource_value(blob: bytes, key: str) -> str | None:
    """Read a VERSIONINFO value. Ignore the same word when it appears in log text."""
    needle = key.encode("utf-16le") + b"\x00\x00"
    found = []
    start = 0
    while True:
        index = blob.find(needle, start)
        if index < 0:
            break
        cursor = index + len(needle)
        limit = min(len(blob), cursor + 32)
        while cursor + 1 < limit and not (32 <= blob[cursor] < 127 and blob[cursor + 1] == 0):
            cursor += 1
        chars = []
        while cursor + 1 < len(blob) and blob[cursor + 1] == 0 and 32 <= blob[cursor] < 127:
            chars.append(chr(blob[cursor]))
            cursor += 2
            if len(chars) > 64:
                break
        text = "".join(chars).strip()
        if re.fullmatch(r"\d+\.\d+\.\d+-r\d+", text):
            found.append(text)
        start = index + 2
    if len(set(found)) != 1:
        return None
    return found[0]


def assert_displayed_version(exe: bytes, displayed: str) -> None:
    """Refuse a tag newer than the FileVersion and ProductVersion stored in the exe."""
    if not exe.startswith(b"MZ"):
        return
    file_version = _version_resource_value(exe, "FileVersion")
    product_version = _version_resource_value(exe, "ProductVersion")
    if file_version != displayed or product_version != displayed:
        raise Reject("Telegram.exe FileVersion/ProductVersion is not the pinned displayed version. Not publishing.")


def _stderr_snippet(payload: bytes, *, lines: int = 5, limit: int = 500) -> str:
    """Keep a short probe failure in the refusal. Stderr here has no tokens or URLs."""
    text = (payload or b"").decode("utf-8", errors="replace")
    snippet = "\n".join(text.splitlines()[:lines]).strip()
    if len(snippet) > limit:
        snippet = snippet[:limit].rstrip()
    return snippet


def windows_authenticode(path: Path) -> dict:
    """Read Get-AuthenticodeSignature. This is the publish gate and only runs on Windows."""
    if os.name != "nt":
        raise Reject("nvngx Authenticode verification requires the Windows publish runner.")
    # powershell.exe is Windows PowerShell 5.1. The publish step's shell is pwsh 7, and a
    # child 5.1 process that inherits PSModulePath cannot load Microsoft.PowerShell.Security,
    # so Get-AuthenticodeSignature produces no object and an empty status. Drop the variable
    # before the process starts and let 5.1 build its own default module path.
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        "try {\n"
        "  $sig = Get-AuthenticodeSignature -LiteralPath $env:FISHGRAM_SIGN_PATH\n"
        "} catch {\n"
        "  [Console]::Error.WriteLine($_.ToString())\n"
        "  exit 1\n"
        "}\n"
        "if ($null -eq $sig) {\n"
        "  [Console]::Error.WriteLine('Get-AuthenticodeSignature returned no signature object.')\n"
        "  exit 1\n"
        "}\n"
        "$subject = ''; $issuer = ''\n"
        "if ($sig.SignerCertificate) {\n"
        "  $subject = [string]$sig.SignerCertificate.Subject\n"
        "  $issuer = [string]$sig.SignerCertificate.Issuer\n"
        "}\n"
        "@{status=[string]$sig.Status; subject=$subject; issuer=$issuer} | ConvertTo-Json -Compress\n"
    )
    env = {key: value for key, value in os.environ.copy().items() if key.lower() != "psmodulepath"}
    env["FISHGRAM_SIGN_PATH"] = str(path)
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, env=env)
    if result.returncode or not (result.stdout or b"").strip():
        snippet = _stderr_snippet(result.stderr)
        detail = f" {snippet}" if snippet else ""
        raise Reject(f"Get-AuthenticodeSignature failed.{detail} Not publishing.")
    try:
        value = json.loads(result.stdout.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise Reject("Authenticode result was not JSON. Not publishing.") from error
    if not isinstance(value, dict):
        raise Reject("Authenticode result was malformed. Not publishing.")
    return {"status": value.get("status") or "", "subject": value.get("subject") or "",
            "issuer": value.get("issuer") or ""}


def assert_nvngx_signature(report: dict) -> None:
    subject = report.get("subject") or ""
    if report.get("status") != "Valid" or "NVIDIA" not in subject.upper():
        raise Reject("nvngx_dlssnr.dll signature is not Valid or its subject is not NVIDIA. Not publishing.")


def collect_signatures(files: dict, probe) -> list:
    """Gate nvngx. Report the other NVIDIA DLLs without failing on an unsigned original."""
    names = ["ngx/nvngx_dlssnr.dll"] + [name for name in LOCK["dlls"] if name.startswith("vfx/")]
    reports = []
    with tempfile.TemporaryDirectory(prefix="fishgram-authenticode-") as tmp:
        root = Path(tmp)
        for name in names:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(files[name])
            report = probe(path)
            if not isinstance(report, dict):
                raise Reject("Authenticode probe returned no report.")
            entry = {"path": name, "status": report.get("status") or "",
                     "subject": report.get("subject") or "", "issuer": report.get("issuer") or "",
                     "blocksRelease": name == "ngx/nvngx_dlssnr.dll"}
            print(f"Authenticode {name}: status={entry['status']} subject={entry['subject']} issuer={entry['issuer']}",
                  flush=True)
            if entry["blocksRelease"]:
                assert_nvngx_signature(entry)
            reports.append(entry)
    return reports


def _redirect(request, fp, code, msg, headers, new_url):
    origin, target = urlsplit(request.full_url), urlsplit(new_url)
    host = target.hostname or ""
    allowed = (origin.scheme == "https" and origin.hostname == "api.github.com"
               and target.scheme == "https" and target.port in (None, 443)
               and not target.username and not target.password
               and (host in REDIRECT_HOSTS or host.endswith(REDIRECT_HOST_SUFFIXES)))
    if not allowed:
        raise Reject("Artifact redirect host was rejected.")
    redirected = HTTPRedirectHandler.redirect_request(
        HTTPRedirectHandler(), request, fp, code, msg, headers, new_url)
    if redirected is not None and redirected.has_header("Authorization"):
        redirected.remove_header("Authorization")
    return redirected


def _answered_host(*candidates: str) -> str:
    # Hostname only. A redirect URL's query can carry the signed blob token.
    for candidate in candidates:
        if not isinstance(candidate, str) or not candidate:
            continue
        host = urlsplit(candidate).hostname if "://" in candidate else candidate
        if host and re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host):
            return host
    return "unknown host"


def http_request(method: str, url: str, headers: dict, timeout: int = 120):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "api.github.com" or parsed.port not in (None, 443):
        raise Reject("Beta provenance URL is outside the GitHub API.")
    # build_opener() already installs HTTPRedirectHandler. add_handler() leaves
    # that default first when handler_order ties, so Guard never runs and
    # Authorization is copied onto the blob host. Passing Guard here replaces it.
    guard = type("Guard", (HTTPRedirectHandler,), {"redirect_request": staticmethod(_redirect)})()
    opener = build_opener(guard)
    try:
        with opener.open(Request(url, headers=headers, method=method), timeout=timeout) as response:
            final = response.geturl() if hasattr(response, "geturl") else getattr(response, "url", "")
            return response.status, response.read(), _answered_host(final, parsed.hostname or "")
    except HTTPError as error:
        return error.code, error.read(), _answered_host(getattr(error, "url", "") or "", parsed.hostname or "")
    except Reject:
        raise
    except (URLError, TimeoutError, OSError) as error:
        raise Reject("GitHub artifact request failed.") from error


def _token() -> str:
    token = os.environ.get("TDESKTOP_ACTIONS_TOKEN", "")
    product = os.environ.get("PRODUCT_GITHUB_APP_TOKEN", "")
    if not token or token == product:
        raise Reject("A distinct read-only tdesktop actions token is required.")
    return token


def fetch_json(url: str, request=http_request) -> dict:
    status, body, *_host = request("GET", url, {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + _token(),
        "User-Agent": "FishGram-beta-test-publisher",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    if status != 200:
        raise Reject("GitHub provenance request was refused.")
    try:
        value = json.loads(body)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise Reject("GitHub provenance response was not JSON.") from error
    if not isinstance(value, dict):
        raise Reject("GitHub provenance response was not an object.")
    return value


def verify_provenance(run: dict, jobs: dict, artifacts: dict, pin: dict) -> None:
    repo = run.get("repository") if isinstance(run, dict) else None
    if (not isinstance(repo, dict) or repo.get("full_name") != pin["sourceRepository"]
            or run.get("id") != pin["runId"] or run.get("path") != pin["workflow"]
            or run.get("event") != pin["event"] or run.get("conclusion") != "success"
            or run.get("head_branch") != pin["headBranch"] or run.get("head_sha") != pin["sourceCommit"]):
        raise Reject("Test-package workflow provenance does not match the pin.")
    job_list = jobs.get("jobs") if isinstance(jobs, dict) else None
    if jobs.get("total_count", 101) > 100 or not isinstance(job_list, list):
        raise Reject("Test-package job list is incomplete.")
    compiles = [job for job in job_list if isinstance(job, dict) and job.get("name") == "Source test identity compile"]
    if len(compiles) != 1 or compiles[0].get("conclusion") != "success":
        raise Reject("Source test identity compile job did not succeed.")
    artifact_list = artifacts.get("artifacts") if isinstance(artifacts, dict) else None
    if artifacts.get("total_count", 101) > 100 or not isinstance(artifact_list, list):
        raise Reject("Artifact list is incomplete.")
    matches = [item for item in artifact_list if isinstance(item, dict) and item.get("name") == pin["artifactName"]]
    if len(matches) != 1:
        raise Reject("Expected exactly one fishgram-windows-test artifact.")
    item = matches[0]
    if (item.get("id") != pin["artifactId"] or item.get("expired") is not False
            or item.get("size_in_bytes") != pin["artifactSize"]
            or item.get("digest") != "sha256:" + pin["artifactSha256"]):
        raise Reject("Artifact id, expiry, size, or digest does not match the pin.")


def provenance_urls(pin: dict) -> tuple[str, str, str]:
    run = pin["runId"]
    base = f"https://api.github.com/repos/{pin['sourceRepository']}/actions/runs/{run}"
    return base, base + "/jobs?per_page=100", base + "/artifacts?per_page=100"


def download_artifact(pin: dict, request=http_request) -> bytes:
    url = (f"https://api.github.com/repos/{pin['sourceRepository']}/actions/artifacts/"
           f"{pin['artifactId']}/zip")
    result = request("GET", url, {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + _token(),
        "User-Agent": "FishGram-beta-test-publisher",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    status, body = result[0], result[1]
    host = _answered_host(result[2] if len(result) > 2 else "")
    if status != 200 or not isinstance(body, bytes):
        code = status if type(status) is int else "unknown"
        raise Reject(f"Pinned artifact download failed (HTTP {code} from {host}).")
    return body


def assert_checkout(root: Path, reviewed: str) -> None:
    root = Path(root).resolve()
    if root != PUBLISHER_ROOT:
        raise Reject("Beta publisher root must be the executing checkout.")
    if not re.fullmatch(r"[0-9a-f]{40}", reviewed or ""):
        raise Reject("Reviewed commit must be a full SHA.")
    def git(*args):
        result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        if result.returncode:
            raise Reject("Reviewed checkout check failed.")
        return result.stdout.strip()
    if git("rev-parse", "HEAD") != reviewed or git("status", "--porcelain"):
        raise Reject("Checkout is not a clean reviewed commit.")
    git("ls-files", "--error-unmatch", "--", PIN_RELATIVE)


def release_record(pin: dict, reviewed: str, signatures: list | None = None) -> dict:
    return {
        "schema": 1,
        "kind": "fishgram-beta-test-distribution",
        "identity": "test",
        "productCandidate": False,
        "signed": False,
        "prerelease": True,
        "makeLatest": False,
        "version": pin["version"],
        "tag": pin["tag"],
        "asset": {"name": pin["asset"], "size": pin["artifactSize"], "sha256": pin["artifactSha256"]},
        "sourceRepository": pin["sourceRepository"],
        "sourceCommit": pin["sourceCommit"],
        "pullRequest": pin["pullRequest"],
        "workflow": pin["workflow"],
        "runId": pin["runId"],
        "artifactId": pin["artifactId"],
        "artifactDigest": "sha256:" + pin["artifactSha256"],
        "publicationCommit": reviewed,
        "publicationCommitBuildsBinary": False,
        "correspondingSourceZip": False,
        "correspondingSource": f"https://github.com/{pin['sourceRepository']}/commit/{pin['sourceCommit']}",
        "displayedVersion": pin["displayedVersion"],
        "nvidia": pin["nvidia"],
        "authenticode": signatures or [],
        "files": pin["files"],
        "limitations": [
            "test identity, public Telegram API id 611335, separate from an installed FishGram session",
            "Telegram.exe has no Authenticode signature; nvngx_dlssnr.dll is separately signature-gated",
            "RTX hardware picture quality is unverified",
            "Telegram LICENSE and LEGAL are in the source commit, not in this zip",
            "no corresponding-source.zip; the public source commit is the source pointer",
        ],
    }


def build_assets(archive: bytes, pin: dict, reviewed: str, signatures: list | None = None) -> list[tuple[str, bytes]]:
    record = json_bytes(release_record(pin, reviewed, signatures))
    assets = [(pin["asset"], archive), ("beta-test-record.json", record)]
    sums = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(assets)).encode("ascii")
    assets.append(("SHA256SUMS", sums))
    return assets


def _plan(pin: dict, reviewed: str, assets: list[tuple[str, bytes]], provenance: dict) -> dict:
    return {
        "schema": 1,
        "kind": "fishgram-beta-test-plan",
        "published": False,
        "reviewedCommit": reviewed,
        "tag": pin["tag"],
        "version": pin["version"],
        "prerelease": True,
        "makeLatest": False,
        "sourceCommit": pin["sourceCommit"],
        "provenance": provenance,
        "assets": [{"name": name, "size": len(data), "sha256": digest(data)} for name, data in assets],
    }


def prepare(root, reviewed: str, output, *, request=http_request, enforce_checkout=True,
            signature_probe=None) -> dict:
    root, output = Path(root), Path(output)
    if enforce_checkout:
        assert_checkout(root, reviewed)
    if output.exists() or output.is_symlink():
        raise Reject("Preparation output must not already exist.")
    pin = load_pin(root)
    run_url, jobs_url, artifacts_url = provenance_urls(pin)
    run = fetch_json(run_url, request)
    jobs = fetch_json(jobs_url, request)
    artifacts = fetch_json(artifacts_url, request)
    verify_provenance(run, jobs, artifacts, pin)
    archive = download_artifact(pin, request)
    files = verify_zip(archive, pin)
    signatures = collect_signatures(files, signature_probe or windows_authenticode)
    assets = build_assets(archive, pin, reviewed, signatures)
    plan = _plan(pin, reviewed, assets, {
        "runId": pin["runId"], "artifactId": pin["artifactId"],
        "artifactDigest": "sha256:" + pin["artifactSha256"],
    })
    output.mkdir()
    for name, data in assets:
        target = output / name
        if target.exists():
            raise Reject("Preparation tried to overwrite an output file.")
        target.write_bytes(data)
    (output / "release-plan.json").write_bytes(json_bytes(plan))
    return plan


def _approved() -> None:
    expected = {
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_ENVIRONMENT": "release",
        "FISHGRAM_RELEASE_APPROVED": "1",
    }
    if any(os.environ.get(key) != value for key, value in expected.items()):
        raise Reject("Explicit protected main release approval is required.")


def _same_tree(prepared: Path, fresh: Path) -> None:
    left = {path.name: path for path in prepared.iterdir()}
    right = {path.name: path for path in fresh.iterdir()}
    if set(left) != set(right):
        raise Reject("Prepared beta publication changed before publish.")
    for name, path in left.items():
        other = right[name]
        if path.is_symlink() or other.is_symlink() or not path.is_file() or not other.is_file():
            raise Reject("Prepared beta output is not a regular file.")
        if digest(path.read_bytes()) != digest(other.read_bytes()):
            raise Reject("Prepared beta bytes changed before publish.")


def publish(root, prepared, *, enabled=False, api=None, request=http_request) -> dict:
    if not enabled:
        raise Reject("External publication is disabled.")
    _approved()
    prepared = Path(prepared)
    plan = json.loads((prepared / "release-plan.json").read_text(encoding="utf-8"))
    if plan.get("kind") != "fishgram-beta-test-plan" or plan.get("prerelease") is not True or plan.get("makeLatest") is not False:
        raise Reject("Prepared plan is not a beta prerelease plan.")
    if plan.get("tag") in IMMUTABLE_TAGS:
        raise Reject("Refusing to publish over an existing r11-r13 release.")
    with tempfile.TemporaryDirectory(prefix="fishgram-beta-recheck-") as tmp:
        fresh_dir = Path(tmp) / "prepared"
        verified = prepare(root, plan["reviewedCommit"], fresh_dir, request=request, enforce_checkout=True)
        if verified != plan:
            raise Reject("Recomputed beta plan does not match the reviewed handoff.")
        _same_tree(prepared, fresh_dir)
        api = api or GitHubReleaseTransport.from_environment(timeout=120)
        tag = plan["tag"]
        if api.any_release_exists(tag) or api.tag_exists(PRODUCT_REPOSITORY, tag):
            raise Reject("Existing releases and tags, including drafts, cannot be reused or replaced.")
        objects = []
        try:
            objects.append(f"https://github.com/{PRODUCT_REPOSITORY}/releases/tag/{tag}")
            api.create_release(tag, plan["reviewedCommit"], f"FishGram {plan['version']} Beta Test",
                               RELEASE_BODY, prerelease=True, make_latest=False)
            for asset in plan["assets"]:
                api.upload_asset(tag, asset["name"], (fresh_dir / asset["name"]).read_bytes())
            api.publish_release(tag)
            cache = getattr(api, "_release_by_tag", None)
            if isinstance(cache, dict):
                cache.pop(tag, None)
            if api.tag_commit(PRODUCT_REPOSITORY, tag) != plan["reviewedCommit"]:
                raise Reject("Published tag does not point at the reviewed publication commit.")
            if not api.release_exists(tag) or api.release_prerelease(tag) is not True:
                raise Reject("Published release was not read back as a prerelease.")
            if api.non_prerelease_latest_tag() == tag:
                raise Reject("Beta release became the Latest non-prerelease.")
            for asset in plan["assets"]:
                data = api.download_asset(tag, asset["name"])
                if len(data) != asset["size"] or digest(data) != asset["sha256"]:
                    raise Reject("Anonymous public attachment hash verification failed.")
            program = next(asset for asset in plan["assets"] if asset["name"] == LOCK["asset"])
            result = {
                "kind": "fishgram-beta-public-downloads-verified",
                "tag": tag,
                "prerelease": True,
                "makeLatest": False,
                "url": f"https://github.com/{PRODUCT_REPOSITORY}/releases/download/{tag}/{program['name']}",
                "sha256": program["sha256"],
                "size": program["size"],
                "assets": plan["assets"],
            }
            (prepared / "public-result.json").write_bytes(json_bytes(result))
            return result
        except Reject:
            raise
        except Exception as error:
            raise Reject("Beta publication stopped; objects may have been created (no repair attempted): "
                         + ", ".join(objects)) from error


def scoop_manifest(pin: dict | None = None) -> dict:
    pin = pin or load_pin(PUBLISHER_ROOT)
    version = pin["version"]
    exe = f"..\\{version}\\Telegram.exe"
    arguments = "-workdir \"$persist_dir\\FishGramBetaData\""
    return {
        "version": version,
        "description": "FishGram beta - unofficial Telegram Desktop client (Windows 11 x64 prerelease), installed separately from fishgram.",
        "homepage": "https://github.com/lonefisher/fishgram",
        "license": "GPL-3.0-only",
        "architecture": {
            "64bit": {
                "url": f"https://github.com/{PRODUCT_REPOSITORY}/releases/download/v{version}/{pin['asset']}",
                "hash": pin["artifactSha256"],
            }
        },
        "pre_install": [
            "$appRoot = Split-Path $dir",
            "$stableRoot = Join-Path (Split-Path $appRoot) 'fishgram'",
            "if (Test-Path -LiteralPath (Join-Path $stableRoot 'current')) { Write-Host 'fishgram is also installed. fishgram-beta keeps its data in FishGramBetaData, separate from fishgram FishGramData.' }",
            "$running = Get-Process -Name Telegram -ErrorAction SilentlyContinue | Where-Object { $_.Path -and (Split-Path (Split-Path $_.Path)) -eq $appRoot }",
            "if ($running) { throw 'Exit FishGram Beta before upgrading or reinstalling it.' }",
            "New-Item -ItemType Directory -Path (Join-Path $dir 'FishGramBetaData') -Force | Out-Null",
            "$launcher = '@echo off' + \"`r`n\" + 'start \"\" \"%~dp0..\\' + $version + '\\Telegram.exe\" -workdir \"%~dp0FishGramBetaData\" %*'",
            "Set-Content -LiteralPath (Join-Path $dir 'Start-FishGram.cmd') -Value $launcher -Encoding Ascii",
        ],
        "post_install": [
            "$program = (Join-Path $original_dir 'Telegram.exe').Replace('\\', '/')",
            "$markers = Join-Path $dir 'externalupdater.d'",
            "New-Item -ItemType Directory -Path $markers -Force | Out-Null",
            "[IO.File]::WriteAllText((Join-Path $markers 'scoop'), $program, [Text.UTF8Encoding]::new($false))",
        ],
        "bin": [[exe, "fishgram-beta", arguments]],
        "shortcuts": [[exe, "Fishgram Beta", arguments]],
        "persist": "FishGramBetaData",
        "checkver": {
            "url": f"https://api.github.com/repos/{PRODUCT_REPOSITORY}/releases",
            "regex": r"v([\d.]+-r\d+-beta)",
        },
        "autoupdate": {
            "bin": [["..\\$version\\Telegram.exe", "fishgram-beta", arguments]],
            "shortcuts": [["..\\$version\\Telegram.exe", "Fishgram Beta", arguments]],
            "architecture": {
                "64bit": {
                    "url": f"https://github.com/{PRODUCT_REPOSITORY}/releases/download/v$version/FishGram-$version-windows-x64.zip",
                    "hash": {
                        "url": f"https://github.com/{PRODUCT_REPOSITORY}/releases/download/v$version/SHA256SUMS",
                        "regex": r"$sha256\s+$basename",
                    },
                }
            },
        },
        "notes": [
            "Prerelease package, separate from fishgram. Run 'fishgram-beta' or use the Fishgram Beta shortcut.",
            "Accounts and settings persist in FishGramBetaData, not in fishgram's FishGramData.",
            "This package can be installed while Scoop's fishgram is already installed. It does not modify that installation, its shortcuts, shims, or FishGramData.",
            "Update with 'scoop update fishgram-beta'. The client's built-in updater is disabled for this installation.",
            "Launchers pass -workdir to the persisted FishGramBetaData directory. FishGramData shipped in the archive is not the persisted profile.",
        ],
    }


def validate_scoop_manifest(manifest: dict, pin: dict) -> None:
    version = pin["version"]
    url = f"https://github.com/{PRODUCT_REPOSITORY}/releases/download/v{version}/{pin['asset']}"
    arch = manifest.get("architecture", {}).get("64bit", {})
    if manifest.get("version") != version or arch.get("url") != url or arch.get("hash") != pin["artifactSha256"]:
        raise Reject("Scoop manifest URL, version, or hash does not match the pinned beta asset.")
    if manifest.get("persist") != "FishGramBetaData":
        raise Reject("Scoop beta manifest must persist only FishGramBetaData.")
    blob = json.dumps(manifest, ensure_ascii=False)
    for banned in ("Remove-Item", "rmdir", "Clear-Item", "del ", "Format-"):
        if banned in blob:
            raise Reject("Scoop beta manifest must not delete data.")
    if OFFICIAL_ASSET_RE.fullmatch(pin["asset"]) or "FishGram-7.4.7-r14-windows-x64.zip" in blob:
        raise Reject("Scoop beta manifest points at the official package name.")
    arguments = '-workdir "$persist_dir\\FishGramBetaData"'
    for section, target in ((manifest, version), (manifest.get("autoupdate", {}), "$version")):
        exe = f"..\\{target}\\Telegram.exe"
        if (section.get("bin") != [[exe, "fishgram-beta", arguments]]
                or section.get("shortcuts") != [[exe, "Fishgram Beta", arguments]]):
            raise Reject("Scoop beta launchers must use the versioned executable and FishGramBetaData.")
    if manifest.get("pre_install") != scoop_manifest(pin)["pre_install"]:
        raise Reject("Scoop beta must preserve the running-client guard and isolated launcher.")
    regex = manifest.get("checkver", {}).get("regex")
    if regex != r"v([\d.]+-r\d+-beta)":
        raise Reject("Scoop beta checkver must capture the -beta version so it does not use the official asset name.")
    auto_url = manifest["autoupdate"]["architecture"]["64bit"]["url"]
    if auto_url != f"https://github.com/{PRODUCT_REPOSITORY}/releases/download/v$version/FishGram-$version-windows-x64.zip":
        raise Reject("Scoop beta autoupdate URL does not keep the -beta asset name.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "publish", "scoop-manifest", "check-pin"))
    parser.add_argument("--root", type=Path, default=PUBLISHER_ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--reviewed-commit")
    parser.add_argument("--enable-publication", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "check-pin":
            pin = load_pin(args.root)
            validate_scoop_manifest(scoop_manifest(pin), pin)
            result = {"ok": True, "tag": pin["tag"], "sha256": pin["artifactSha256"]}
        elif args.command == "scoop-manifest":
            pin = load_pin(args.root)
            manifest = scoop_manifest(pin)
            validate_scoop_manifest(manifest, pin)
            print(json.dumps(manifest, ensure_ascii=False, indent=4))
            return 0
        elif args.command == "prepare":
            result = prepare(args.root, args.reviewed_commit, args.output)
        else:
            result = publish(args.root, args.output, enabled=args.enable_publication)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    except (Reject, TransportError, OSError, json.JSONDecodeError) as error:
        print("Beta test publication refused: " + str(error))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
