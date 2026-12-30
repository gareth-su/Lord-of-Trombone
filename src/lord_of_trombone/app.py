"""Lord of Trombone desktop launcher and session controller."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QEvent, QPoint, QTimer
from PySide6.QtGui import QActionGroup, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QApplication, QFrame, QScrollArea

from lord_of_trombone.core import cli as helper
from lord_of_trombone.core.session import Progress
from lord_of_trombone.platform.live import Game, LiveError, game_window
from lord_of_trombone.services import updates
from lord_of_trombone.services.process import BASE, SCRIPT, Command, Job
from lord_of_trombone.ui.components.frame import FrameWindow
from lord_of_trombone.ui.components.motion import Motion, PanelMenu
from lord_of_trombone.ui.components.setup import LocalSetup
from lord_of_trombone.ui.pages.about import About
from lord_of_trombone.ui.pages.console import Footer, Header, Home, Phase
from lord_of_trombone.ui.pages.guide import BINDINGS, Guide, ToolsPage
from lord_of_trombone.ui.pages.library import Catalog
from lord_of_trombone.ui.theme.art import backdrop, draw_burst
from lord_of_trombone.ui.theme.widgets import PageStack, apply_theme, layout, symbol

WAIT_SECONDS = 120
TASK_TEXT = {
    Job.LAUNCH: "等待游戏窗口",
    Job.SCAN: "正在扫描曲库",
    Job.CHECK: "正在检查游戏",
    Job.TEST: "正在离线自检",
}
LIVE_TEXT = {
    Phase.STARTING: "正在读取谱面",
    Phase.WAITING: "等待下一局",
    Phase.PLAYING: "正在演奏",
    Phase.STOPPING: "正在停止演奏",
}
TESTS = (
    "tests.test_autoplay_core", "tests.test_live_player", "tests.test_desktop.SessionTests",
    "tests.test_desktop.TimelineTests", "tests.test_desktop.LocalFilesTests",
)


def data_folder() -> Path:
    if getattr(sys, "frozen", False):
        local = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return Path(local) / "SlidePilot"
    return BASE


class AutoplayApp(FrameWindow):
    def __init__(self, folder: Path | None = None, *, auto_scan=True):
        super().__init__()
        self.setWindowTitle(f"{helper.APP_NAME}  ·  长号冠军自动演奏")
        self.paper_key = None
        self.setMinimumSize(760, 480)
        folder = folder or data_folder()
        self.config = folder / helper.DEFAULT_CONFIG
        self.index = folder / helper.chart_index_path()
        self.available = False
        self.awaiting_launch = False
        self.closing = False
        self.phase = Phase.IDLE
        self.progress = None
        self.expected_path = None
        self.expected_name = ""
        self.problem = ""
        self.last_error = ""
        self.guide = None
        self.about = None
        self.indexer = Command(self)
        self.scan_context = ""
        self.indexer.line.connect(self.scan_line)
        self.indexer.finished.connect(self.index_finished)
        self.index_pending = auto_scan
        self.worker = Command(self)
        self.worker.line.connect(self.log)
        self.worker.progress.connect(self.snapshot)
        self.worker.finished.connect(self.finished)
        try:
            self.saved = helper.input_binding(self.config)
        except helper.AutoplayError:
            self.saved = None

        outer = layout(self)
        outer.addWidget(self.caption_bar)
        self.header = Header()
        outer.addWidget(self.header)
        self.viewport = QScrollArea()
        self.viewport.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport.setWidgetResizable(True)
        self.home = Home()
        self.intro_file = folder / "onboarding.json"
        try:
            self.home.show_setup = json.loads(self.intro_file.read_text(encoding="utf-8")) != {"dismissed": True}
        except (OSError, ValueError, RecursionError):
            self.home.show_setup = True
        self.catalog = Catalog(self.index)
        self.tools = ToolsPage(self.saved)
        self.pages = PageStack(self.home, self.catalog, self.tools)
        self.viewport.setWidget(self.pages)
        self.viewport.viewport().setAutoFillBackground(False)
        self.pages.setAutoFillBackground(False)
        outer.addWidget(self.viewport, 1)
        self.footer = Footer()
        outer.addWidget(self.footer)
        self.locations = LocalSetup(self, folder)
        self.motion = Motion(self)
        self.header.tabs.idClicked.connect(self.navigate)
        self.help_menu = PanelMenu(self)
        self.help_menu.addAction(symbol("book"), "使用指南    F1", self.help)
        self.help_menu.addAction(symbol("sliders"), "游戏设置指引", lambda: self.chapter("第一次使用"))
        self.help_menu.addAction(self.motion.reduce_action)
        self.help_menu.addSeparator()
        self.update_action = self.help_menu.addAction(symbol("info"), "关于与更新", self.show_about)
        for i, (icon, title) in enumerate((("shield", "隐私与权限"), ("folder", "本地数据"),
                                           ("log", "开源许可")), 1):
            self.help_menu.addAction(symbol(icon), title, lambda checked=False, n=i: self.show_about(n))
        self.header.help.clicked.connect(self.open_help_menu)
        self.update_badge("")
        self.footer.cancel.clicked.connect(self.stop)
        self.home.start.guide.clicked.connect(lambda: self.chapter("第一次使用"))
        self.home.start.sample.clicked.connect(self.open_sample)
        self.home.start.local.clicked.connect(self.open_file)
        self.home.start.doctor.clicked.connect(self.check_game)
        self.home.stage.binding.clicked.connect(self.open_binding_menu)
        self.binding_menu = PanelMenu(self)
        choices = QActionGroup(self.binding_menu)
        for i in range(self.tools.mode.count()):
            action = self.binding_menu.addAction(self.tools.mode.itemText(i))
            action.setCheckable(True)
            choices.addAction(action)
            action.triggered.connect(lambda checked, n=i: self.tools.mode.setCurrentIndex(n))
        self.home.setup.guide.clicked.connect(lambda: self.chapter("第一次使用"))
        self.home.setup.skip.clicked.connect(lambda: self.hide_setup(False))
        self.home.setup.dismiss.clicked.connect(lambda: self.hide_setup(True))
        self.home.stage.recover.clicked.connect(self.recover)
        self.home.stage.back.clicked.connect(self.dismiss_error)
        self.home.stage.reset.clicked.connect(self.reset_console)
        self.home.notice.logs.clicked.connect(lambda: self.navigate(2))
        self.home.results.details.clicked.connect(self.show_judgments)
        self.home.stage.primary.clicked.connect(self.primary)
        self.home.stage.prev.clicked.connect(lambda: self.cycle_binding(-1))
        self.home.stage.next.clicked.connect(lambda: self.cycle_binding(1))
        self.home.stage.stop.clicked.connect(self.stop)
        self.catalog.check_requested.connect(self.pin_chart)
        self.home.stage.unpin.clicked.connect(self.clear_chart)
        self.catalog.scan_requested.connect(lambda: self.begin(Job.SCAN))
        self.catalog.preview_state.connect(self.update_hint)
        self.tools.mode.currentIndexChanged.connect(self.update_binding)
        self.tools.doctor.clicked.connect(lambda: self.begin(Job.CHECK))
        self.tools.tests.clicked.connect(lambda: self.begin(Job.TEST))
        for i in range(3):
            self.shortcut(f"Ctrl+{i + 1}", lambda i=i: self.navigate(i))
        self.shortcut("Ctrl+F", self.search)
        self.shortcut("Ctrl+O", self.open_file)
        self.shortcut("F1", self.help)
        self.shortcut("Esc", self.escape)
        self.wait_clock = QElapsedTimer()
        self.wait_timer = QTimer(self, interval=500)
        self.wait_timer.timeout.connect(self.show_wait_time)
        self.detect_timer = QTimer(self, interval=1600)
        self.detect_timer.timeout.connect(self.detect)
        self.launch_timer = QTimer(self, singleShot=True, interval=45000)
        self.launch_timer.timeout.connect(self.launch_timeout)
        self.detect()
        self.detect_timer.start()
        self.update_binding()
        self.refresh()
        self.resize(1120, 766)
        if auto_scan:
            QTimer.singleShot(0, self.check_library)
        if updates.preferences(folder)[1]:
            QTimer.singleShot(1800, self.startup_update)

    def shortcut(self, key, callback):
        item = QShortcut(QKeySequence(key), self)
        item.setAutoRepeat(False)
        item.activated.connect(callback)

    def showEvent(self, event):
        super().showEvent(event)
        self.motion.show()

    def hideEvent(self, event):
        self.motion.pause()
        super().hideEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.ActivationChange, QEvent.Type.WindowStateChange) and hasattr(self, "motion"):
            self.motion.sync()

    def paintEvent(self, event):
        top = self.caption_bar.height()
        area = self.rect().adjusted(0, top, 0, 0)
        key = area.size(), self.devicePixelRatioF()
        if key != self.paper_key:
            self.paper = backdrop(*key)
            self.paper_key = key
        with QPainter(self) as p:
            p.translate(0, top)
            p.drawPixmap(0, 0, self.paper)
            draw_burst(p, area.width(), area.height(), self.motion.time)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.motion.finish_entrance()
        height = self.height() - self.caption_bar.height()
        compact = height < 662
        self.footer.setFixedHeight(44 if compact else 54)
        side = max(24 if self.width() < 920 else 36, (self.width() - 1380) // 2)
        self.header.layout().setContentsMargins(side, 0, side - 4, 0)
        self.footer.row.setContentsMargins(side, 0, side, 0)
        # Only a window resize changes the masthead. Page and task changes stay below it.
        nav_height = min(round(height * .18), round(self.width() * .125), 170)
        self.header.setFixedHeight(nav_height)
        for tab in self.header.tabs.buttons():
            tab.setFixedHeight(max(50, round(nav_height * .68)))
        self.header.help.setFixedHeight(max(46, round(nav_height * .64)))
        self.catalog.preview.set_compact(compact)
        self.update_hint()

    def fit_content(self):
        compact = self.height() - self.caption_bar.height() < 662
        tight = self.height() < 560 and not self.footer.isHidden()
        side = self.header.layout().contentsMargins().left()
        if self.pages.currentWidget() is self.home:
            self.pages.setContentsMargins(0, 0, 0, 0)
            self.home.stage.setMaximumHeight(round((self.width() - 2*side) * .84))
            self.home.column.setContentsMargins(side, 4 if tight else 10, side, 10 if compact else 20)
        else:
            vertical = 5 if tight else 12 if compact else 22
            self.pages.setContentsMargins(side, vertical, side, vertical)

    @property
    def busy(self):
        return self.worker.job is not None or self.awaiting_launch

    @property
    def live(self):
        return bool(self.worker.job and self.worker.job.live)

    @property
    def mode(self):
        return self.tools.mode.currentData() or self.saved

    def open_sample(self):
        self.navigate(1)
        self.catalog.open_sample()

    def check_game(self):
        if not self.busy:
            self.navigate(2)
            self.begin(Job.CHECK)

    def cycle_binding(self, direction):
        if self.busy:
            return
        modes = [key for key in BINDINGS if key != self.saved]
        if self.saved:
            modes.insert(0, self.saved)
        current = modes.index(self.mode) if self.mode in modes else (-1 if direction > 0 else 0)
        value = modes[(current + direction) % len(modes)]
        self.tools.mode.setCurrentIndex(0 if value == self.saved else self.tools.mode.findData(value))

    def open_binding_menu(self):
        if not self.busy:
            button = self.home.stage.binding
            self.binding_menu.popup(button.mapToGlobal(QPoint(0, button.height())))

    def update_binding(self):
        key = BINDINGS.get(self.mode, "请选择")
        self.home.stage.binding.setText(key)
        self.home.stage.binding.setAccessibleName(f"本次吹奏键为{key}，点击切换")
        for i, action in enumerate(self.binding_menu.actions()):
            action.setChecked(i == self.tools.mode.currentIndex())
        if self.home.remedy and self.home.remedy.action == "space" and (
                self.mode == "space" or (self.mode and "没有可用的吹奏键" in self.problem)):
            self.dismiss_error()
        if not self.mode:
            self.tools.set_status("原配置无效，请选择吹奏键", error=True)
        elif self.tools.mode.currentData():
            self.tools.set_status(f"本次使用{BINDINGS[self.mode]}")
        else:
            self.tools.set_status("")
        if self.phase == Phase.IDLE:
            self.refresh()

    def navigate(self, page):
        previous = self.pages.currentIndex()
        if page == 1 and self.pages.currentIndex() == page and self.catalog.in_preview:
            self.catalog.back()
        self.header.tabs.button(page).setChecked(True)
        self.pages.setCurrentIndex(page)
        self.update_hint()
        if page != previous:
            self.motion.change_page(1 if page > previous else -1)

    def update_hint(self):
        page = self.pages.currentWidget()
        tip = ""
        keys = None
        if self.busy:
            task = self.worker.job or Job.LAUNCH
            action = LIVE_TEXT.get(self.phase, "正在演奏") if task.live else TASK_TEXT[task]
            if self.worker.stopping:
                action = "正在停止任务"
            self.tools.set_status(action)
            # The live console already has its own stop button.
            if not (task.live and page is self.home):
                tip = action
        elif page is self.catalog and self.height() >= 540:
            keys = self.footer.preview_keys if self.catalog.in_preview else self.footer.library_keys
        self.footer.display(tip, shortcuts=keys, stopping=self.worker.stopping)
        self.fit_content()
        self.motion.sync()

    def open_help_menu(self):
        button = self.header.help
        self.help_menu.popup(button.mapToGlobal(QPoint(button.width() - self.help_menu.sizeHint().width(),
                                                       button.height() + 3)))

    def update_badge(self, version):
        tip = f"发现新版 v{version}" if version else "帮助与关于"
        self.update_action.setText(f"关于与更新    v{version}" if version else "关于与更新")
        button = self.header.help
        button.icon_name = "refresh" if version else "help"
        button.kind = "link" if version else "ghost"
        button.setAccessibleName(tip)
        button.setToolTip(tip)
        button.update()

    def startup_update(self):
        if not self.closing and not self.about and not self.live:
            self.about = About(self)
            if self.about.auto.isChecked():
                self.about.check()

    def show_about(self, index=0):
        if self.about is None:
            self.about = About(self)
        self.about.select(int(index))
        if not self.about.operation and not self.about.repo and int(index) == 0:
            self.about.address.setFocus()
        self.about.open()

    def help(self):
        if self.guide is None:
            self.guide = Guide(self)
        if self.guide.isVisible():
            self.guide.raise_()
        else:
            self.guide.open()

    def chapter(self, title):
        self.help()
        sections = self.guide.sections
        self.guide.show_chapter(next((i for i, (name, _) in enumerate(sections) if name == title), 0))

    def hide_setup(self, remember):
        if remember:
            try:
                self.intro_file.parent.mkdir(parents=True, exist_ok=True)
                helper.write_json(self.intro_file, {"dismissed": True})
            except (OSError, helper.AutoplayError):
                self.home.setup.dismiss.setText("保存失败，重试")
                self.home.setup.dismiss.setToolTip("请检查数据目录的写入权限，或选择本次跳过。")
                return
        self.home.show_setup = False
        self.refresh()

    def reset_console(self):
        if not self.busy and self.phase == Phase.DONE:
            self.phase, self.progress = Phase.IDLE, None
            self.refresh()

    def dismiss_error(self):
        if self.phase == Phase.ERROR and not self.busy:
            self.problem = self.last_error = ""
            self.phase = Phase.IDLE
            self.tools.set_status("")
            self.refresh()

    def recover(self):
        if self.busy or not self.home.remedy:
            return
        action = self.home.remedy.action
        if action == "space":
            self.tools.mode.setCurrentIndex(self.tools.mode.findData("space"))
            self.dismiss_error()
        elif action == "updates":
            self.show_about(0)
        elif action in ("setup", "help"):
            self.chapter("第一次使用" if action == "setup" else "工具与排查")
        elif action == "library":
            self.dismiss_error()
            self.clear_chart()
            self.search()
        elif action == "check":
            self.check_game()
        elif action == "wait":
            self.begin(Job.WAIT)
        elif action == "launch":
            self.detect()
            if not self.available:
                self.begin(Job.LAUNCH)

    def show_wait_time(self):
        if self.phase != Phase.WAITING or not self.live:
            self.wait_timer.stop()
            return
        seconds = max(0, WAIT_SECONDS - self.wait_clock.elapsed() // 1000)
        self.home.notice.title.setText(f"等待开局  ·  约 {seconds // 60}:{seconds % 60:02d}" if seconds else "正在确认开局状态")

    def show_judgments(self):
        self.navigate(2)
        self.tools.show_judgments()

    def search(self):
        self.navigate(1)
        if self.catalog.in_preview:
            self.catalog.back()
        if self.catalog.model.entries:
            self.catalog.search.setFocus()
            self.catalog.search.selectAll()

    def open_file(self):
        if not self.live:
            self.navigate(1)
            self.catalog.choose()

    def escape(self):
        if self.busy:
            self.stop()
        elif self.pages.currentIndex() == 1 and self.catalog.in_preview:
            self.catalog.back()
        elif self.pages.currentIndex() == 1 and self.catalog.search.text():
            self.catalog.clear_filters()
        else:
            self.navigate(0)

    def pin_chart(self, path, name):
        if self.busy:
            return
        self.dismiss_error()
        self.phase, self.progress = Phase.IDLE, None
        self.expected_path, self.expected_name = path, name
        self.navigate(0)
        self.refresh()

    def clear_chart(self):
        if not self.live:
            self.expected_path, self.expected_name = None, ""
            self.refresh()

    def refresh(self):
        self.home.refresh(self.phase, self.available, self.progress, self.problem, self.expected_name)
        stage = self.home.stage
        stage.primary.setEnabled(not self.busy)
        for control in (stage.auto, stage.wait, *stage.keys):
            control.setEnabled(not self.busy)
        self.home.start.doctor.setEnabled(not self.busy)
        stage.reset.setEnabled(not self.busy)
        stage.recover.setEnabled(not self.busy)
        stage.back.setEnabled(not self.busy)
        if self.wait_timer.isActive():
            self.show_wait_time()
        self.catalog.set_busy(self.busy, self.worker.job == Job.SCAN, self.indexer.job is not None)
        for control in (self.tools.tests, self.tools.doctor, self.tools.mode):
            control.setEnabled(not self.busy)
        self.locations.refresh()
        self.update_hint()

    def detect(self):
        if self.live:
            return
        try:
            found = bool(game_window())
        except OSError:
            found = False
        if found == self.available and not (found and self.awaiting_launch):
            return
        self.available = found
        if found and self.home.remedy and self.home.remedy.action == "launch":
            self.dismiss_error()
        if found and self.awaiting_launch:
            self.launch_timer.stop()
            self.awaiting_launch = False
            self.phase = Phase.IDLE
            self.log("已检测到游戏窗口。")
            self.tools.set_status("已检测到游戏")
        self.refresh()

    def launch_timeout(self):
        self.awaiting_launch = False
        self.fail("未检测到游戏窗口。请确认 Steam 已启动，或在 Steam 中打开游戏。")

    def primary(self):
        if self.busy:
            return
        if self.available:
            self.begin(Job.WAIT if self.home.stage.wait.isChecked() else Job.PLAY)
        else:
            self.detect()
            if not self.available:
                self.begin(Job.LAUNCH)

    def scan_line(self, text):
        if text.startswith("@slidepilot/library "):
            self.scan_context = text.removeprefix("@slidepilot/library ")
            return True
        return False

    def log(self, text):
        if self.worker.job == Job.SCAN and self.scan_line(text):
            return
        if self.worker.job == Job.TEST:
            if text == "OK" or set(text) == {"-"}:
                return
            if result := re.fullmatch(r"Ran (\d+) tests? in ([.\d]+)s", text):
                text = f"已检查 {result[1]} 项，用时 {result[2]} 秒。"
        self.tools.append(text)
        if text.startswith("错误："):
            self.last_error = text[3:].strip()

    def fail(self, reason):
        self.phase, self.problem = Phase.ERROR, reason
        self.progress = None
        if self.last_error != reason:
            self.log("错误：" + reason)
        self.tools.set_status("请查看日志", error=True)
        self.refresh()

    def scan_arguments(self):
        self.scan_context = ""
        self.locations.starting()
        try:
            self.index.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.catalog.finish_scan("denied", 1, False)
            self.locations.finished(1, False)
            self.locations.refresh()
            return None
        return [str(SCRIPT), "list", "--summary-only", "--panel-status", "--index", str(self.index)]

    def check_library(self):
        if (not self.index_pending or self.closing or self.live or self.indexer.job
                or self.worker.job == Job.SCAN):
            return
        self.index_pending = False
        if args := self.scan_arguments():
            self.indexer.run(Job.SCAN, [*args, "--refresh"])
            self.refresh()

    def index_finished(self, job, code, stopped):
        if self.closing:
            self.close()
            return
        if self.index_pending:
            self.check_library()
        else:
            self.catalog.finish_scan(self.scan_context, code, stopped)
            self.locations.finished(code, stopped)
        self.refresh()

    def begin(self, job):
        if self.busy or self.closing:
            return
        self.last_error = ""
        mode = self.mode
        if job.live:
            self.progress = None
            self.tools.run_id += 1
            if not mode:
                self.fail("没有可用的吹奏键，请在工具页选择空格或鼠标按键。")
                return
            try:
                # Transfer foreground while the panel is still the user's active window.
                # The player independently verifies and claims the window before any keypress.
                with Game(self.locations.game_install()) as game:
                    game.focus()
            except (LiveError, helper.AutoplayError, OSError) as exc:
                self.fail(str(exc) if not isinstance(exc, OSError) else "无法检查游戏安装路径与读取权限。")
                return
            # Yield to the player immediately and finish the check after this run.
            if self.indexer.job:
                self.index_pending = True
                self.indexer.stop()
            self.phase = Phase.WAITING if job == Job.WAIT else Phase.STARTING
            action = (["play", str(self.expected_path), "--auto-sync"]
                      if self.expected_path else ["follow"])
            args = [str(SCRIPT), *action, "--input", mode]
            if job == Job.WAIT:
                args.extend(["--wait-for-game", "--timeout", str(WAIT_SECONDS)])
                self.wait_clock.start()
                self.wait_timer.start()
        elif job == Job.LAUNCH:
            self.phase = Phase.LAUNCHING
            args = [str(SCRIPT), "launch"]
        elif job == Job.CHECK:
            if not mode:
                self.tools.set_status("请先选择吹奏键", error=True)
                return
            args = [str(SCRIPT), "doctor", "--input", mode]
        elif job == Job.SCAN:
            if self.indexer.job or not (args := self.scan_arguments()):
                return
            self.index_pending = False
        elif job == Job.TEST:
            args = ["-m", "unittest", "-q", *TESTS]
        else:
            raise ValueError("Unknown job")
        self.worker.run(job, args, binding=mode if job.live else None)
        self.refresh()

    def snapshot(self, item: Progress):
        if not self.live or self.worker.stopping:
            return
        self.wait_timer.stop()
        self.progress = item
        if item.position is not None:
            self.phase = Phase.PLAYING if item.position >= item.first else Phase.STARTING
        elif item.judged:
            self.phase = Phase.PLAYING
        elif self.phase == Phase.WAITING:
            self.phase = Phase.STARTING
        self.home.refresh(self.phase, self.available, item, pinned=self.expected_name)
        self.update_hint()

    def stop(self):
        if self.awaiting_launch:
            self.awaiting_launch = False
            self.launch_timer.stop()
            self.phase = Phase.IDLE
            self.log("已停止等待游戏窗口。")
            self.tools.set_status("已停止等待")
        elif self.worker.job:
            if self.live:
                self.phase = Phase.STOPPING
            self.worker.stop()
        self.refresh()

    def finished(self, job, code, stopped):
        error = self.last_error or "任务未能完成，请查看运行日志。"
        if job.live and not stopped and not code and not (self.progress and self.progress.complete):
            code, error = 1, "没有收到完整判定，请在游戏中核对结算。"
        if stopped:
            summary = "演奏已停止" if job.live else f"{job.value}已取消"
        elif code:
            summary = "演奏未完成" if job.live else f"{job.value}失败"
        elif job.live:
            summary = "演奏完成"
        else:
            summary = {Job.CHECK: "游戏检查通过", Job.TEST: "离线自检通过",
                       Job.LAUNCH: "已请求启动游戏", Job.SCAN: "扫描完成"}[job]
        if job == Job.CHECK and not code and not stopped and self.home.remedy and self.home.remedy.action in ("check", "updates"):
            self.dismiss_error()
        self.tools.set_status(summary, error=bool(code and not stopped))
        self.log(summary)
        if self.closing:
            self.close()
            return
        if job.live:
            self.expected_path, self.expected_name = None, ""
            if stopped:
                self.phase = Phase.CANCELLED
                self.progress = None
            elif code:
                self.fail(error)
            else:
                self.phase = Phase.DONE
            self.check_library()
        elif job == Job.LAUNCH:
            if stopped:
                self.phase = Phase.IDLE
            elif code:
                self.fail(error)
            else:
                self.awaiting_launch = True
                self.launch_timer.start()
        elif job == Job.SCAN:
            self.catalog.finish_scan(self.scan_context, code, stopped)
            self.locations.finished(code, stopped)
        self.detect()
        self.refresh()

    def closeEvent(self, event):
        if self.about:
            if self.about.operation == "install":
                event.ignore()
                return
            self.about.cancel()
        self.closing = True
        self.motion.pause()
        if self.worker.job or self.indexer.job:
            event.ignore()
            self.indexer.stop()
            self.stop()
        else:
            self.wait_timer.stop()
            self.detect_timer.stop()
            self.launch_timer.stop()
            event.accept()


def main() -> int:
    helper.configure_stdio()
    if sys.argv[1:] == ["--check-ui"]:
        print(f"{helper.APP_NAME} {helper.APP_VERSION} · 桌面组件可用。")
        return 0
    if os.name == "nt" and not getattr(sys, "frozen", False) and sys.argv[1:] == ["--background"]:
        subprocess.Popen(
            [sys.executable, str(BASE / "src" / "desktop.py")], cwd=BASE,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return 0
    app = QApplication([sys.argv[0]])
    app.setApplicationName(helper.APP_NAME)
    apply_theme(app)
    window = AutoplayApp()
    screen = window.screen().availableGeometry()
    window.resize(min(window.width(), screen.width() - 32), min(window.height(), screen.height() - 64))
    window.show()
    return app.exec()
