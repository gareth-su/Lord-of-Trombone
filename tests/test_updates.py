"""Offline update tests. Network transport and process launches are replaced."""

import hashlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request
from zipfile import ZipFile

from lord_of_trombone.services import updates as u

REPO = "team/Lord-of-Trombone"
TAG = "v99.10.0"
DATA = b"MZ test fixture"


def release(data=DATA, kind="exe", tag=TAG):
    name = f"Lord-of-Trombone-{tag.removeprefix('v')}-windows-x64.{kind}"
    return {"tag_name": tag, "draft": False, "prerelease": False, "body": "测试",
            "assets": [{"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                        "state": "uploaded", "browser_download_url": "http://invalid.invalid/file"}]}


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.stop = threading.Event()
        self.current = self.folder / "Lord of Trombone.exe"
        self.current.write_bytes(b"old program")
        self.info = u.parse_release(REPO, release(), "exe")

    def test_repository_only_accepts_github_and_no_secrets(self):
        for name in (REPO, f"https://github.com/{REPO}.git", f"https://github.com/{REPO}/releases/"):
            self.assertEqual(u.repository(name), REPO)
        for bad in ("", "a/..", "a/.", "a/b?token=q", "a/b#r", "a/b/tree",
                    "https://github.com.evil/a/b", "https://token@github.com/a/b", "http://github.com/a/b"):
            with self.assertRaises(u.UpdateError):
                u.repository(bad)

    def test_local_preferences_are_opt_in_and_separate(self):
        p = self.folder / "config.json"
        p.write_bytes(b"untouched")
        self.assertEqual(u.preferences(self.folder), ("gareth-su/Lord-of-Trombone", False))
        self.assertFalse((self.folder / u.SETTINGS).exists())
        u.save_preferences(self.folder, REPO, True)
        self.assertEqual(u.preferences(self.folder), (REPO, True))
        (self.folder / u.SETTINGS).write_bytes(b'{"repo":"team/Lord-of-Trombone","automatic":"yes"}')
        self.assertEqual(u.preferences(self.folder), (REPO, False))
        u.save_preferences(self.folder, "", True)
        self.assertEqual(u.preferences(self.folder), ("", False))
        self.assertFalse(json.loads((self.folder / u.SETTINGS).read_text())["automatic"])
        self.assertEqual(p.read_bytes(), b"untouched")

    def test_official_repository_and_malformed_preferences(self):
        with patch.object(u, "fetch", return_value=json.dumps(release()).encode()) as fetch:
            repo, automatic = u.preferences(self.folder)
            self.assertFalse(automatic)
            self.assertTrue(u.latest(repo, "exe", self.stop).available)
            self.assertEqual(fetch.call_args.args[0],
                             "https://api.github.com/repos/gareth-su/Lord-of-Trombone/releases/latest")
        for bad in ('{}', '{', '{"repo":"wrong","automatic":true}'):
            (self.folder / u.SETTINGS).write_text(bad)
            self.assertEqual(u.preferences(self.folder), ("", False))

    def test_stable_versions_only_and_numeric_order(self):
        with patch.object(u, "APP_VERSION", "99.9.9"):
            self.assertTrue(self.info.available)
            for tag in ("99.9.9", "v99.0.0"):
                self.assertFalse(u.parse_release(REPO, release(tag=tag), "exe").newer)
        for update in ({"draft": True}, {"prerelease": True}, {"tag_name": "v1.2.3-rc1"},
                       {"tag_name": "../x"}, {"tag_name": "v1.3"}, {"assets": {}}):
            with self.assertRaises(u.UpdateError):
                u.parse_release(REPO, {**release(), **update}, "exe")
        for kind in ("zip", "source"):
            item = u.parse_release(REPO, release(), kind)
            self.assertTrue(item.newer)
            self.assertFalse(item.available)

    def test_release_url_is_constructed_not_taken_from_untrusted_metadata(self):
        with patch.object(u, "fetch", return_value=json.dumps(release()).encode()) as fetch:
            item = u.latest(REPO, "exe", self.stop)
            self.assertEqual(fetch.call_args.args[0], f"https://api.github.com/repos/{REPO}/releases/latest")
            fetch.return_value = DATA
            self.assertEqual(u.download(item, self.stop, Mock()), DATA)
            self.assertEqual(fetch.call_args.args[0],
                             f"https://github.com/{REPO}/releases/download/{TAG}/{item.filename}")
            for data in (b"", DATA[:-1], b"Z" * len(DATA)):
                fetch.return_value = data
                with self.assertRaises(u.UpdateError):
                    u.download(item, self.stop, Mock())
        self.assertEqual(self.current.read_bytes(), b"old program")

    def test_sidecar_must_match_name_and_digest(self):
        doc = release()
        doc["assets"].append(dict(name=self.info.filename + ".sha256", state="uploaded"))
        for digest in (None, self.info.digest):
            if not digest:
                doc["assets"][0].pop("digest")
            else:
                doc["assets"][0]["digest"] = "sha256:" + digest
            info = u.parse_release(REPO, doc, "exe")
            sidecar = f"{self.info.digest}  {info.filename}\n".encode()
            with patch.object(u, "fetch", side_effect=[sidecar, DATA]):
                self.assertEqual(u.download(info, self.stop, Mock()), DATA)
            with patch.object(u, "fetch", return_value=sidecar + b"other"):
                with self.assertRaises(u.UpdateError):
                    u.download(info, self.stop, Mock())
        with patch.object(u, "fetch", return_value=b"0" * 64 + sidecar[64:]) as fetch:
            with self.assertRaises(u.UpdateError):
                u.download(info, self.stop, Mock())
            fetch.assert_called_once()

    def test_oversize_bad_digest_or_missing_verification(self):
        for change in ({"size": u.MAX_BYTES + 1}, {"size": -1}, {"digest": "unknown"}):
            doc = release()
            doc["assets"][0].update(change)
            with self.assertRaises(u.UpdateError):
                u.parse_release(REPO, doc, "exe")
        doc = release()
        doc["assets"][0].pop("digest")
        info = u.parse_release(REPO, doc, "exe")
        self.assertFalse(info.available)
        with self.assertRaises(u.UpdateError):
            u.download(info, self.stop, Mock())

    def test_redirects_cannot_leave_github(self):
        redirect = u.GitHubRedirect()
        for url in ("http://objects.githubusercontent.com/file", "https://example.com",
                    "https://objects.githubusercontent.com.evil/"):
            with self.assertRaises(u.UpdateError):
                redirect.redirect_request(Request(self.info.url), None, 302, "", {}, url)
        with self.assertRaises(u.UpdateError):
            redirect.redirect_request(Request("https://api.github.com/repos/a/b"), None, 301, "", {},
                                      "https://objects.githubusercontent.com/file")
        url = "https://release-assets.githubusercontent.com/demo"
        self.assertEqual(redirect.redirect_request(Request(self.info.url), None, 302, "", {}, url).full_url, url)

    def test_fetch_limits_cancel_and_rate_limit(self):
        with patch.dict("sys.modules", truststore=Mock()), patch.object(u, "build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.side_effect = [b"abc", b"", b"abcd"]
            self.assertEqual(u.fetch(self.info.url, 3, self.stop), b"abc")
            with self.assertRaises(u.UpdateError):
                u.fetch(self.info.url, 3, self.stop)
            self.stop.set()
            with self.assertRaisesRegex(u.UpdateError, "取消"):
                u.fetch(self.info.url, 3, self.stop)
            opener.return_value.open.side_effect = HTTPError(self.info.url, 403, "", {}, None)
            with self.assertRaisesRegex(u.UpdateError, "限制"):
                u.fetch(self.info.url, 3, threading.Event())

    def test_cancel_before_open_never_contacts_server(self):
        self.stop.set()
        with patch.dict("sys.modules", truststore=Mock()), patch.object(u, "build_opener") as opener:
            with self.assertRaisesRegex(u.UpdateError, "取消"):
                u.fetch(self.info.url, 64, self.stop)
            opener.return_value.open.assert_not_called()

    def test_portable_retry_after_failed_restart(self):
        folder = self.folder / "portable"
        folder.mkdir()
        current = folder / "Lord of Trombone.exe"
        current.write_bytes(b"original")
        archive = io.BytesIO()
        with ZipFile(archive, "w") as package:
            package.writestr("Lord of Trombone/Lord of Trombone.exe", DATA)
            package.writestr("Lord of Trombone/_internal/LICENSE", b"license")
        data = archive.getvalue()
        info = u.parse_release(REPO, release(data, "zip"), "zip")
        with patch.object(u, "restart", side_effect=OSError), self.assertRaises(OSError):
            u.install(info, data, current)
        self.assertEqual(current.read_bytes(), b"original")
        with patch.object(u, "restart") as restart:
            u.install(info, data, current)
            restart.assert_called_once_with(self.folder / "Lord-of-Trombone-99.10.0" / "Lord of Trombone.exe")
            self.assertEqual(restart.call_args.args[0].read_bytes(), DATA)

    def test_replace_keeps_backup_and_rolls_back_failed_launch(self):
        with patch.object(u, "restart", side_effect=OSError):
            with self.assertRaises(OSError):
                u.install(self.info, DATA, self.current)
        self.assertEqual(self.current.read_bytes(), b"old program")
        with patch.object(u, "restart") as restart:
            u.install(self.info, DATA, self.current)
            restart.assert_called_once_with(self.current)
            self.assertEqual(self.current.read_bytes(), DATA)
            self.assertEqual(next(self.folder.glob("*.bak")).read_bytes(), b"old program")
            with self.assertRaises(u.UpdateError):
                u.install(self.info, DATA, self.current)

    def test_portable_upgrade_does_not_overwrite_original_or_follow_paths(self):
        folder = self.folder / "portable"
        folder.mkdir()
        current = folder / "Lord of Trombone.exe"
        current.write_bytes(b"keep")
        for path in ("../escape", "x:stream", "CON", "a\\b", "x/../../p", "LICENSE"):
            archive = io.BytesIO()
            with ZipFile(archive, "w") as package:
                package.writestr("Lord of Trombone/Lord of Trombone.exe", DATA)
                package.writestr("Lord of Trombone/_internal/" + path, b"license")
            data = archive.getvalue()
            info = u.parse_release(REPO, release(data, "zip"), "zip")
            with patch.object(u, "restart") as restart:
                if path == "LICENSE":
                    u.install(info, data, current)
                    self.assertEqual(restart.call_args.args[0].read_bytes(), DATA)
                else:
                    with self.assertRaises(u.UpdateError):
                        u.install(info, data, current)
                    restart.assert_not_called()
            self.assertEqual(current.read_bytes(), b"keep")
