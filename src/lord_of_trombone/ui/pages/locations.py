"""Read-only view of discovery results. The owner handles all path changes and scans."""

from __future__ import annotations

from pathlib import PureWindowsPath

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QSizePolicy, QWidget

from lord_of_trombone.core.cli import APP_NAME
from lord_of_trombone.ui.pages.guide import MenuDialog
from lord_of_trombone.ui.theme.widgets import (
    BRASS,
    DIM,
    GOLD,
    MINT,
    RED,
    SUB,
    TEXT,
    Button,
    GameTitle,
    Icon,
    PageStack,
    font,
    label,
    layout,
    panel,
    rule,
    tint,
)

LOCATIONS = {
    "steam": ("Steam", "disc", "选择包含 steamapps 的 Steam 或游戏库目录。"),
    "game": ("长号冠军", "game", "选择包含 TromboneChamp.exe 的文件夹。"),
    "custom": ("自定义曲", "notes", "安装自定义曲后重新检测，或选择谱面目录。"),
    "workshop": ("创意工坊", "library", "订阅的曲目下载完成后，再重新检测。"),
}


class PathLabel(QLabel):
    """Preserve both the drive and the folder name when a path does not fit."""

    def __init__(self):
        super().__init__()
        self.value = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFont(font(14, 500))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def display(self, value, color=SUB):
        self.value = value
        self.setToolTip(value)
        self.setAccessibleName(value)
        tint(self, color)
        self.fit()

    def fit(self):
        self.setText(self.fontMetrics().elidedText(self.value, Qt.TextElideMode.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class LocationRow(QWidget):
    def __init__(self, key):
        super().__init__()
        self.title, icon, self.hint = LOCATIONS[key]
        self.optional = key in ("custom", "workshop")
        row = layout(self, horizontal=True, gap=12)
        row.addWidget(Icon(icon, GOLD, 25))
        words = layout(gap=3)
        words.addStretch()
        heading = layout(horizontal=True, gap=10)
        heading.addWidget(label(self.title, 18, TEXT, 795))
        self.status = label("", 13, MINT, 700)
        heading.addWidget(self.status)
        heading.addStretch()
        words.addLayout(heading)
        self.path = PathLabel()
        words.addWidget(self.path)
        words.addStretch()
        row.addLayout(words, 1)
        self.details = Button("", "eye", "ghost", height=34, size=13)
        self.reset = Button("恢复自动", kind="ghost", height=34, size=13)
        self.choose = Button("选择目录", "folder", height=40)
        self.choose.setAccessibleName(f"选择{self.title}目录")
        self.reset.setAccessibleName(f"{self.title}恢复自动检测")
        self.reset.setToolTip("取消手动指定的目录，保留原文件")
        row.addWidget(self.details)
        row.addWidget(self.reset)
        row.addWidget(self.choose)

    def display(self, paths, override, busy):
        self.locations = [str(path) for path in paths]
        self.override = str(override) if override else ""
        self.unconfirmed = bool(override) and not any(
            PureWindowsPath(override) == PureWindowsPath(path) for path in paths
        )
        self.checking = busy and self.unconfirmed
        if self.checking:
            status, color = "正在核对", DIM
        elif self.unconfirmed:
            status = "暂用自动目录" if paths else "手动目录不可用"
            color = BRASS
        elif paths:
            status, color = ("手动指定", GOLD) if override else ("自动识别", MINT)
        elif busy:
            status, color = "检测中", DIM
        else:
            status, color = ("未发现目录", DIM) if self.optional else ("未找到", BRASS)
        self.status.setText(status)
        self.status.setToolTip("手动目录不可用，暂时使用自动识别的目录。" if self.unconfirmed and paths and not busy else "")
        tint(self.status, color)
        fallback = "正在查找目录…" if busy else self.hint
        current = self.locations[0] if paths and not self.checking else self.override
        self.path.display(current or fallback, SUB if current else DIM)
        count = len(paths)
        self.details.setText(f"{count} 个目录" if count > 1 else "")
        self.details.setToolTip(f"查看{self.title}完整路径")
        self.details.setAccessibleName(self.details.toolTip())
        self.details.setVisible(bool(paths or override))
        self.reset.setVisible(bool(override))
        self.reset.setEnabled(not busy)
        self.choose.setEnabled(not busy)

    def full_paths(self):
        blocks = []
        if self.unconfirmed:
            title = "正在核对手动目录" if self.checking else "手动指定的目录暂不可用"
            blocks.append(f"{title}\n{self.override}")
        for path in self.locations:
            manual = self.override and PureWindowsPath(self.override) == PureWindowsPath(path)
            blocks.append(("手动指定" if manual else "自动识别") + "\n" + path)
        return "\n\n".join(blocks)


class Locations(MenuDialog):
    choose_requested = Signal(str)
    reset_requested = Signal(str)
    rescan_requested = Signal()

    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle(f"本机环境 · {APP_NAME}")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(630, 392)
        self.resize(min(862, owner.width() - 32), min(516, owner.height() - 28))
        base = layout(self, gap=10, margins=(16, 10, 16, 16))
        self.caption_bar.content.addWidget(GameTitle("本机环境", 28))
        self.caption_bar.content.addStretch()
        base.addWidget(self.caption_bar)
        body = panel()
        base.addWidget(body, 1)
        inner = layout(body, gap=8, margins=(20, 8, 20, 14))
        overview = QWidget()
        grid = layout(overview)
        self.rows = {}
        for key in LOCATIONS:
            if self.rows:
                grid.addWidget(rule())
            row = self.rows[key] = LocationRow(key)
            row.choose.clicked.connect(lambda checked=False, k=key: self.choose_requested.emit(k))
            row.reset.clicked.connect(lambda checked=False, k=key: self.reset_requested.emit(k))
            row.details.clicked.connect(lambda checked=False, k=key: self.show_paths(k))
            grid.addWidget(row, 1)
        full = QWidget()
        view = layout(full, gap=10)
        head = layout(horizontal=True, gap=12)
        self.back = Button("", "back", height=40, tip="返回本机环境   Esc")
        self.back.clicked.connect(self.show_overview)
        head.addWidget(self.back)
        self.title = GameTitle("", 21)
        head.addWidget(self.title)
        head.addStretch()
        view.addLayout(head)
        self.reader = QPlainTextEdit()
        self.reader.setReadOnly(True)
        self.reader.setFont(font(15))
        self.reader.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        view.addWidget(self.reader, 1)
        self.pages = PageStack(overview, full)
        self.current = None
        inner.addWidget(self.pages, 1)
        inner.addWidget(rule())
        footer = layout(horizontal=True, gap=12)
        self.message = label("", 14, SUB, 550, wrap=True)
        self.message.setMinimumWidth(1)
        footer.addWidget(self.message, 1)
        self.rescan = Button("重新检测", "refresh", "primary", height=44, width=146, size=15)
        self.rescan.clicked.connect(self.rescan_requested.emit)
        footer.addWidget(self.rescan)
        inner.addLayout(footer)
        self.display({}, {}, True)

    def display(self, paths: dict[str, list[str]], overrides: dict[str, str], busy: bool,
                message: str = "", error: bool = False):
        for key, row in self.rows.items():
            row.display(paths.get(key, []), overrides.get(key), busy)
        self.message.setText(message or ("正在检测本机目录…" if busy else "启动时自动检测，路径有误时可手动选择。"))
        tint(self.message, RED if error else SUB)
        self.rescan.setEnabled(not busy)
        if self.current:
            self.show_paths(self.current)

    def show_paths(self, key):
        row = self.rows[key]
        text = row.full_paths()
        if not text:
            self.show_overview()
            return
        self.title.setText(row.title)
        self.reader.setAccessibleName(f"{row.title}完整路径")
        if self.reader.toPlainText() != text:
            self.reader.setPlainText(text)
        if self.current != key:
            self.current = key
            self.pages.setCurrentIndex(1)
            if self.isVisible():
                self.transition.reveal([self.pages], direction=1)
            self.reader.setFocus()

    def show_overview(self):
        self.pages.setCurrentIndex(0)
        if self.current:
            row = self.rows[self.current]
            self.current = None
            if self.isVisible():
                self.transition.reveal([self.pages], direction=-1)
            (row.details if row.details.isVisible() else row.choose).setFocus()

    def keyPressEvent(self, event):
        if self.current and event.key() == Qt.Key.Key_Escape:
            self.show_overview()
            event.accept()
            return
        super().keyPressEvent(event)
