"""GitHub Releases updates. Startup checks require explicit opt-in."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile

from lord_of_trombone.core.cli import APP_NAME, APP_SLUG, APP_VERSION, write_json

MAX_BYTES = 160 * 1024 * 1024
EXE_NAME = APP_NAME + ".exe"
SETTINGS = "updates.json"
DEFAULT_REPO = "gareth-su/Lord-of-Trombone"
VERSION = r"(?:0|[1-9][0-9]{0,7})"
TAG = re.compile(rf"v?({VERSION}\.{VERSION}\.{VERSION})")
CDN = {"release-assets.githubusercontent.com", "objects.githubusercontent.com",
       "github-releases.githubusercontent.com"}


class UpdateError(Exception):
    pass


def repository(value: str) -> str:
    value = value.strip().rstrip("/").removesuffix(".git")
    match = re.fullmatch(
        r"(?:https://github\.com/)?([a-z0-9][a-z0-9-]{0,38})/([a-z0-9_.-]{1,100})(?:/releases(?:/latest)?)?",
        value, flags=re.IGNORECASE | re.ASCII,
    )
    if not match or match[2] in (".", "..") or match[1].endswith("-"):
        raise UpdateError("请填写 github.com 上的 HTTPS 仓库链接或「用户名/仓库名」。")
    return f"{match[1]}/{match[2]}"


def preferences(folder: Path) -> tuple[str, bool]:
    try:
        data = json.loads((folder / SETTINGS).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("repo"), str):
            return repository(data["repo"]), data.get("automatic") is True
    except FileNotFoundError:
        return DEFAULT_REPO, False
    except (UpdateError, OSError, ValueError, RecursionError):
        pass
    return "", False


def save_preferences(folder: Path, repo: str, automatic: bool):
    path = folder / SETTINGS
    # A cleared source must stay disabled on the next launch.
    name = repository(repo) if repo.strip() else ""
    folder.mkdir(parents=True, exist_ok=True)
    write_json(path, {"repo": name, "automatic": bool(name) and automatic})


def distribution() -> str:
    if not getattr(sys, "frozen", False):
        return "source"
    return "zip" if Path(sys._MEIPASS) == Path(sys.executable).parent / "_internal" else "exe"


@dataclass(frozen=True)
class Release:
    repo: str
    tag: str
    version: str
    notes: str
    filename: str
    size: int = 0
    digest: str = ""
    sidecar: bool = False

    @property
    def url(self):
        return f"https://github.com/{self.repo}/releases/download/{self.tag}/{self.filename}"

    @property
    def newer(self):
        def parts(number):
            return tuple(map(int, number.split(".")))
        return parts(self.version) > parts(APP_VERSION)

    @property
    def available(self):
        return self.newer and self.size > 0 and bool(self.digest or self.sidecar)


def parse_release(repo: str, data: dict, kind: str) -> Release:
    repo = repository(repo)
    if not isinstance(data, dict) or data.get("draft") is not False or data.get("prerelease") is not False:
        raise UpdateError("没有找到正式发布的版本。")
    tag = data.get("tag_name")
    match = TAG.fullmatch(tag) if isinstance(tag, str) else None
    if not match:
        raise UpdateError("版本标签无法识别，请使用 v1.2.3 或 1.2.3 格式。")
    version = match[1]
    filename = f"{APP_SLUG}-{version}-windows-x64.{kind}"
    notes = data.get("body")
    info = Release(repo, tag, version, notes[:6000].strip() if isinstance(notes, str) else "", filename)
    if not info.newer or kind == "source":
        return info
    assets = data.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("GitHub 返回的发布信息不完整。")
    matches = {a.get("name"): a for a in assets if isinstance(a, dict) and a.get("state") == "uploaded"
               and a.get("name") in (filename, filename + ".sha256")}
    asset = matches.get(filename)
    if not asset:
        return info
    size = asset.get("size")
    if type(size) is not int or not 0 < size <= MAX_BYTES:
        raise UpdateError("更新包大小异常，请查看 GitHub 发布页。")
    digest = asset.get("digest")
    if digest is not None and not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", str(digest)):
        raise UpdateError("GitHub 返回的校验信息无效。")
    return Release(repo, tag, version, info.notes, filename, size,
                   digest[7:].lower() if digest else "", filename + ".sha256" in matches)


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if (urlsplit(req.full_url).hostname == "api.github.com" or target.scheme != "https"
                or target.netloc not in CDN or "\\" in newurl):
            raise UpdateError("更新地址发生变化，请核对仓库链接。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, limit: int, cancelled, progress=None) -> bytes:
    if cancelled.is_set():
        raise UpdateError("已取消。")
    try:
        import truststore
    except ImportError as exc:
        raise UpdateError("缺少系统证书组件。源码版请重新运行 scripts/setup_app.bat。") from exc

    request = Request(url, headers={"User-Agent": f"{APP_SLUG}/{APP_VERSION}",
                                    "Accept": "application/vnd.github+json" if url.startswith(
                                        "https://api.github.com/") else "application/octet-stream"})
    result = bytearray()
    deadline = time.monotonic() + (180 if progress else 25)
    try:
        https = HTTPSHandler(context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
        with build_opener(https, GitHubRedirect()).open(request, timeout=12) as response:
            if response.status != 200:
                raise UpdateError("GitHub 响应异常，请稍后重试。")
            while not cancelled.is_set():
                if time.monotonic() > deadline:
                    raise UpdateError("请求超时，请稍后重试。")
                chunk = response.read(min(128 * 1024, limit + 1 - len(result)))
                if not chunk:
                    return bytes(result)
                result.extend(chunk)
                if len(result) > limit:
                    raise UpdateError("收到的数据超过预期大小，已停止。")
                if progress:
                    progress(len(result) * 100 // limit)
    except HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("找不到仓库或正式版本，请检查公开仓库链接和 Releases。") from exc
        if exc.code in (403, 429):
            raise UpdateError("GitHub 暂时限制访问，请稍后重试。") from exc
        raise UpdateError(f"GitHub 请求失败（HTTP {exc.code}）。") from exc
    raise UpdateError("已取消。")


def latest(repo: str, kind: str, cancelled) -> Release:
    repo = repository(repo)
    raw = fetch(f"https://api.github.com/repos/{repo}/releases/latest", 2 * 1024 * 1024, cancelled)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise UpdateError("无法读取 GitHub 返回的版本信息。") from exc
    return parse_release(repo, data, kind)


def download(info: Release, cancelled, progress) -> bytes:
    if not info.available:
        raise UpdateError("没有可校验的更新包。")
    expected = info.digest
    if info.sidecar:
        line = fetch(info.url + ".sha256", 1024, cancelled).decode("ascii", "replace").strip()
        match = re.fullmatch(r"([a-fA-F0-9]{64})[ \t]+\*?" + re.escape(info.filename), line)
        if not match or (expected and match[1].lower() != expected):
            raise UpdateError("发布页与校验文件不一致，已取消下载。")
        expected = match[1].lower()
    data = fetch(info.url, info.size, cancelled, progress)
    if len(data) != info.size or hashlib.sha256(data).hexdigest() != expected:
        raise UpdateError("更新包的大小或 SHA-256 校验失败，当前版本未改动。")
    return data


def unpack(data: bytes, folder: Path):
    """Only extract our portable layout to a fresh staging directory."""
    try:
        with ZipFile(io.BytesIO(data)) as package:
            files = package.infolist()
            if len(files) > 4000 or sum(f.file_size for f in files) > MAX_BYTES * 4:
                raise UpdateError("便携包超过解压限制。")
            for item in files:
                parts = item.filename.split("/")
                if (len(parts) < 2 or parts[0] != APP_NAME
                        or (parts[1:] != [EXE_NAME] and parts[1] != "_internal")
                        or any(not p or p.endswith((".", " ")) or re.search(r'[\\:*?"<>|\x00-\x1f]', p)
                               or re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", p) for p in parts)):
                    raise UpdateError("便携包中有异常路径。")
                target = folder.joinpath(*parts[1:])
                target.parent.mkdir(exist_ok=True, parents=True)
                with package.open(item) as src, target.open("xb") as dest:
                    shutil.copyfileobj(src, dest)
            if not (folder / EXE_NAME).is_file() or not (folder / "_internal" / "LICENSE").is_file():
                raise UpdateError("便携包内容不完整。")
    except (BadZipFile, RuntimeError, ValueError) as exc:
        raise UpdateError("无法解压更新包。") from exc


def restart(exe: Path):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    for key in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH"):
        env.pop(key, None)
    bundle = Path(getattr(sys, "_MEIPASS", exe.parent))
    env["PATH"] = os.pathsep.join(part for part in os.get_exec_path() if not Path(part).is_relative_to(bundle))
    proc = subprocess.Popen([str(exe)], cwd=exe.parent, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        return
    raise UpdateError("新版提前退出，请检查发布包。")


def install(info: Release, data: bytes, exe: Path):
    """Called only on explicit confirmation with the checked, in-memory artifact."""
    if not info.available or not data or exe.is_symlink() or len(data) != info.size:
        raise UpdateError("更新条件已变化，请重新检查。")
    if info.digest and hashlib.sha256(data).hexdigest() != info.digest:
        raise UpdateError("更新条件已变化，请重新检查。")
    portable = info.filename.endswith(".zip")
    parent = exe.parent.parent if portable else exe.parent
    with tempfile.TemporaryDirectory(dir=parent, prefix=f".{APP_SLUG}-") as tmp:
        stage = Path(tmp)
        new = stage / EXE_NAME
        if portable:
            unpack(data, stage)
        else:
            new.write_bytes(data)
        with new.open("rb") as handle:
            if handle.read(2) != b"MZ":
                raise UpdateError("安装包中没有可用的 Windows 程序。")
        if portable:
            dest = parent / f"{APP_SLUG}-{info.version}"
            if dest.exists():
                raise UpdateError("新版目录已存在，请检查同名文件夹。")
            stage.rename(dest)
            try:
                restart(dest / new.name)
            except Exception:
                # Move only the directory we just created back to staging.
                # Leave pre-existing versions and the running app untouched.
                dest.rename(stage)
                raise
            return

        # Windows permits renaming a running executable, but not overwriting it.
        backup = exe.with_name(f"{exe.name}.{APP_VERSION}.bak")
        if backup.exists():
            raise UpdateError("同版本备份已存在，请先检查应用目录。")
        exe.rename(backup)
        try:
            new.rename(exe)
            restart(exe)
        except Exception:
            if not new.exists():
                exe.rename(new)
            backup.rename(exe)
            raise
