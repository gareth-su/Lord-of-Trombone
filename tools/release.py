"""Build and verify a local source archive. No Git checkout or network required."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import stat
import sys
import tempfile
import tomllib
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo
from zlib import error as CompressionError

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "Lord of Trombone"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
NAME = f"{APP_NAME.replace(' ', '-')}-{VERSION}"

# Explicit on purpose: nobody's music, art, settings, traces or development
# notes should leak into a release, even in a non-Git working directory.
FILES = (
    ".gitattributes",
    ".github/ISSUE_TEMPLATE/bug.yml",
    ".github/ISSUE_TEMPLATE/feature.yml",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/workflows/checks.yml",
    ".gitignore",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "README.en.md",
    "README.md",
    "SECURITY.md",
    "assets/mark.png",
    "docs/development/architecture.md",
    "docs/development/chart-drafts.md",
    "docs/development/validation.md",
    "docs/guides/使用指南.md",
    "docs/guides/弹窗应用操作指南.md",
    "docs/guides/每次演奏新歌流程.md",
    "docs/images/banner.jpg",
    "docs/images/console.png",
    "docs/images/exe.png",
    "docs/images/library.png",
    "docs/images/preview.png",
    "docs/images/social.jpg",
    "docs/images/tour.gif",
    "docs/images/zip.png",
    "examples/config.example.json",
    "examples/simple_scale.tmb",
    "licenses/Apache-2.0.txt",
    "licenses/GPL-3.0-only.txt",
    "licenses/LGPL-3.0-only.txt",
    "licenses/NOTICE.md",
    "pyproject.toml",
    "scripts/auto_chart.bat",
    "scripts/find_python.bat",
    "scripts/launch_app.bat",
    "scripts/setup_app.bat",
    "src/cli.py",
    "src/desktop.py",
    "src/lord_of_trombone/__init__.py",
    "src/lord_of_trombone/app.py",
    "src/lord_of_trombone/core/__init__.py",
    "src/lord_of_trombone/core/cli.py",
    "src/lord_of_trombone/core/player.py",
    "src/lord_of_trombone/core/session.py",
    "src/lord_of_trombone/library/__init__.py",
    "src/lord_of_trombone/library/paths.py",
    "src/lord_of_trombone/library/timeline.py",
    "src/lord_of_trombone/platform/__init__.py",
    "src/lord_of_trombone/platform/live.py",
    "src/lord_of_trombone/resources.py",
    "src/lord_of_trombone/services/__init__.py",
    "src/lord_of_trombone/services/process.py",
    "src/lord_of_trombone/services/updates.py",
    "src/lord_of_trombone/ui/__init__.py",
    "src/lord_of_trombone/ui/components/__init__.py",
    "src/lord_of_trombone/ui/components/frame.py",
    "src/lord_of_trombone/ui/components/motion.py",
    "src/lord_of_trombone/ui/components/setup.py",
    "src/lord_of_trombone/ui/feedback.py",
    "src/lord_of_trombone/ui/pages/__init__.py",
    "src/lord_of_trombone/ui/pages/about.py",
    "src/lord_of_trombone/ui/pages/console.py",
    "src/lord_of_trombone/ui/pages/guide.py",
    "src/lord_of_trombone/ui/pages/library.py",
    "src/lord_of_trombone/ui/pages/locations.py",
    "src/lord_of_trombone/ui/pages/preview.py",
    "src/lord_of_trombone/ui/theme/__init__.py",
    "src/lord_of_trombone/ui/theme/art.py",
    "src/lord_of_trombone/ui/theme/widgets.py",
    "tests/__init__.py",
    "tests/test_autoplay_core.py",
    "tests/test_chart_pipeline.py",
    "tests/test_desktop.py",
    "tests/test_live_player.py",
    "tests/test_release.py",
    "tests/test_updates.py",
    "tools/__init__.py",
    "tools/build_windows.py",
    "tools/chart_drafts.py",
    "tools/check.py",
    "tools/release.py",
    "tools/render_docs.py",
    "tools/windows.spec",
)

# Flag common accidental inclusions in documentation and code, never inspect
# or enumerate private directories looking for files to include.
PRIVATE = re.compile(r"(?i)[a-z]:[\\/]+(?:users|documents and settings|steamlibrary)[\\/]|"
                     r"(?:gh[pousr]_[A-Za-z0-9]{32,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")


IMAGE_HEADERS = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"),
}


def source_bytes(root: Path, name: str) -> bytes:
    rel = PurePosixPath(name)
    if rel.is_absolute() or ".." in rel.parts or "\\" in name or ":" in name:
        raise ValueError(f"Invalid source name: {name}")
    path = root / rel
    if not path.is_file() or path.resolve() != root.resolve() / rel:
        raise ValueError(f"Missing file or redirected path: {name}")
    if any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root)):
        raise ValueError(f"Links are not allowed: {name}")
    data = path.read_bytes()
    if rel.suffix in IMAGE_HEADERS:
        if not data.startswith(IMAGE_HEADERS[rel.suffix]):
            raise ValueError(f"Invalid image header: {name}")
        return data
    text = data.decode("utf-8-sig").replace("\r\n", "\n")
    if PRIVATE.search(text) or "\x00" in text:
        raise ValueError(f"Check for private data in {name}")
    return (text.replace("\n", "\r\n") if name.endswith(".bat") else text).encode()


def archive_bytes(root=ROOT) -> bytes:
    if len({s.casefold() for s in FILES}) != len(FILES):
        raise ValueError("Duplicate source file")
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name in FILES:
            info = ZipInfo(f"{NAME}/{name}", (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            compression = ZIP_STORED if PurePosixPath(name).suffix in IMAGE_HEADERS else ZIP_DEFLATED
            archive.writestr(info, source_bytes(root, name), compress_type=compression, compresslevel=9)
    return data.getvalue()


def checksum(data: bytes) -> str:
    return f"{hashlib.sha256(data).hexdigest()}  {NAME}.zip\n"


def verify(data: bytes, digest: str, root=ROOT) -> None:
    if checksum(data) != digest:
        raise ValueError("Archive SHA-256 mismatch")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            expected = [f"{NAME}/{name}" for name in FILES]
            if archive.namelist() != expected:
                raise ValueError("Unexpected, missing or duplicate entries")
            for name, entry in zip(FILES, archive.infolist(), strict=True):
                source = source_bytes(root, name)
                if (entry.file_size != len(source) or not stat.S_ISREG(entry.external_attr >> 16)
                        or entry.flag_bits & 1 or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                        or archive.read(entry) != source):
                    raise ValueError(f"Source mismatch: {name}")
    except (BadZipFile, CompressionError, EOFError) as exc:
        raise ValueError("Corrupt ZIP archive") from exc


def publish_local(dest: Path, data: bytes) -> None:
    """Replace a generated file atomically. The caller has checked overwrite policy."""
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(data)
    try:
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def build(out_dir: Path, *, replace=False, verify_only=False) -> Path:
    archive = out_dir / f"{NAME}.zip"
    sidecar = archive.with_suffix(".zip.sha256")
    if not verify_only:
        data = archive_bytes()
        digest = checksum(data)
        verify(data, digest)
        for file, value in ((archive, data), (sidecar, digest.encode())):
            if file.is_symlink() or (file.exists() and not file.is_file()):
                raise ValueError(f"Invalid output: {file.name}")
            if file.exists() and file.read_bytes() != value and not replace:
                raise FileExistsError("Output differs. Choose another --out or use --replace.")
        out_dir.mkdir(parents=True, exist_ok=True)
        publish_local(archive, data)
        publish_local(sidecar, digest.encode())
    verify(archive.read_bytes(), sidecar.read_text(encoding="ascii"))
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Only verify the archive against the current tree")
    mode.add_argument("--replace", action="store_true", help="Replace an older archive with the same version")
    mode.add_argument("--list", action="store_true", help="Print the explicit release manifest")
    args = parser.parse_args()
    if args.list:
        print(*FILES, sep="\n")
        return 0
    try:
        archive = build(args.out, replace=args.replace, verify_only=args.verify)
    except (OSError, ValueError) as exc:
        print(f"Release check failed: {exc}", file=sys.stderr)
        return 1
    print(f"Verified {len(FILES)} files in {archive}")
    print(checksum(archive.read_bytes()).strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
