"""Diagnostics and a local, read-only view of the same guide we ship in the archive."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QPlainTextEdit,
    QSizePolicy,
    QTextBrowser,
    QWidget,
)

from lord_of_trombone.core.cli import APP_NAME, APP_VERSION
from lord_of_trombone.platform.live import BUILD_NAME
from lord_of_trombone.resources import ROOT
from lord_of_trombone.ui.components.frame import FrameDialog
from lord_of_trombone.ui.components.motion import DialogTransition
from lord_of_trombone.ui.theme.art import backdrop, draw_burst
from lord_of_trombone.ui.theme.widgets import (
    CENTER,
    DIM,
    GOLD,
    MINT,
    RED,
    SUB,
    TEXT,
    Button,
    Combo,
    GameTitle,
    Icon,
    font,
    glyph,
    label,
    layout,
    panel,
    rule,
    tint,
)

BINDINGS = {"space": "空格", "mouse_left": "鼠标左键", "mouse_right": "鼠标右键"}
GUIDE = ROOT / "docs" / "guides" / "弹窗应用操作指南.md"


class StarRule(QWidget):
    """The four-point divider used between menu groups."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(14)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c = self.width() // 2
            p.setPen(QPen(QColor(GOLD), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(2, 7, c - 12, 7)
            p.drawLine(c + 12, 7, self.width() - 2, 7)
            p.translate(c, 7)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(GOLD))
            star = QPainterPath(QPointF(0, -7))
            for x, y in ((7, 0), (0, 7), (-7, 0), (0, -7)):
                star.quadTo(0, 0, x, y)
            p.drawPath(star)


class LogView(QPlainTextEdit):
    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.document().isEmpty():
            return
        area = self.viewport()
        x, y = area.width() // 2, area.height() // 2
        with QPainter(area) as p:
            if area.height() >= 162:
                glyph(p, "terminal", GOLD, x - 23, y - 61, 46)
                y += 30
            if area.height() >= 82:
                p.setFont(font(18, 720))
                p.setPen(QColor(TEXT))
                p.drawText(QRect(0, y - 29, area.width(), 28), CENTER, "暂无运行记录")
                y += 17
            p.setFont(font(14))
            p.setPen(QColor(DIM))
            p.drawText(QRect(0, y - 12, area.width(), 24), CENTER, self.accessibleDescription())

    def sizeHint(self):
        return QSize(250, 82)


class ToolsPage(QWidget):
    def __init__(self, saved: str | None):
        super().__init__()
        col = layout(self, gap=12)
        top = layout(horizontal=True)
        top.addWidget(GameTitle("工具"))
        top.addStretch()
        self.locations = Button("本机环境", "folder", "secondary", height=44, tip="查看或更改游戏与曲库位置")
        top.addWidget(self.locations)
        top.addSpacing(12)
        input_box = panel()
        binding = layout(input_box, horizontal=True, gap=10, margins=(14, 4, 5, 4))
        binding.addWidget(Icon("key", GOLD, 21))
        binding.addWidget(label("本次吹奏键", 15, TEXT, 680))
        default = f"默认 · {BINDINGS[saved]}" if saved else "配置无效"
        self.mode = Combo("本次吹奏键", {None: default, **BINDINGS}, width=176)
        self.mode.setToolTip("本次运行有效，关闭后恢复默认配置。")
        binding.addWidget(self.mode)
        top.addWidget(input_box)
        col.addLayout(top)

        body = layout(horizontal=True, gap=16)
        checks = panel()
        checks.setMinimumWidth(270)
        checks.setMaximumWidth(390)
        left = layout(checks, margins=(18, 8, 18, 8), gap=4)
        self.sections = []
        self.doctor = Button("检查游戏", "shield", "primary", height=44, size=16)
        self.tests = Button("运行自检", "check", height=44, size=16)
        for icon, title, info, summary, action in (
            ("game", "游戏兼容性", f"核对 {BUILD_NAME} 与读取权限。\n只读检查，不会发送按键。",
             "只读核对版本和权限，不发按键。", self.doctor),
            ("terminal", "离线自检", "用内置样例检查谱面和演奏逻辑。\n无需启动游戏。",
             "用内置样例检查，无需启动游戏。", self.tests),
        ):
            if action is self.tests:
                left.addWidget(StarRule())
            group = layout(gap=6)
            group.addStretch()
            head = layout(horizontal=True, gap=10)
            head.addWidget(Icon(icon, GOLD, 24))
            head.addWidget(GameTitle(title, 20))
            head.addStretch()
            group.addLayout(head)
            description = label(info, 14, SUB, 490)
            action.setAccessibleDescription(info)
            group.addWidget(description)
            self.sections.append((group, action, description, info, summary))
            action.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            group.addWidget(action)
            group.addStretch()
            left.addLayout(group, 1)
        body.addWidget(checks, 1)

        log_frame = panel()
        frame = layout(log_frame, margins=(14, 6, 14, 8))
        toolbar = layout(horizontal=True, gap=5)
        toolbar.addWidget(Icon("log", GOLD, 22))
        toolbar.addWidget(GameTitle("运行日志", 19))
        toolbar.addStretch()
        self.copy = Button("复制", "copy", "ghost", height=34, size=14, tip="复制选中内容，未选择时复制全部日志")
        self.clear = Button("清空", "clear", "ghost", height=34, size=14)
        toolbar.addWidget(self.copy)
        toolbar.addWidget(self.clear)
        frame.addLayout(toolbar)
        frame.addWidget(rule())
        self.run_id = 0
        self.logs = LogView()
        self.logs.setReadOnly(True)
        self.logs.setAccessibleName("本次运行日志")
        self.logs.setMaximumBlockCount(600)
        self.logs.setFont(font(14, mono=True))
        self.logs.setAccessibleDescription("演奏进度和检查结果会显示在这里。")
        self.logs.setMinimumHeight(50)
        content = layout(margins=(0, 8, 0, 8))
        content.addWidget(self.logs)
        frame.addLayout(content, 1)
        frame.addWidget(rule())
        footer = layout(horizontal=True, gap=8, margins=(3, 7, 0, 0))
        footer.addWidget(Icon("info", DIM, 16))
        footer.addWidget(label("关窗后自动清空", 13, DIM, 500))
        footer.addStretch()
        self.status = label("", 13, DIM, 580)
        footer.addWidget(self.status)
        frame.addLayout(footer)
        body.addWidget(log_frame, 2)
        col.addLayout(body, 1)
        self.logs.textChanged.connect(self.log_changed)
        self.clear.clicked.connect(self.clear_log)
        self.copy.clicked.connect(self.copy_log)
        self.log_changed()

    def resizeEvent(self, event):
        tall = self.height() >= 460
        short = self.height() < 366
        for group, button, description, info, summary in self.sections:
            group.setSpacing(15 if tall else 5)
            button.setFixedHeight(54 if tall else 40)
            description.setText(summary if short else info)
            description.setToolTip(info if short else "")

    def copy_log(self):
        if self.logs.textCursor().hasSelection():
            self.logs.copy()
            self.set_status("已复制选中内容")
        else:
            QApplication.clipboard().setText(self.logs.toPlainText())
            self.set_status("已复制全部日志")

    def log_changed(self):
        has_text = not self.logs.document().isEmpty()
        self.copy.setEnabled(has_text)
        self.clear.setEnabled(has_text)

    def clear_log(self):
        self.logs.clear()
        self.set_status("")

    def set_status(self, text, error=False):
        self.status.setText(text)
        tint(self.status, RED if error else MINT)

    def append(self, text):
        stamp = datetime.now().strftime("%H:%M:%S")
        self.logs.appendPlainText(f"{stamp}   {text}")
        # Keep text, selection and per-run block identifiers intact for log navigation.
        cursor = QTextCursor(self.logs.document().findBlockByNumber(
            self.logs.blockCount() - text.count("\n") - 1))
        if not cursor.isNull() and cursor.block().text().startswith(stamp):
            cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, len(stamp))
            ink = QTextCharFormat()
            ink.setForeground(QColor(MINT if text.startswith("曲内 ") else DIM))
            cursor.mergeCharFormat(ink)
        if text.startswith(("曲内 ", "有效首音前已有游戏判定")):
            self.logs.document().lastBlock().setUserState(self.run_id)

    def show_judgments(self):
        self.logs.setFocus()
        block = self.logs.document().begin()
        while block.isValid() and block.userState() != self.run_id:
            block = block.next()
        if block.isValid():
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            self.logs.setTextCursor(cursor)
            self.logs.centerCursor()
        else:
            self.logs.moveCursor(QTextCursor.MoveOperation.End)
            self.set_status("当前日志中没有保留该次判定时间")


def chapters(path: Path) -> list[tuple[str, str]]:
    try:
        data = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        data = ""
    sections = re.split(r"(?m)^## +", data)[1:]
    result = []
    for section in sections:
        title, _, body = section.partition("\n")
        # Navigation belongs to the reader. A guide cannot open local or remote URLs.
        body = re.sub(r"!?\[([^\]]*)\]\([^)]+\)", r"\1", body)
        result.append((title.strip(), body.strip()))
    return result or [("使用指南", "无法读取面板指南。请检查项目是否完整解压。")]


class MenuDialog(FrameDialog):
    """Share the menu artwork across the guide, release notes and about pages."""

    def __init__(self, parent):
        super().__init__(parent)
        self._scene_key = None
        self.transition = DialogTransition(self)

    def showEvent(self, event):
        super().showEvent(event)
        panels = [c for c in self.children() if isinstance(c, QFrame) and not c.isWindow()]
        self.transition.reveal(panels)

    def hideEvent(self, event):
        self.transition.finish()
        super().hideEvent(event)

    def resizeEvent(self, event):
        self.transition.finish()
        super().resizeEvent(event)

    def paintEvent(self, event):
        key = self.size(), self.devicePixelRatioF()
        if key != self._scene_key:
            self._scene = backdrop(*key)
            with QPainter(self._scene) as p:
                draw_burst(p, self.width(), self.height(), 0.)
            self._scene_key = key
        with QPainter(self) as p:
            p.drawPixmap(0, 0, self._scene)


class Guide(MenuDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(f"使用指南 · {APP_NAME} v{APP_VERSION}")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.resize(min(parent.width() - 40, 906), min(parent.height() - 40, 622))
        self.sections = chapters(GUIDE)
        base = layout(self, gap=10, margins=(18, 11, 18, 18))
        top = self.caption_bar.content
        top.addWidget(GameTitle("使用指南", 28))
        top.addStretch()
        base.addWidget(self.caption_bar)
        body = layout(horizontal=True, gap=14)
        sidebar = panel()
        nav = layout(sidebar, gap=5, margins=(8, 10, 8, 10))
        self.group = QButtonGroup(self)
        icons = {"第一次使用": "disc", "演奏与重试": "wave", "本局表现": "medal", "曲库与预览": "library",
                 "工具与排查": "sliders", "关于与更新": "download", "键盘操作": "terminal"}
        for i, (title, _) in enumerate(self.sections):
            b = Button(title, icons.get(title, "book"), "scale", width=144, height=41, size=15)
            self.group.addButton(b, i)
            nav.addWidget(b)
        nav.addStretch()
        body.addWidget(sidebar)
        paper = panel()
        content = layout(paper, gap=8, margins=(17, 10, 14, 15))
        index = layout(horizontal=True)
        self.heading = GameTitle("", 22)
        index.addWidget(self.heading)
        index.addStretch()
        self.counter = label("", 14, GOLD, 720, tabular=True, tracking=1)
        index.addWidget(self.counter)
        content.addLayout(index)
        content.addWidget(StarRule())
        self.reader = QTextBrowser()
        self.reader.setFont(font(15))
        self.reader.setOpenExternalLinks(False)
        self.reader.setOpenLinks(False)
        self.reader.document().setDocumentMargin(0)
        content.addWidget(self.reader, 1)
        body.addWidget(paper, 1)
        base.addLayout(body, 1)
        self.group.idClicked.connect(self.show_chapter)
        self.chapter_index = 0
        self.show_chapter(0)

    def show_chapter(self, index):
        self.group.button(index).setChecked(True)
        title, text = self.sections[index]
        self.heading.setText(title)
        self.counter.setText(f"{index + 1:02d}  /  {len(self.sections):02d}")
        self.reader.setAccessibleName(title)
        self.reader.setMarkdown(text)
        doc = self.reader.document()
        doc.setIndentWidth(24)
        block = doc.begin()
        while block.isValid():
            cursor = QTextCursor(block)
            style = block.blockFormat()
            heading = style.headingLevel() > 0
            style.setRightMargin(12)
            style.setTopMargin(12 if heading and block.blockNumber() else 0)
            style.setBottomMargin(7 if heading or block.textList() else 10)
            style.setLineHeight(132, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            cursor.setBlockFormat(style)
            ink = QTextCharFormat()
            ink.setForeground(QColor(GOLD if heading else SUB))
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(ink)
            block = block.next()
        self.reader.verticalScrollBar().setValue(0)
        if self.isVisible() and index != self.chapter_index:
            self.transition.reveal([self.reader], direction=1 if index > self.chapter_index else -1)
        self.chapter_index = index
