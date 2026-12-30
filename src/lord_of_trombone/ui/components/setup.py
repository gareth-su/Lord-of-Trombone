"""Desktop directory settings. Only the scanner walks song folders."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QFileDialog

from lord_of_trombone.core import cli as helper
from lord_of_trombone.library import paths
from lord_of_trombone.services.process import Job
from lord_of_trombone.ui.pages.locations import Locations

TITLES = {
    "steam": "选择包含 steamapps 的 Steam 或游戏库目录",
    "game": "选择包含 TromboneChamp.exe 的游戏目录",
    "custom": "选择自定义曲目目录",
    "workshop": "选择长号冠军的创意工坊目录",
}
INVALID = {
    "steam": "此处没有 steamapps，请选择 Steam 或游戏库的根目录。",
    "game": "找不到完整的游戏文件，请选择包含 TromboneChamp.exe 和游戏数据的目录。",
    "custom": "请选择存放自定义曲目的文件夹，不能选择整个磁盘。",
    "workshop": "请选择存放本游戏工坊曲目的文件夹，不能选择整个磁盘。",
}


def documents():
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return str(paths.existing("last_open", folder) or Path.home())


class LocalSetup:
    def __init__(self, owner, folder):
        self.owner = owner
        self.file = folder / "locations.json"
        self.dialog = None
        self.detected = {}
        self.message = ""
        self.error = False
        self.reported = False
        try:
            self.data = paths.preferences(self.file.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError):
            self.data = {}
        self.sync_commands()
        for worker in (owner.indexer, owner.worker):
            worker.directories.connect(self.receive)
        owner.tools.locations.clicked.connect(self.show)
        owner.catalog.locations_requested.connect(self.show)
        owner.catalog.open_directory = self.chart_directory
        owner.catalog.file_opened.connect(self.remember)

    def sync_commands(self):
        self.overrides = {k: v for k, v in self.data.items() if k in paths.KEYS}
        self.owner.indexer.folders = self.owner.worker.folders = self.overrides

    def game_install(self):
        # The launcher and its worker must verify the same installation.
        with paths.selected(self.overrides):
            return helper.find_trombone_install()

    def chart_directory(self):
        preferred = paths.existing("last_open", self.data.get("last_open"))
        if preferred:
            return str(preferred)
        # A click can beat the startup worker. Resolve only the known folders,
        # without traversing songs or waiting for the index to be written.
        pending = []
        if not self.detected:
            try:
                with paths.selected(self.overrides):
                    pending = helper.candidate_chart_roots(notify_panel=False)
            except OSError:
                pass
        for key in ("custom", "workshop"):
            candidates = [self.overrides.get(key), *self.detected.get(key, [])]
            candidates.extend(str(p) for p, source in pending
                              if source == key or (key == "custom" and source == "custom_collection"))
            for value in candidates:
                if folder := paths.existing(key, value):
                    return str(folder)
        return documents()

    def save(self, change):
        data = dict(self.data)
        for key, value in change.items():
            if value:
                data[key] = value
            else:
                data.pop(key, None)
        if data == self.data:
            return True
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            helper.write_json(self.file, data)
        except (OSError, helper.AutoplayError):
            return False
        self.data = data
        self.sync_commands()
        return True

    def remember(self, folder):
        if not self.save({"last_open": str(folder)}):
            self.owner.tools.set_status("未能记住谱面目录", error=True)

    @property
    def locked(self):
        return bool(self.owner.busy or self.owner.indexer.job or self.owner.closing)

    def show(self):
        if self.owner.closing or (self.owner.busy and self.owner.worker.job != Job.SCAN):
            return
        if not self.dialog:
            self.dialog = Locations(self.owner)
            self.dialog.choose_requested.connect(self.choose)
            self.dialog.reset_requested.connect(lambda key: self.change(key, None))
            self.dialog.rescan_requested.connect(self.rescan)
        self.dialog.show_overview()
        self.refresh(opening=True)
        self.dialog.open()
        if not self.detected and not self.locked and not self.error:
            self.rescan()

    def refresh(self, *, opening=False):
        self.owner.tools.locations.setEnabled(not self.owner.busy or self.owner.worker.job == Job.SCAN)
        if self.dialog and (opening or self.dialog.isVisible()):
            self.dialog.display(self.detected, self.overrides, self.locked, self.message, self.error)
        missing = bool(self.detected and not self.detected.get("game"))
        button = self.owner.tools.locations
        button.kind = "primary" if missing else "secondary"
        button.setToolTip("未识别到游戏，可手动选择安装目录" if missing else "查看或更改游戏与曲库位置")
        if missing and not self.owner.available and not self.owner.busy:
            stage = self.owner.home.stage
            if stage.status.text() == "游戏未启动":
                stage.status.setText("未找到游戏 · 工具 → 本机环境")

    def choose(self, key):
        if self.locked or key not in paths.KEYS:
            return
        current = self.detected.get(key, [])
        start = current[0] if current else (self.chart_directory() if key in ("custom", "workshop") else documents())
        folder = QFileDialog.getExistingDirectory(self.dialog, TITLES[key], start)
        if folder:
            self.change(key, folder)

    def change(self, key, raw):
        if self.locked or key not in paths.KEYS:
            return
        directory = paths.existing(key, raw) if raw else None
        if raw and not directory:
            self.message, self.error = INVALID[key], True
        elif not self.save({key: str(directory) if directory else None}):
            self.message, self.error = "未保存更改。请确认本机数据目录可以写入。", True
        else:
            self.rescan()
            return
        self.refresh()

    def rescan(self):
        if not self.locked:
            self.owner.begin(Job.SCAN)

    def starting(self):
        self.reported = False
        self.message, self.error = "", False

    def receive(self, report):
        self.detected = report
        self.reported = True
        self.refresh()

    def finished(self, code, stopped):
        self.error = bool(code and not stopped)
        if stopped:
            self.message = "已停止检测，之前的曲库仍可使用。"
        elif code:
            self.message = "曲库未更新，请检查目录和读取权限。"
        elif not self.reported:
            self.message = "未收到目录信息，请重新检测。"
        elif not self.detected.get("game"):
            self.message = "未找到游戏。可手动选择安装目录。"
        elif not self.detected.get("custom") and not self.detected.get("workshop"):
            self.message = "已找到游戏。安装或订阅曲目后可重新检测。"
        else:
            self.message = f"检测完成 · 曲库共 {len(self.owner.catalog.model.entries)} 首"
