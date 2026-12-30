"""Browse the generated index without changing what is selected in the game."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHeaderView,
    QLineEdit,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QWidget,
)

from lord_of_trombone.core import cli as helper
from lord_of_trombone.resources import ROOT
from lord_of_trombone.ui.pages.preview import ChartPreview
from lord_of_trombone.ui.theme.art import sleeve
from lord_of_trombone.ui.theme.widgets import (
    DIM,
    EDGE,
    FIELD,
    GOLD,
    LEFT,
    MINT,
    RED,
    RIGHT,
    SUB,
    SURFACE,
    TEXT,
    Button,
    Combo,
    GameTitle,
    Icon,
    PageStack,
    font,
    glyph,
    label,
    layout,
    panel,
    rule,
    symbol,
    tint,
)

FORMATS = {".tmb", ".json", ".mid", ".midi", ".csv"}
SOURCES = {"custom_collection": "游戏曲集", "custom": "自定义", "workshop": "创意工坊", "manual": "其他目录"}
EXAMPLE = ROOT / "examples" / "simple_scale.tmb"
DESC = Qt.SortOrder.DescendingOrder


def _title(entry):
    return str(entry.get("title") or "未命名").replace("\n", " ").strip()


def entry_info(entry):
    """Identify duplicate versions without exposing an absolute path."""
    parts = [f"#{entry['id']}", SOURCES.get(entry.get("source"), "本地")]
    folders = Path(entry["path"]).parts
    if entry.get("source") == "workshop" and helper.TROMBONE_CHAMP_APP_ID in folders:
        at = folders.index(helper.TROMBONE_CHAMP_APP_ID) + 1
        if at < len(folders) and folders[at].isdecimal():
            parts[-1] += " " + folders[at]
    ref = entry.get("track_ref")
    if ref:
        parts.append(ref)
    return "   ·   ".join(parts)


def _path_key(entry):
    return os.path.normcase(entry["path"]) if entry else None


class ChartModel(QAbstractTableModel):
    HEADERS = ("编号", "曲名", "作者", "来源", "音符", "时长")
    KEYS = ("id", "title", "artist", "source", "notes", "duration_s")

    def __init__(self):
        super().__init__()
        self.entries = []
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self.HEADERS[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return int(RIGHT if section > 3 else LEFT)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        item = self.rows[index.row()]
        if role == Qt.ItemDataRole.ToolTipRole:
            if not item.get("supported", True):
                return "此谱面无法读取，请检查文件或重新扫描。"
            return _title(item) + "\n" + entry_info(item)
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return None
        source = SOURCES.get(item.get("source"), "本地")
        if not item.get("supported", True):
            source = "无法预览"
        return (
            str(item["id"]), _title(item), str(item.get("artist") or "—"), source,
            f"{int(item['notes']):,}" if item.get("notes") else "—",
            helper.format_seconds(float(item["duration_s"])) if item.get("duration_s") else "—",
        )[index.column()]

    def query(self, query, source, status, column, direction):
        matches = [entry for entry in self.entries
                   if (source is None or entry.get("source") == source)
                   and (status is None or bool(entry.get("supported", True)) == status)]
        needle = helper.normalize_search_text(query)
        if needle:
            ids = [e for e in matches if str(e["id"]) == needle]
            matches = ids or helper.find_chart_matches(needle, matches, include_path=False)
        key = self.KEYS[column]

        def value(row):
            raw = row.get(key)
            if key in ("id", "notes", "duration_s"):
                return float(raw or 0)
            if key == "source":
                return SOURCES.get(raw, "本地")
            return helper.normalize_search_text(raw)

        self.beginResetModel()
        self.rows = sorted(matches, key=value, reverse=direction == DESC)
        self.endResetModel()


class TrackList(QTableView):
    """Show complete rows on first open without affecting manual column sizing."""

    def sizeHint(self):
        # The wrapping status line makes Qt use the table's preferred height
        # for the whole page. Let the list itself scroll below three rows.
        size = super().sizeHint()
        size.setHeight(self.horizontalHeader().height() + 2 * 44)
        return size

    def resizeEvent(self, event):
        super().resizeEvent(event)
        height = self.viewport().height()
        target = 48 if height < 240 else 56
        visible = max(1, min(height // 44, round(height / target)))
        self.verticalHeader().setDefaultSectionSize(max(44, height // visible))


class TrackHeader(QHeaderView):
    """Reserve room for the sort arrow on either side of a heading."""

    def paintSection(self, p, rect, section):
        p.save()
        p.setClipRect(rect)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.sortIndicatorSection() == section
        ink = GOLD if active else DIM
        p.fillRect(rect, QColor(SURFACE))
        p.setPen(QColor(ink))
        p.setFont(self.font())
        caption = self.model().headerData(section, self.orientation())
        box = rect.adjusted(12, 0, -14, 0)
        p.drawText(box, RIGHT if section > 3 else LEFT, caption)
        if active:
            width = p.fontMetrics().horizontalAdvance(caption)
            x = box.right() - width - 9 if section > 3 else box.left() + width + 9
            p.translate(x, rect.center().y() + 1)
            if self.sortIndicatorOrder() == DESC:
                p.rotate(180)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(GOLD))
            p.drawPolygon(QPolygonF([QPointF(-4, 2), QPointF(0, -3), QPointF(4, 2)]))
        p.restore()


class RowStyle(QStyledItemDelegate):
    """Paint one continuous selection frame across the independent table cells."""

    def paint(self, p: QPainter, option, index):
        r = option.rect
        col = index.column()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        p.save()
        p.setClipRect(r, Qt.ClipOperation.IntersectClip)
        p.fillRect(r, QColor(SURFACE))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        table = option.widget
        outer = QRectF(table.columnViewportPosition(0), r.y(), table.horizontalHeader().length(), r.height())
        outer.adjust(1.5, 3, -1.5, -3)
        p.setBrush(QColor("#102A2B" if hovered else FIELD))
        p.setPen(QPen(QColor(GOLD if selected else RED if hovered else EDGE), 3 if selected else 1.5))
        p.drawRoundedRect(outer, 10, 10)
        ink = TEXT if col == 1 else DIM if col == 0 else SUB
        value = index.data()
        box = r.adjusted(12, 0, -14, 0)
        item = index.model().rows[index.row()]
        if col == 0:
            if selected:
                glyph(p, "play", GOLD, box.left() - 4, r.center().y() - 8, 17)
            box.adjust(19, 0, 0, 0)
        if col == 1 and box.width() >= 95:
            size = min(38, r.height() - 16)
            ref = f"{item.get('track_ref') or ''}/{value}"
            p.drawPixmap(box.x(), r.y() + (r.height() - size) // 2,
                         sleeve(ref, size, p.device().devicePixelRatioF()))
            box.adjust(size + 12, 0, 0, 0)
        if col == 3:
            icon, accent = {
                "workshop": ("library", "#6AD7FF"), "custom_collection": ("game", "#F9BC63"),
                "custom": ("disc", MINT),
            }.get(item.get("source"), ("folder", DIM))
            if value == "无法预览":
                icon, accent, ink = "warning", RED, RED
            if box.width() >= 78:
                glyph(p, icon, accent, box.x(), r.y() + (r.height() - 16) / 2, 16)
                box.adjust(22, 0, 0, 0)
        elif selected and col in (0, 1):
            ink = GOLD
        p.setPen(QColor(ink))
        p.setFont(font(17 if col == 1 else 13 if col in (0, 3) else 14,
                       720 if col == 1 else 560, tabular=col in (0, 4, 5)))
        text = p.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, max(0, box.width()))
        p.drawText(box, RIGHT if col > 3 else LEFT, text)
        p.restore()


SCAN_NOTICES = {
    "missing": ("未找到游戏安装位置", "请在「工具 → 本机环境」中检查游戏位置。"),
    "empty": ("尚未发现自定义曲目", "安装自定义曲或订阅工坊曲目后，重新扫描。"),
    "offline": ("曲目目录不可用", "请检查游戏目录与磁盘连接，再重新扫描。"),
    "unsupported": ("暂时没有可预览的曲目", "请检查谱面格式，或打开其他本地谱面。"),
    "failed": ("曲库更新失败", "请检查磁盘连接和目录权限，再重新扫描。"),
    "denied": ("无法创建曲库目录", "请检查本机账户的写入权限，再重新扫描。"),
    "cancelled": ("扫描已取消", "随时可以重新扫描，或打开本地谱面。"),
}


class Catalog(QWidget):
    scan_requested = Signal()
    locations_requested = Signal()
    file_opened = Signal(object)
    preview_state = Signal(bool)
    check_requested = Signal(object, str)

    def __init__(self, index_path: Path):
        super().__init__()
        self.index_path = index_path
        self.open_directory = lambda: str(Path.home())
        self.model = ChartModel()
        self.setAcceptDrops(True)
        self.kept_index = False
        self.scanning = False
        self.background = False
        self.index_error = ""
        self.scan_status = ""
        self.list_page = QWidget()
        self.preview = ChartPreview()
        self.pages = PageStack(self.list_page, self.preview)
        layout(self).addWidget(self.pages)
        self.preview.back.clicked.connect(self.back)
        self.preview_path = None
        self.preview.check.clicked.connect(self.request_check)
        base = layout(self.list_page, gap=16)
        top = layout(horizontal=True, gap=10)
        top.addWidget(GameTitle("曲库"))
        top.addSpacing(4)
        self.count = label("", 15, GOLD, 750, tabular=True)
        self.count.setStyleSheet(f"background: {FIELD}; padding: 3px 11px; border-radius: 8px")
        top.addWidget(self.count, alignment=Qt.AlignmentFlag.AlignVCenter)
        top.addStretch()
        self.example = Button("查看示例", "eye")
        self.open = Button("打开谱面", "folder", tip="打开 TMB、JSON、MIDI 或 CSV 谱面   Ctrl+O")
        self.scan = Button("扫描曲库", "refresh", tip="扫描游戏安装目录与创意工坊，更新本地索引。")
        top.addWidget(self.example)
        top.addWidget(self.open)
        top.addWidget(self.scan)
        base.addLayout(top)
        body = panel()
        base.addWidget(body, 1)
        self.body = layout(body, gap=10, margins=(16, 14, 16, 12))
        self.filters = QWidget()
        filters = layout(self.filters, horizontal=True, gap=12)
        self.search = QLineEdit()
        self.search.setAccessibleName("搜索曲库")
        self.search.setPlaceholderText("搜索曲名、作者或编号")
        self.search.setToolTip("搜索曲名、作者、曲目标识或编号。按 ↓ 进入列表，回车预览。")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(42)
        self.search.addAction(symbol("search", DIM), QLineEdit.ActionPosition.LeadingPosition)
        self.source = Combo("曲目来源", {None: "全部来源", **SOURCES}, 134)
        self.support = Combo("格式筛选", {None: "全部状态", True: "可预览", False: "无法预览"}, 124)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.source)
        filters.addWidget(self.support)
        self.body.addWidget(self.filters)
        self.center = PageStack()
        self.table = TrackList()
        self.table.setHorizontalHeader(TrackHeader(Qt.Orientation.Horizontal, self.table))
        self.table.setModel(self.model)
        self.table.setItemDelegate(RowStyle(self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setShowGrid(False)
        self.table.setMouseTracking(True)
        self.table.setStyleSheet(f"QHeaderView {{ background: {SURFACE}; }}")
        self.table.setAccessibleName("谱面列表，回车预览")
        self.table.verticalHeader().hide()
        head = self.table.horizontalHeader()
        head.setSectionsClickable(True)
        head.setCursor(Qt.CursorShape.PointingHandCursor)
        head.setDefaultAlignment(LEFT)
        head.setSortIndicatorShown(True)
        head.setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        head.setFixedHeight(32)
        head.setMinimumSectionSize(70)
        head.setFont(font(13, 640))
        head.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.column_mode = None
        self.center.addWidget(self.table)
        self.empty = QWidget()
        prompt = layout(self.empty, gap=10)
        prompt.addStretch(2)
        self.empty_mark = Icon("notes", GOLD, 48)
        prompt.addWidget(self.empty_mark, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.empty_title = label("", 24, TEXT, 750)
        self.empty_text = label("", 14, SUB)
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_action = Button("扫描曲库", "refresh", "primary", width=144, height=44)
        for widget in (self.empty_title, self.empty_text, self.empty_action):
            if widget is self.empty_action:
                prompt.addSpacing(4)
            prompt.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
        prompt.addStretch(3)
        self.center.addWidget(self.empty)
        self.body.addWidget(self.center, 1)
        self.body.addWidget(rule())
        bottom = layout(horizontal=True, gap=10)
        self.selection_icon = Icon("notes", GOLD, 20)
        bottom.addWidget(self.selection_icon)
        self.selection_title = label("", 16, TEXT, 650)
        self.search.installEventFilter(self)
        self.selection_title.installEventFilter(self)
        self.selection_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bottom.addWidget(self.selection_title, 1)
        self.message = label("", 13, SUB, wrap=True)
        self.view = Button("预览谱面", "chart", "primary", height=42, width=136)
        bottom.addWidget(self.message)
        bottom.addWidget(self.view)
        self.body.addLayout(bottom)
        self.table.selectionModel().currentRowChanged.connect(self.selection)
        head.sortIndicatorChanged.connect(self.filter)
        self.table.activated.connect(self.open_current)
        self.search.returnPressed.connect(self.open_current)
        self.search.textChanged.connect(self.filter)
        self.source.currentIndexChanged.connect(self.filter)
        self.support.currentIndexChanged.connect(self.filter)
        self.example.clicked.connect(self.open_sample)
        self.scan.clicked.connect(self.scan_requested)
        self.view.clicked.connect(self.open_current)
        self.open.clicked.connect(self.choose)
        self.empty_action.clicked.connect(self.empty_clicked)
        self.reload()

    def eventFilter(self, watched, event):
        if (watched is self.search and event.type() == QEvent.Type.KeyPress
                and event.key() == Qt.Key.Key_Down and self.model.rows):
            self.table.setFocus()
            return True
        if watched is self.selection_title and event.type() == QEvent.Type.Resize:
            self.fit_selection()
        return super().eventFilter(watched, event)

    def fit_selection(self):
        field = self.selection_title
        field.setText(field.fontMetrics().elidedText(field.accessibleName(), Qt.TextElideMode.ElideRight,
                                                     max(0, field.width() - 3)))

    @property
    def in_preview(self):
        return self.pages.currentWidget() is self.preview

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Keep manual column adjustments while resizing within the same breakpoint.
        mode = 0 if self.width() < 850 else 1 if self.width() < 1250 else 2
        if mode != self.column_mode:
            self.column_mode = mode
            widths = ((78, 100, 108, 76, 78), (80, 158, 132, 90, 94), (88, 228, 150, 106, 120))
            for column, width in zip((0, 2, 3, 4, 5), widths[mode]):
                self.table.setColumnWidth(column, width)
        small = self.height() < 470
        self.list_page.layout().setSpacing(8 if small else 16)
        self.body.setSpacing(4 if small else 10)
        self.body.setContentsMargins(*((10, 8, 10, 6) if small else (16, 14, 16, 12)))
        self.empty_mark.setVisible(not small)

    def selected(self):
        i = self.table.currentIndex().row()
        return self.model.rows[i] if 0 <= i < len(self.model.rows) else None

    def reload(self):
        self.index_error = ""
        self.scan_status = ""
        try:
            entries = helper.read_chart_index(self.index_path) if self.index_path.exists() else []
            for item in entries:
                if item.get("source") in ("selected_custom", "selected_workshop"):
                    item["source"] = item["source"].removeprefix("selected_")
            if entries and entries == self.model.entries:
                return
            self.model.entries = entries
        except (helper.AutoplayError, OSError):
            self.model.entries = []
            self.index_error = "索引无法读取，请重新扫描。"
        self.filter()

    def filter(self):
        old_key = _path_key(self.selected())
        head = self.table.horizontalHeader()
        self.model.query(self.search.text(), self.source.currentData(), self.support.currentData(),
                         head.sortIndicatorSection(), head.sortIndicatorOrder())
        rows = self.model.rows
        total = len(self.model.entries)
        self.count.setText(f"{len(rows)} / {total} 首" if total != len(rows) else f"{total} 首")
        self.filters.setVisible(bool(total))
        self.scan.setVisible(bool(total))
        self.view.setVisible(bool(rows))
        self.center.setCurrentIndex(0 if rows else 1)
        if rows:
            pos = next((i for i, item in enumerate(rows) if _path_key(item) == old_key), 0)
            self.table.selectRow(pos)
            self.table.scrollTo(self.model.index(pos, 0))
        elif total:
            self.empty_title.setText("没有符合条件的曲目")
            self.empty_text.setText("换一个关键词，或清空筛选条件。")
            self.empty_action.setText("清空筛选")
            self.empty_action.icon_name = "clear"
        else:
            self.update_empty()
        self.selection()

    def finish_scan(self, status, code, stopped):
        if stopped:
            status = "cancelled"
        elif code:
            if status not in ("offline", "missing", "denied", "unsupported"):
                status = "failed"
        else:
            self.reload()
        self.scan_status = status if status in SCAN_NOTICES else ""
        self.kept_index = bool(code or stopped) and bool(self.model.entries)
        if not self.model.entries:
            self.update_empty()
        self.selection()

    def update_empty(self):
        updating = self.scanning or self.background
        self.empty_action.icon_name = "refresh"
        self.empty_action.setText("正在扫描" if updating else "扫描曲库")
        if updating:
            self.empty_title.setText("正在查找曲目")
            self.empty_text.setText("扫描期间可以直接演奏，也可以打开本地谱面。" if self.background else
                                    "正在读取自定义曲与创意工坊曲目。")
        elif self.scan_status:
            title, hint = SCAN_NOTICES[self.scan_status]
            self.empty_title.setText(title)
            self.empty_text.setText(hint)
            self.empty_action.setText("本机环境" if self.scan_status == "missing" else "重新扫描")
            if self.scan_status == "missing":
                self.empty_action.icon_name = "folder"
        else:
            self.empty_title.setText("暂时没有可用曲库" if self.index_error else "还没有收录曲目")
            self.empty_text.setText(self.index_error or "安装曲目后可重新扫描，或打开单个谱面查看。")

    def clear_filters(self):
        self.search.clear()
        self.source.setCurrentIndex(0)
        self.support.setCurrentIndex(0)

    def empty_clicked(self):
        if self.model.entries:
            self.clear_filters()
            self.search.setFocus()
        elif self.scan_status == "missing":
            self.locations_requested.emit()
        else:
            self.scan_requested.emit()

    def set_message(self, text, *, error=False):
        self.selection_title.hide()
        self.selection_icon.hide()
        self.message.setToolTip("")
        self.message.setText(text)
        tint(self.message, RED if error else SUB)

    def selection(self):
        item = self.selected()
        usable = bool(item and item.get("supported", True))
        self.view.setEnabled(usable)
        if self.scanning:
            self.set_message("正在扫描曲库，按 Esc 停止。")
        elif self.background:
            self.set_message("正在后台检查曲库变化。" if self.model.entries else "正在查找自定义曲和创意工坊曲目。")
        elif self.scan_status and self.model.entries:
            title, hint = SCAN_NOTICES[self.scan_status]
            if self.scan_status == "offline" and not self.kept_index:
                title = "部分目录离线，已保留缓存"
            if self.kept_index:
                title += "，已保留原曲库"
            self.set_message(f"{title}。{hint}", error=self.scan_status != "cancelled")
        elif item and not usable:
            self.set_message("此谱面无法预览，请检查文件或重新扫描。", error=True)
        elif item:
            name = helper.normalize_search_text(_title(item))
            duplicate = sum(helper.normalize_search_text(_title(e)) == name for e in self.model.entries) > 1
            if duplicate:
                info = entry_info(item)
                self.set_message("同名曲目    " + self.message.fontMetrics().elidedText(
                    info, Qt.TextElideMode.ElideRight, max(290, self.width() - 238)))
                self.message.setToolTip(info)
            else:
                self.set_message("双击或按回车预览")
                self.selection_title.setAccessibleName(_title(item))
                self.selection_title.setToolTip("曲库仅用于查看谱面，选择不会更改游戏内曲目。")
                self.fit_selection()
                self.selection_title.show()
                self.selection_icon.show()
        else:
            self.set_message("曲库用于查看谱面，自动演奏无需扫描。")

    def set_busy(self, busy: bool, scanning: bool, background=False):
        self.scanning = scanning
        self.background = background
        updating = scanning or background
        self.scan.setEnabled(not (busy or updating))
        self.preview.check.setEnabled(not busy)
        self.scan.setText("正在更新" if updating else "扫描曲库")
        self.empty_action.setEnabled(bool(self.model.entries) or not (busy or updating))
        if not self.model.entries:
            self.update_empty()
        self.selection()

    def open_current(self):
        item = self.selected()
        if item and item.get("supported", True):
            self.open_path(Path(item["path"]), _title(item))

    def open_sample(self):
        self.open_path(EXAMPLE, "上行音阶与滑音", sample=True)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "打开本地谱面", self.open_directory(), "谱面文件 (*.tmb *.json *.mid *.midi *.csv)"
        )
        if path:
            self.open_path(Path(path), local=True)

    def open_path(self, path, title="", *, sample=False, local=False):
        try:
            notes = helper.load_chart(path)
            self.preview.display(title or path.stem, notes, path.suffix[1:].upper(), sample=sample,
                                 can_check=path.suffix.lower() == ".tmb" and path.resolve() != EXAMPLE)
            self.preview_path = path.resolve()
        except (OSError, helper.AutoplayError) as exc:
            self.back()
            self.set_message("无法打开谱面，请检查文件是否存在、内容是否有效。", error=True)
            self.message.setToolTip(str(exc))
            return
        self.pages.setCurrentWidget(self.preview)
        self.preview.roll.setFocus()
        self.preview_state.emit(True)
        if local and self.preview_path != EXAMPLE:
            self.file_opened.emit(self.preview_path.parent)

    def request_check(self):
        if self.preview_path and self.preview.check.isVisible():
            self.check_requested.emit(self.preview_path, self.preview.full_title)

    def back(self):
        self.pages.setCurrentWidget(self.list_page)
        self.message.setToolTip("")
        self.selection()
        (self.table if self.selected() else self.example).setFocus()
        self.preview_state.emit(False)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile() and Path(urls[0].toLocalFile()).suffix.lower() in FORMATS:
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.open_path(Path(event.mimeData().urls()[0].toLocalFile()), local=True)
        event.acceptProposedAction()
