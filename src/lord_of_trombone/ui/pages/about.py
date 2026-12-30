"""About, permissions, local data and GitHub Releases. Network work stays off the UI thread."""

from __future__ import annotations

import queue
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QLabel,
    QLineEdit,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QWidget,
)

from lord_of_trombone.core.cli import APP_NAME, APP_VERSION, AutoplayError
from lord_of_trombone.resources import ROOT
from lord_of_trombone.services import updates
from lord_of_trombone.ui.pages.guide import MenuDialog
from lord_of_trombone.ui.theme.widgets import (
    ASSETS,
    DIM,
    EDGE,
    FIELD,
    GOLD,
    MINT,
    RED,
    SUB,
    TEXT,
    Button,
    Combo,
    GameTitle,
    Icon,
    PageStack,
    Tween,
    font,
    glyph,
    label,
    layout,
    panel,
    rule,
    tint,
)

NOTICES = {
    f"{APP_NAME} · MIT": "LICENSE",
    "第三方组件与版权": "licenses/NOTICE.md",
    "Qt / PySide6 / Shiboken · LGPL v3": "licenses/LGPL-3.0-only.txt",
    "GNU GPL v3": "licenses/GPL-3.0-only.txt",
    "Apache 2.0": "licenses/Apache-2.0.txt",
    "Python": "licenses/Python.txt",
    "PyInstaller": "licenses/PyInstaller.txt",
    "truststore · MIT": "licenses/truststore.txt",
}
PRIVACY = (
    ("folder", "曲库与本地文件", "启动后读取 Steam 库位置，在游戏自定义曲和创意工坊目录查找谱面。"
     "索引包含曲名、作者和本机路径。单独打开的谱面仅用于预览或本局核对。"
     "手选目录和最近打开谱面的文件夹只保存在本机，不上传路径。"),
    ("shield", "游戏与输入权限", "空闲时检测窗口。检查游戏和开演时以只读方式核对游戏进程。"
     "演奏时读取谱面、时钟、设置和判定，控制鼠标与吹奏键。自动开局还会按一次回车。按 Esc 停止。"
     "请使用普通用户权限。"),
    ("refresh", "网络与日志", "不上传曲库、日志或成绩。检查和下载更新时会连接 GitHub，"
     "对方可见 IP 地址、请求的仓库和应用版本。默认关闭启动检查。运行日志仅保留在当前窗口，点击复制才写入剪贴板。"),
    ("info", "使用声明", "本项目与游戏开发者和 Steam 无隶属关系。不修改游戏内存、分数或存档，"
     "游戏本身可能保存成绩与奖励。仅用于允许自动输入的个人练习，请勿作为人工成绩提交。"),
)


def reader(name):
    text = QTextBrowser()
    text.setAccessibleName(name)
    text.setOpenLinks(False)
    text.setOpenExternalLinks(False)
    text.setFont(font(14))
    return text


def scroll(page):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setWidget(page)
    area.viewport().setAutoFillBackground(False)
    page.setAutoFillBackground(False)
    return area


def block(parent, icon, title, description):
    box = layout(horizontal=True, gap=14)
    box.addWidget(Icon(icon, GOLD, 23), alignment=Qt.AlignmentFlag.AlignTop)
    words = layout(gap=5)
    words.addWidget(label(title, 17, GOLD, 710))
    words.addWidget(label(description, 14, SUB, 430, wrap=True))
    box.addLayout(words, 1)
    parent.addLayout(box)


class StartupSwitch(QCheckBox):
    def __init__(self, title):
        super().__init__(title)
        self.slide = Tween(self, 160)
        self.toggled.connect(self.slide.move_to)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 52, 30)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        mix = self.slide.amount
        on = mix > .5
        enabled = self.isEnabled()
        p.setPen(QPen(QColor(GOLD if self.hasFocus() or on else DIM), 1.5))
        track = QColor(FIELD)
        highlight = QColor(GOLD)
        track.setRgbF(*(a + (b-a) * mix for a, b in zip(track.getRgbF(), highlight.getRgbF())))
        p.setBrush(track)
        p.drawRoundedRect(QRectF(2, 5, 36, 20), 6, 6)
        if on:
            glyph(p, "check", FIELD, 5 + mix*14, 7, 16)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(SUB if enabled else DIM))
            p.drawRoundedRect(QRectF(5 + mix*14, 8, 14, 14), 3, 3)
        p.setPen(QColor(TEXT if enabled else DIM))
        p.drawText(self.rect().adjusted(46, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())


class About(MenuDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.folder = owner.index.parent
        self.repo, automatic = updates.preferences(self.folder)
        self.kind = updates.distribution()
        self.release = self.payload = None
        self.operation = ""
        self.timer = QTimer(self, interval=70)
        self.timer.timeout.connect(self.poll)
        self.setWindowTitle(f"关于 {APP_NAME}")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.resize(min(802, owner.width() - 28), min(618, owner.height() - 28))
        compact = self.height() < 536
        base = layout(self, gap=8 if compact else 12, margins=(16, 10 if compact else 15, 16, 15))
        top = self.caption_bar.content
        mark = QLabel()
        side = 47 if compact else 56
        mark.setFixedSize(side, side)
        mark.setPixmap(QPixmap(str(ASSETS / "mark.png")))
        mark.setScaledContents(True)
        top.addWidget(mark)
        top.addWidget(GameTitle(APP_NAME, 25 if compact else 30, GOLD))
        top.addStretch()
        version = panel()
        stamp = layout(version, horizontal=True, gap=10, margins=(12, 6, 12, 6))
        edition = {"exe": "独立版", "zip": "便携版", "source": "源码版"}[self.kind]
        stamp.addWidget(label(f"v{APP_VERSION}", 15, GOLD, 750, tabular=True))
        stamp.addWidget(label(f"Windows x64 · {edition}", 13, TEXT, 540))
        top.addWidget(version)
        self.dismiss = self.caption_bar.dismiss
        base.addWidget(self.caption_bar)

        body = panel()
        inset = 10 if compact else 16
        area = layout(body, gap=7 if compact else 11, margins=(inset, inset, inset, 6))
        self.tabs = QButtonGroup(self)
        nav = layout(horizontal=True, gap=7)
        for i, (name, icon) in enumerate((("版本更新", "refresh"), ("隐私与权限", "shield"),
                                          ("本地数据", "folder"), ("开源许可", "book"))):
            button = Button(name, icon, "scale", height=38 if compact else 42, size=15)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.tabs.addButton(button, i)
            nav.addWidget(button, 1)
        area.addLayout(nav)
        area.addWidget(rule())
        self.pages = PageStack(scroll(self.update_page(automatic)), scroll(self.privacy_page()),
                               scroll(self.data_page()), self.license_page())
        self.tabs.idClicked.connect(self.select)
        area.addWidget(self.pages, 1)
        area.addWidget(rule())
        footer = layout(horizontal=True, gap=8)
        footer.addWidget(label("长号冠军自动演奏工具  ·  非官方项目", 13, DIM))
        footer.addStretch()
        self.legal = Button("MIT  ·  使用 Qt（LGPL v3）", kind="link", height=30, size=13)
        self.legal.clicked.connect(lambda: self.select(3))
        footer.addWidget(self.legal)
        area.addLayout(footer)
        base.addWidget(body, 1)
        self.select(0)
        self.reset_result()

    def select(self, index):
        previous = self.pages.currentIndex()
        self.tabs.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        if self.isVisible() and index != previous:
            self.transition.reveal([self.pages], direction=1 if index > previous else -1)
        self.clear.setText("清除曲库缓存")
        self.data_status.clear()

    def update_page(self, automatic):
        page = QWidget()
        compact = self.height() < 536
        col = layout(page, gap=5 if compact else 13, margins=(0, 2, 4, 0))
        box = panel()
        box.setObjectName("scale")
        inset = 6 if compact else 12
        card = layout(box, gap=10, margins=(18, inset, 18, inset))
        head = layout(horizontal=True, gap=14)
        self.signal_icon = Icon("refresh", GOLD, 26)
        head.addWidget(self.signal_icon)
        words = layout(gap=5)
        self.headline = label("", 18, TEXT, 730, wrap=True)
        self.status = label("", 13, SUB, wrap=True)
        self.status.setMinimumWidth(1)
        words.addWidget(self.headline)
        words.addWidget(self.status)
        head.addLayout(words, 1)
        self.action = Button("检查更新", "refresh", "primary", height=42, width=154)
        self.action.clicked.connect(self.advance)
        head.addWidget(self.action)
        card.addLayout(head)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.progress.setStyleSheet(f"QProgressBar {{background: {EDGE}; border: none;}}"
                                    f"QProgressBar::chunk {{background: {GOLD};}}")
        self.progress.hide()
        card.addWidget(self.progress)
        self.notes = reader("新版发布说明")
        self.notes.setFixedHeight(52 if compact else 60)
        card.addWidget(self.notes)
        col.addWidget(box)
        source = layout(gap=5 if compact else 10, margins=(2, 1, 0, 0))
        source.addWidget(label("GitHub 更新来源", 17, GOLD, 720))
        row = layout(horizontal=True, gap=8)
        self.address = QLineEdit(self.repo)
        self.address.setFixedHeight(40)
        self.address.setMaxLength(200)
        self.address.setPlaceholderText("粘贴 GitHub 仓库链接，或输入 用户名/仓库名")
        self.address.setAccessibleName("GitHub 仓库链接")
        self.address.textChanged.connect(self.reset_result)
        self.address.returnPressed.connect(self.check)
        row.addWidget(self.address, 1)
        self.save = Button("保存来源", "check", height=40)
        self.save.clicked.connect(self.save_source)
        row.addWidget(self.save)
        self.forget = Button("", "clear", "ghost", height=40, tip="清除更新来源并关闭启动检查")
        self.forget.clicked.connect(self.forget_source)
        row.addWidget(self.forget)
        source.addLayout(row)
        source.addWidget(label("默认使用项目官方仓库。更改来源前请核对发布者身份，校验值只能验证文件完整性。", 13, DIM, wrap=True))
        source.addWidget(rule())
        self.auto = StartupSwitch("启动时检查新版本")
        self.auto.setFixedHeight(30)
        self.auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto.setFont(font(14, 530))
        self.auto.setChecked(automatic)
        self.auto.toggled.connect(self.change_auto)
        choices = layout(horizontal=True, gap=14)
        choices.addWidget(self.auto, 0)
        choices.addWidget(label("仅提示新版本，下载和重启均需确认。", 13, DIM), 1)
        source.addLayout(choices)
        col.addLayout(source)
        col.addStretch()
        links = layout(horizontal=True, gap=5)
        self.links = []
        for name, suffix in (("项目主页", ""), ("发布记录", "/releases"), ("问题反馈", "/issues")):
            btn = Button(name, "launch", "ghost", height=34, size=13)
            btn.clicked.connect(lambda checked=False, path=suffix: self.open_project(path))
            self.links.append(btn)
            links.addWidget(btn)
        links.addStretch()
        history = Button("本版变更", "log", "link", height=34, size=13)
        history.clicked.connect(self.history)
        links.addWidget(history)
        col.addLayout(links)
        return page

    def privacy_page(self):
        page = QWidget()
        col = layout(page, gap=9, margins=(4, 7, 12, 6))
        for n, section in enumerate(PRIVACY):
            if n:
                col.addWidget(rule())
            block(col, *section)
        col.addStretch()
        return page

    def data_page(self):
        page = QWidget()
        col = layout(page, gap=8 if self.height() < 536 else 14, margins=(4, 6, 12, 5))
        block(col, "folder", "本机数据目录", "这里保存曲库索引、吹奏配置、首次提示和更新偏好，也会记住手选目录和最近打开谱面的文件夹。"
              "路径不上传。Windows 应用沿用旧版数据目录，无需迁移。分享日志前请移除个人路径。")
        location = layout(horizontal=True, gap=14, margins=(37, 0, 0, 0))
        path = label(str(self.folder), 14, SUB, mono=True, wrap=True)
        path.setMinimumWidth(1)
        path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        location.addWidget(path, 1)
        open_folder = Button("打开数据目录", "folder", height=38)
        open_folder.clicked.connect(self.open_folder)
        location.addWidget(open_folder)
        col.addLayout(location)
        col.addWidget(rule())
        block(col, "library", "曲库缓存", "仅删除本机的 charts_index.json，不会删除歌曲、谱面或设置。下次启动自动重建。")
        self.clear = Button("清除曲库缓存", "clear", height=38)
        self.clear.clicked.connect(self.clear_cache)
        self.data_status = label("", 13, GOLD, wrap=True)
        removal = layout(horizontal=True, gap=14, margins=(37, 0, 0, 0))
        removal.addWidget(self.data_status, 1)
        removal.addWidget(self.clear)
        col.addLayout(removal)
        col.addStretch()
        return page

    def license_page(self):
        page = QWidget()
        col = layout(page, gap=12)
        paths = {v: k for k, v in NOTICES.items() if (ROOT / v).is_file()}
        self.notices = Combo("选择许可文本", paths, 410)
        self.terms = reader("许可原文")
        self.notices.currentIndexChanged.connect(self.read_license)
        self.read_license()
        top = layout(horizontal=True, gap=14)
        top.addWidget(label("许可原文", 17, TEXT, 610))
        top.addStretch()
        top.addWidget(self.notices)
        col.addLayout(top)
        document = panel()
        document.setObjectName("scale")
        layout(document, margins=(14, 12, 8, 12)).addWidget(self.terms)
        col.addWidget(document, 1)
        return page

    def read_license(self):
        try:
            self.terms.setPlainText((ROOT / self.notices.currentData()).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, TypeError):
            self.terms.setPlainText("许可文件缺失，请检查应用包是否完整。")

    def history(self):
        dialog = MenuDialog(self)
        dialog.setWindowTitle(f"{APP_NAME} · 变更记录")
        dialog.resize(self.width() - 36, self.height() - 40)
        text = reader("变更记录")
        try:
            text.setMarkdown((ROOT / "CHANGELOG.md").read_text(encoding="utf-8-sig"))
        except OSError:
            text.setPlainText("无法读取变更记录。")
        base = layout(dialog, gap=10, margins=(18, 11, 18, 18))
        top = dialog.caption_bar.content
        top.addWidget(GameTitle("变更记录", 26))
        top.addStretch()
        base.addWidget(dialog.caption_bar)
        paper = panel()
        layout(paper, margins=(18, 14, 12, 14)).addWidget(text)
        base.addWidget(paper, 1)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()

    def open_folder(self):
        try:
            self.folder.mkdir(exist_ok=True, parents=True)
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder))):
                return
        except OSError:
            pass
        self.data_status.setText("无法打开数据目录，请检查本机权限。")

    def clear_cache(self):
        if not self.idle():
            self.data_status.setText("请等当前任务结束后再清除。")
            return
        if self.clear.text() == "清除曲库缓存":
            self.clear.setText("确认清除")
            self.data_status.setText("再次点击确认。原始谱面和已选定的本局核对文件不受影响。")
            return
        self.clear.setText("清除曲库缓存")
        try:
            self.owner.index.unlink(missing_ok=True)
        except OSError:
            self.data_status.setText("无法清除索引，请检查文件权限。")
            return
        self.owner.catalog.reload()
        self.owner.refresh()
        self.data_status.setText("已清除。可在曲库重新扫描，也可等下次启动自动重建。")

    def idle(self):
        return not (self.owner.busy or self.owner.indexer.job or self.owner.index_pending
                    or self.owner.closing or self.operation)

    def open_project(self, suffix):
        if self.repo:
            QDesktopServices.openUrl(QUrl(f"https://github.com/{self.repo}{suffix}"))

    def report(self, title, message, color=SUB):
        self.signal_icon.name = {RED: "warning", MINT: "check", GOLD: "download"}.get(color, "refresh")
        self.signal_icon.color = GOLD if color == SUB else color
        self.signal_icon.update()
        self.headline.setText(title)
        self.status.setText(message)
        tint(self.status, color)

    def controls(self):
        running = bool(self.operation)
        saved = bool(self.repo and self.address.text().strip() == self.repo)
        self.address.setEnabled(not running)
        self.save.setText("保存来源" if self.address.text().strip() else "恢复官方")
        self.save.setEnabled(not running and not saved)
        self.forget.setEnabled(not running and bool(self.repo or self.address.text()))
        self.auto.setEnabled(not running and saved)
        for btn in self.links:
            btn.setVisible(saved)
            btn.setEnabled(saved)
        self.dismiss.setEnabled(self.operation != "install")
        self.action.setEnabled(self.operation != "install" and bool(self.address.text().strip()))
        if running:
            text, icon = ("正在更新", "clock") if self.operation == "install" else ("取消", "clear")
        elif self.payload:
            text, icon = "重启并更新", "refresh"
        elif self.release and self.release.available:
            text, icon = "下载更新", "download"
        else:
            text, icon = "检查更新", "refresh"
        self.action.setText(text)
        self.action.icon_name = icon
        self.action.update()

    def reset_result(self):
        self.payload = self.release = None
        self.notes.hide()
        self.progress.hide()
        self.owner.update_badge("")
        if not self.address.text().strip():
            self.report("尚未设置更新来源", "点「恢复官方」使用项目仓库，也可填写其他可信的公开仓库。")
        elif self.address.text().strip() != self.repo:
            self.report("确认更新来源", "请核对仓库所有者。检查更新时将保存此地址。")
        elif self.repo == updates.DEFAULT_REPO:
            self.report("检查新版本", "已选用官方仓库。只查询正式版本，不会自动安装。")
        else:
            self.report("检查新版本", "仅查询 GitHub Releases 的正式版本，不会自动安装。")
        self.controls()

    def save_source(self):
        try:
            name = updates.repository(self.address.text().strip() or updates.DEFAULT_REPO)
            automatic = name == self.repo and self.auto.isChecked()
            updates.save_preferences(self.folder, name, automatic)
        except updates.UpdateError as exc:
            self.report("链接无效", str(exc), RED)
            return False
        except (AutoplayError, OSError):
            self.report("保存失败", "请检查数据目录是否可写。", RED)
            return False
        self.repo = name
        self.address.setText(name)
        self.auto.setChecked(automatic)
        self.reset_result()
        return True

    def forget_source(self):
        try:
            updates.save_preferences(self.folder, "", False)
        except (AutoplayError, OSError):
            self.report("清除失败", "请检查数据目录权限。", RED)
            return
        self.repo = ""
        self.auto.setChecked(False)
        self.address.clear()
        self.reset_result()

    def change_auto(self, checked):
        if not self.repo:
            return
        try:
            updates.save_preferences(self.folder, self.repo, checked)
        except (AutoplayError, OSError):
            self.auto.blockSignals(True)
            self.auto.setChecked(not checked)
            self.auto.blockSignals(False)
            self.auto.slide.move_to(not checked)
            self.report("保存失败", "请检查数据目录是否可写。", RED)

    def start_task(self, operation, callback):
        self.operation = operation
        self.controls()
        events = self.events = queue.SimpleQueue()
        stop = self.stop = threading.Event()

        def work():
            try:
                result = callback(stop, lambda pct: events.put(("progress", pct)))
            except updates.UpdateError as exc:
                events.put(("error", str(exc)))
            except Exception:
                reason = ("无法替换或启动程序。请检查写入权限、剩余空间和应用目录中的备份。"
                          if operation == "install" else "无法连接 GitHub，请检查网络、系统证书或稍后重试。")
                events.put(("error", reason))
            else:
                events.put(("done", result))

        threading.Thread(target=work, daemon=operation != "install").start()
        self.timer.start()

    def poll(self):
        while True:
            try:
                event, result = self.events.get_nowait()
            except queue.Empty:
                return
            if event == "progress":
                self.progress.setValue(result)
                continue
            old = self.operation
            self.operation = ""
            self.timer.stop()
            self.progress.hide()
            if event == "error":
                self.report("更新未完成" if old != "check" else "检查失败", result, RED)
            elif old == "check":
                self.show_release(result)
            elif old == "download":
                self.payload = result
                action = ("新版将安装至相邻的新目录，保留当前便携版。" if self.kind == "zip" else
                          "重启会替换当前程序，并在旁边保留旧版备份。")
                self.report("已通过 SHA-256 校验", action, MINT)
            else:
                self.payload = None
                self.accept()
                self.owner.close()
                return
            self.controls()
            return

    def show_release(self, info):
        self.release = info
        if not info.newer:
            self.report("已是最新版本", f"当前 v{APP_VERSION}   ·   最新正式版 v{info.version}", MINT)
            return
        self.owner.update_badge(info.version)
        if info.available:
            detail = f"{info.repo}   ·   {info.size / 1048576:.1f} MB   ·   请确认发布者可信后再下载。"
        elif self.kind == "source":
            detail = "源码版请通过下方「发布记录」获取新版源码。"
        else:
            detail = "缺少对应安装包或校验值，无法应用内安装。请查看「发布记录」。"
        self.report(f"发现新版本   v{info.version}", detail, GOLD)
        self.notes.setPlainText(info.notes or "本次发布未填写版本说明。")
        self.notes.show()

    def check(self):
        if self.operation or self.owner.closing:
            return
        if self.address.text().strip() != self.repo and not self.save_source():
            return
        if not self.repo:
            return
        self.reset_result()
        self.report("正在检查版本", "正在连接 GitHub Releases…")
        repo, kind = self.repo, self.kind
        self.start_task("check", lambda stop, _: updates.latest(repo, kind, stop))

    def advance(self):
        if self.operation:
            self.cancel()
        elif self.payload:
            if not self.idle():
                self.report("请稍候", "请等演奏或曲库任务结束后再重启。", GOLD)
                return
            self.report("正在启动新版", "请勿关闭应用。")
            info, data = self.release, self.payload
            self.start_task("install", lambda *_: updates.install(info, data, Path(sys.executable)))
        elif self.release and self.release.available:
            self.report("正在下载更新", self.release.filename)
            self.progress.setValue(0)
            self.progress.show()
            info = self.release
            self.start_task("download", lambda stop, progress: updates.download(info, stop, progress))
        else:
            self.check()

    def cancel(self):
        if self.operation in ("check", "download"):
            self.stop.set()
            self.timer.stop()
            self.operation = ""
            self.reset_result()

    def reject(self):
        if self.operation != "install":
            self.cancel()
            super().reject()
