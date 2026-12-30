"""Source-distribution and privacy regressions. Does not create a Git repository."""

import io
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from lord_of_trombone.core.cli import APP_NAME, APP_SLUG, APP_VERSION
from lord_of_trombone.resources import resource_root
from tools import release


class ReleaseTests(unittest.TestCase):
    def test_public_version_matches_the_application_and_changelog(self):
        self.assertEqual(release.VERSION, APP_VERSION)
        self.assertEqual(release.APP_NAME, APP_NAME)
        self.assertEqual(release.NAME, f"{APP_SLUG}-{APP_VERSION}")
        self.assertIn("## " + APP_VERSION, (release.ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_frozen_resources_use_the_same_canonical_path_as_chart_previews(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "examples").mkdir()
            alias = folder / "examples" / ".."
            with (patch.object(sys, "frozen", True, create=True),
                  patch.object(sys, "_MEIPASS", str(alias), create=True)):
                self.assertEqual(resource_root(), folder.resolve())

    def test_source_entrypoints_and_illustrated_guides_are_shipped(self):
        for name in ("src/desktop.py", "src/cli.py", "docs/guides/弹窗应用操作指南.md",
                     "tools/chart_drafts.py", "scripts/launch_app.bat", "scripts/setup_app.bat"):
            self.assertIn(name, release.FILES)
        self.assertFalse(any("/" not in n and n.endswith((".py", ".bat")) for n in release.FILES))

    def test_git_exceptions_are_exactly_the_public_manifest(self):
        lines = (release.ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        rules = [line for line in lines if line and not line.startswith("#")]
        self.assertEqual(rules[0], "*")
        self.assertTrue(all(s.startswith("!/") for s in rules[1:]))
        permitted = {s[2:] for s in rules[1:] if not s.endswith("/")}
        self.assertEqual(permitted, set(release.FILES))
        folders = {s[2:-1] for s in rules[1:] if s.endswith("/")}
        required = {str(p.as_posix()) for name in release.FILES for p in Path(name).parents if p != Path(".")}
        self.assertEqual(folders, required)

    def test_clean_package_reproducible_and_independent_of_other_files(self):
        one = release.archive_bytes()
        self.assertEqual(one, release.archive_bytes())
        release.verify(one, release.checksum(one))
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(io.BytesIO(one)) as package:
                package.extractall(tmp)
            clean = Path(tmp) / release.NAME
            for name in ("config.json", "charts_index.json", "trace.csv", "music.ogg", ".env", "排查报告.txt"):
                self.assertFalse((clean / name).exists())
                (clean / name).write_bytes(b"private")
            (clean / "assets" / "unreviewed.png").write_bytes(b"private")
            self.assertEqual(one, release.archive_bytes(clean))

    def test_checksum_and_contents_are_both_checked(self):
        original = release.archive_bytes()
        with self.assertRaisesRegex(ValueError, "Corrupt ZIP"):
            release.verify(original[:200], release.checksum(original[:200]))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            release.verify(original, "wrong hash")
        tampered = io.BytesIO(original)
        with zipfile.ZipFile(tampered, "a") as f:
            f.writestr(release.NAME + "/unexpected.txt", b"not listed")
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            release.verify(tampered.getvalue(), release.checksum(tampered.getvalue()))

    def test_protect_existing_files_and_check_only_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / f"{release.NAME}.zip"
            with self.assertRaises(FileNotFoundError):
                release.build(root, verify_only=True)
            target.write_bytes(b"original")
            with self.assertRaises(FileExistsError):
                release.build(root)
            self.assertEqual(target.read_bytes(), b"original")

    def test_refuse_wrong_paths_and_private_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("../README.md", "/test", "C:/test", "missing"):
                with self.assertRaises(ValueError):
                    release.source_bytes(root, name)
            private = root / "bad.md"
            private.write_text("/".join(("Z:", "Users", "sample", "demo")), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "private data"):
                release.source_bytes(root, private.name)
            with patch.object(Path, "is_symlink", return_value=True):
                with self.assertRaisesRegex(ValueError, "Links"):
                    release.source_bytes(root, private.name)

    def test_archive_only_ships_original_example_and_portable_launchers(self):
        charts = [name for name in release.FILES if Path(name).suffix in (".tmb", ".mid", ".ogg", ".mp3", ".wav")]
        self.assertEqual(charts, ["examples/simple_scale.tmb"])
        example = json.loads(release.source_bytes(release.ROOT, charts[0]))
        self.assertEqual(example["trackRef"], "autoplay_scale")
        for name in release.FILES:
            if name.endswith(".bat"):
                payload = release.source_bytes(release.ROOT, name)
                self.assertNotIn(b"\n", payload.replace(b"\r\n", b""))
                self.assertTrue(all(line.rstrip() == line for line in payload.splitlines()), name)
                self.assertNotIn(b"USERPROFILE", payload)
                if name != "scripts/find_python.bat":
                    self.assertIn(b"%~dp0find_python.bat", payload)

    def test_reject_text_disguised_as_document_art(self):
        with tempfile.TemporaryDirectory() as tmp:
            for extension in (".jpg", ".gif", ".png"):
                name = "cover" + extension
                Path(tmp, name).write_bytes(b"plain text")
                with self.assertRaisesRegex(ValueError, "Invalid image header"):
                    release.source_bytes(Path(tmp), name)

    def test_no_broken_local_document_links(self):
        for name in release.FILES:
            if not name.endswith(".md"):
                continue
            text = (release.ROOT / name).read_text(encoding="utf-8")
            links = re.findall(r"\]\(([^)\n]+)\)", text)
            links.extend(re.findall(r'(?:href|src)="([^"]+)"', text))
            for link in links:
                if link.startswith(("https://", "#")):
                    continue
                rel = Path(name).parent / link.partition("#")[0]
                self.assertIn(Path(os.path.normpath(rel)).as_posix(), release.FILES, msg=f"{name}: {link}")


if __name__ == "__main__":
    unittest.main()
