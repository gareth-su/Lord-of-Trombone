"""Build the Windows x64 application and test both deliverables without a game."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import distribution
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from release import APP_NAME, NAME, ROOT, VERSION, archive_bytes

PRODUCT = NAME + "-windows-x64"


def metadata() -> str:
    version = tuple(map(int, VERSION.split("."))) + (0,)
    return f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={version}, prodvers={version}, mask=63, flags=0,
                      OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
    kids=[StringFileInfo([StringTable('040904B0', [
        StringStruct('FileDescription', '{APP_NAME}'),
        StringStruct('FileVersion', '{VERSION}'),
        StringStruct('OriginalFilename', '{APP_NAME}.exe'),
        StringStruct('ProductName', '{APP_NAME}'),
        StringStruct('ProductVersion', '{VERSION}')
    ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])"""


def freeze(stage: Path) -> Path:
    with ZipFile(io.BytesIO(archive_bytes())) as package:
        package.extractall(stage)
    source = stage / NAME
    (source / "version.txt").write_text(metadata(), encoding="utf-8")
    licenses = source / "licenses"
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", licenses / "Python.txt")
    copying, = (p for p in distribution("pyinstaller").files if p.name == "COPYING.txt")
    shutil.copyfile(copying.locate(), licenses / "PyInstaller.txt")
    notice, = (p for p in distribution("truststore").files if p.name == "LICENSE")
    shutil.copyfile(notice.locate(), licenses / "truststore.txt")
    output = stage / "output"
    subprocess.run([sys.executable, "-I", "-m", "PyInstaller", "--distpath", str(output),
                    "--workpath", str(stage / "work"), "--log-level", "WARN", "tools/windows.spec"],
                   cwd=source, check=True)
    return output


def smoke(exe: Path) -> None:
    with tempfile.TemporaryDirectory(prefix=APP_NAME + " 测试 ") as tmp:
        folder = Path(tmp)
        env = {k: v for k, v in os.environ.items() if not k.startswith(
            ("PYTHON", "SLIDEPILOT", "QT_", "QML", "TROMBONE", "VIRTUAL_ENV", "_PYI"))}
        env.update(PATH=str(Path(env["WINDIR"]) / "System32"), LOCALAPPDATA=tmp, QT_QPA_PLATFORM="offscreen")
        proc = subprocess.run([str(exe.resolve()), "--check-package"], cwd=folder, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
        result = (proc.stdout + proc.stderr).decode("utf-8", "replace")
        print(exe.name, result, flush=True)
        if proc.returncode or "Ran " not in result or "OK" not in result:
            raise RuntimeError(f"Application checks failed ({proc.returncode})")
        if any((folder / name).exists() for name in ("SlidePilot", APP_NAME)):
            raise RuntimeError("Unexpected profile writes")


def build(dest: Path) -> None:
    if sys.platform != "win32" or sys.maxsize <= 2**32 or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Build with Windows x64 Python 3.12")
    dest = dest.resolve()
    dest.mkdir(exist_ok=True, parents=True)
    for name in (PRODUCT + ext for ext in (".exe", ".zip", ".exe.sha256", ".zip.sha256")):
        if (dest / name).exists() or (dest / name).is_symlink():
            raise FileExistsError(f"{name} already exists. Choose another --out folder.")
    with tempfile.TemporaryDirectory(prefix=APP_NAME + " build ") as tmp:
        stage = Path(tmp)
        output = freeze(stage)
        app = output / APP_NAME
        exe = stage / (PRODUCT + ".exe")
        (output / (APP_NAME + "-standalone.exe")).rename(exe)
        # Offscreen tests use a different platform plugin from real Windows.
        for name in ("PySide6/plugins/platforms/qwindows.dll", "PySide6/plugins/platforms/qoffscreen.dll",
                     "CHANGELOG.md", "assets/mark.png", "examples/simple_scale.tmb", "docs/guides/弹窗应用操作指南.md",
                     "LICENSE", "licenses/NOTICE.md", "licenses/Python.txt", "licenses/PyInstaller.txt", "licenses/truststore.txt"):
            if not (app / "_internal" / name).is_file():
                raise RuntimeError(f"Missing Windows application file: {name}")
        smoke(exe)
        archive = stage / (PRODUCT + ".zip")
        with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=6) as package:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    if path.name in ("config.json", "charts_index.json", "locations.json", "updates.json", "onboarding.json") or path.suffix in (
                            ".bat", ".py", ".mp3", ".wav", ".ogg", ".mid"):
                        raise ValueError(f"Unexpected file in build: {path.name}")
                    package.write(path, Path(APP_NAME) / path.relative_to(app))
        with ZipFile(archive) as package:
            package.extractall(stage / "解压 验证")
        smoke(stage / "解压 验证" / APP_NAME / (APP_NAME + ".exe"))
        for artifact in (exe, archive):
            with artifact.open("rb") as src, (dest / artifact.name).open("xb") as dst:
                shutil.copyfileobj(src, dst)
            digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
            line = f"{digest}  {artifact.name}"
            with (dest / (artifact.name + ".sha256")).open("x", encoding="ascii", newline="\n") as file:
                print(line, file=file)
            print(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    build(parser.parse_args().out)
