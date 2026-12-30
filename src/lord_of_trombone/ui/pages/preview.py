"""Read-only piano roll. No preview interaction can start a performance."""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import QButtonGroup, QFrame, QSizePolicy, QWidget

from lord_of_trombone.core import cli as helper
from lord_of_trombone.library.timeline import Timeline, clock, pitch_name
from lord_of_trombone.platform.live import Segment
from lord_of_trombone.ui.theme.widgets import (
    CENTER,
    DARK,
    DIM,
    EDGE,
    FIELD,
    GOLD,
    MINT,
    RED,
    RIGHT,
    SUB,
    TEXT,
    Button,
    GameTitle,
    Icon,
    font,
    label,
    layout,
    panel,
    rule,
)

UNIT = helper.PITCH_UNITS_PER_SEMITONE


def tick_step(window: float, width: float) -> float:
    """Smallest 1, 2 or 5 × power of ten that allows unambiguous labels."""
    target = max(.01, window * 88 / max(1, width))
    power = 10 ** math.floor(math.log10(target))
    return next(k * power for k in (1, 2, 5, 10) if k * power >= target)


class PianoRoll(QWidget):
    zoom_changed = Signal(int)
    detail = Signal(str)
    HINT = "悬停查看音高与时值，拖动平移，滚轮缩放"

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 178)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("谱面。方向键平移，加减键缩放，Home 回到首音，End 到末尾")
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.timeline = None
        self.drag = self.cursor_at = self.hover_note = None
        self.layer_key = None
        self.layer = QPixmap()
        self.spans = []
        self.bins = []
        self.note_boxes = []

    def load(self, notes: list[helper.Note]):
        t = self.timeline = Timeline(notes)
        self.layer_key = None
        self.drag = self.cursor_at = self.hover_note = None
        self.bins = []
        self.note_boxes = []
        pitches = [p / UNIT for n in notes for p in (n.pitch_start, n.pitch_end)]
        self.low = 12 * math.floor(min(-12, min(pitches)) / 12)
        self.high = 12 * math.ceil(max(12, max(pitches)) / 12)
        self.spans = [s for s in (2, 4, 8, 16, 32) if s < t.duration] + [t.duration]
        t.span = min(t.span, t.duration)
        self.detail.emit(self.HINT)
        self.update()

    def chart_rect(self):
        top = 12 if self.height() < 164 else 16
        bottom = self.overview_rect().top() - 38
        return QRectF(50, top, self.width() - 92, bottom - top)

    def overview_rect(self):
        height = 28 if self.height() < 164 else 36 if self.height() < 250 else 50
        return QRectF(6, self.height() - height - 6, self.width() - 12, height)

    def viewport(self) -> QRectF:
        rect, t = self.overview_rect(), self.timeline
        w = rect.width() * (t.end - t.start) / t.duration
        x = rect.left() + rect.width() * (t.start - t.left) / t.duration
        return QRectF(x, rect.top(), w, rect.height())

    def zoom(self, index, anchor=.5):
        new = max(0, min(index, len(self.spans) - 1))
        self.timeline.zoom(self.spans[new], anchor)
        self.zoom_changed.emit(new)
        self.setFocus()
        self.reset_cursor()
        self.update()

    def resizeEvent(self, event):
        if self.timeline and self.cursor_at is not None:
            self.reset_cursor()
        super().resizeEvent(event)

    def reset_cursor(self):
        self.cursor_at = self.hover_note = None
        self.detail.emit(self.HINT)

    def keyPressEvent(self, event: QKeyEvent):
        key, t = event.key(), self.timeline
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Left):
            t.move(t.start + (.33 if key == Qt.Key.Key_Right else -.33) * t.span)
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal, Qt.Key.Key_Minus):
            self.zoom(self.spans.index(t.span) + (1 if key == Qt.Key.Key_Minus else -1))
        elif key == Qt.Key.Key_Home:
            t.first()
        elif key == Qt.Key.Key_End:
            t.move(t.right)
        else:
            return super().keyPressEvent(event)
        self.reset_cursor()
        self.update()

    def wheelEvent(self, event: QWheelEvent):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta:
            rect = self.chart_rect()
            anchor = (event.position().x() - rect.left()) / rect.width()
            self.zoom(self.spans.index(self.timeline.span) + (-1 if delta > 0 else 1), max(0, min(1, anchor)))
        event.accept()

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos, t = event.position(), self.timeline
        if self.overview_rect().contains(pos):
            r = self.overview_rect()
            if not self.viewport().contains(pos):
                t.move(t.left + (pos.x() - r.left()) / r.width() * t.duration - t.span / 2)
            self.drag = (pos.x(), t.start, t.duration / r.width())
        elif self.chart_rect().contains(pos):
            self.drag = (pos.x(), t.start, -t.span / self.chart_rect().width())
        if self.drag:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.reset_cursor()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent):
        self.drag = None
        self.mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.reset_cursor()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent):
        pos, t, rect = event.position(), self.timeline, self.chart_rect()
        if self.drag:
            x, origin, factor = self.drag
            t.move(origin + (pos.x() - x) * factor)
            self.detail.emit(self.HINT)
        elif rect.contains(pos):
            self.setCursor(Qt.CursorShape.CrossCursor)
            at = t.start + (pos.x() - rect.left()) / rect.width() * (t.end - t.start)
            self.cursor_at = pos.x()
            self.hover_note = None
            matches = [(abs(self.y(segment.target(at)) - pos.y()), note, segment) for note, segment, x0, x1
                       in self.note_boxes if x0 - 3 <= pos.x() <= x1 + 3]
            tip = f"{at:.3f} 秒"
            if matches:
                distance, note, segment = min(matches, key=lambda match: match[0])
                tone = pitch_name(note.pitch_start / UNIT)
                if note.pitch_start != note.pitch_end:
                    tone += " → " + pitch_name(note.pitch_end / UNIT)
                if distance <= 18:
                    self.hover_note = (self.y(segment.target(at)), tone, note)
                tip = f"起点 {note.start:.3f} 秒     ·     {tone}     ·     时值 {note.duration * 1000:.0f} ms"
            self.detail.emit(tip)
        else:
            self.reset_cursor()
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.overview_rect().contains(pos)
                           else Qt.CursorShape.ArrowCursor)
        self.update()

    def y(self, pitch: float) -> float:
        r = self.chart_rect()
        return r.bottom() - (pitch / UNIT - self.low) / (self.high - self.low) * r.height()

    def paintEvent(self, event):
        t = self.timeline
        if not t:
            return
        # Cursor motion should not rasterize every note of a full song.
        scale = self.devicePixelRatioF()
        key = (self.size(), scale, t.start, t.end, self.hasFocus())
        if self.layer_key != key:
            self.layer = QPixmap(self.size() * scale)
            self.layer.setDevicePixelRatio(scale)
            self.layer.fill(Qt.GlobalColor.transparent)
            with QPainter(self.layer) as layer:
                self.draw_chart(layer)
            self.layer_key = key
        with QPainter(self) as painter:
            painter.drawPixmap(0, 0, self.layer)
            if self.cursor_at is not None:
                r = self.chart_rect()
                painter.setPen(QPen(QColor("#D0FFF6D9"), 1))
                painter.drawLine(QPointF(self.cursor_at, r.top()), QPointF(self.cursor_at, r.bottom()))

                if self.hover_note:
                    self.draw_inspector(painter, r)

    def draw_inspector(self, p, r):
        y, tone, note = self.hover_note
        accent = RED if note.duration <= .12 else MINT if note.pitch_start != note.pitch_end else GOLD
        x = self.cursor_at
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(FIELD), 2))
        p.setBrush(QColor(accent))
        p.drawEllipse(QPointF(x, y), 5.5, 5.5)
        text = f"{tone}    ·    {note.start:.3f} s    ·    {note.duration * 1000:.0f} ms"
        p.setFont(font(13, 580, tabular=True))
        # Keep the cursor and the time axis readable even in the shortest window.
        beside = y - r.top() < 48 and r.bottom() - y < 48
        to_right = x <= r.center().x()
        room = (r.right() - x if to_right else x - r.left()) - 14 if beside else r.width()
        text = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(room) - 24)
        width = p.fontMetrics().horizontalAdvance(text) + 22
        if beside:
            left = x + 14 if to_right else x - 14 - width
            top = max(r.top() + 1, min(y - 16, r.bottom() - 33))
        else:
            left = max(r.left(), min(x - width / 2, r.right() - width))
            top = y - 47 if y >= r.top() + 48 else y + 14
        box = QRectF(left, top, width, 32)
        p.setPen(QPen(QColor(accent), 2))
        p.setBrush(QColor(FIELD))
        p.drawRoundedRect(box, 8, 8)
        p.drawText(box, CENTER, text)

    def draw_chart(self, p: QPainter):
        t = self.timeline
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.chart_rect()
        period = t.end - t.start

        def x(at):
            return r.left() + (at - t.start) / period * r.width()

        p.fillRect(r, QColor("#0E262A"))
        p.setFont(font(13 if r.height() >= 150 else 12, 600, tabular=True))
        semitone = r.height() / (self.high - self.low)
        if semitone >= 8:
            # Give each semitone a lane and distinguish the five accidentals.
            for tone in range(self.low + 1, self.high):
                if tone % 12 in (1, 3, 6, 8, 10):
                    y = self.y(tone * UNIT)
                    p.fillRect(QRectF(r.left(), y - semitone / 2, r.width(), semitone), QColor(0, 7, 9, 97))
        label_gap = p.fontMetrics().height() + 2
        jump = max(1, math.ceil(label_gap / (12 * semitone))) * 12
        for tone in range(self.low, self.high + 1, jump):
            y = self.y(tone * UNIT)
            p.setPen(QColor(GOLD if tone == 0 else DIM))
            p.drawText(QRectF(0, y - 10, r.left() - 14, 20), RIGHT, pitch_name(tone))
            p.setPen(QPen(QColor("#7B7240" if tone == 0 else EDGE), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            # The G label is only five semitones below the next C.
            if tone < self.high and 5 * semitone >= label_gap:
                y = self.y((tone + 7) * UNIT)
                p.setPen(QColor(DIM))
                p.drawText(QRectF(0, y - 10, r.left() - 14, 20), RIGHT, pitch_name(tone + 7))
                p.setPen(QPen(QColor("#315054"), 1, Qt.PenStyle.DashLine))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

        step = tick_step(period, r.width())
        p.setPen(QPen(QColor("#5A817F"), 1))
        for index in range(math.ceil(t.start * 4 / step), math.floor(t.end * 4 / step) + 1):
            px = x(index * step / 4)
            p.drawLine(QPointF(px, r.bottom()), QPointF(px, r.bottom() + (4 if index % 4 else 8)))
        for index in range(math.ceil(t.start / step), math.floor(t.end / step) + 1):
            at = index * step
            px = x(at)
            p.setPen(QPen(QColor(EDGE), 1))
            p.drawLine(QPointF(px, r.top()), QPointF(px, r.bottom()))
            p.setPen(QColor(DIM))
            stamp = clock(at) if step >= .1 else f"{at:.2f}"
            p.drawText(QRectF(px - 42, r.bottom() + 10, 84, 20), CENTER, stamp)

        self.note_boxes = []
        p.save()
        p.setClipRect(r.adjusted(-6, -10, 6, 12))
        thickness = max(3, min(9, r.height() / 22, 125 / period))
        p.setFont(font(12, 800, tabular=True))
        for note in t.visible():
            begin, end = max(t.start, note.start), min(t.end, note.end)
            x0, x1 = x(begin), x(end)
            segment = Segment(note.start, note.end, note.pitch_start, note.pitch_end - note.pitch_start)
            self.note_boxes.append((note, segment, x0, x1))
            ink = RED if note.duration <= .12 else MINT if segment.change else GOLD
            if segment.change:
                p.setPen(QPen(QColor(ink), thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                path = QPainterPath(QPointF(x0, self.y(segment.target(begin))))
                for j in range(1, 25):
                    at = begin + (end - begin) * j / 24
                    path.lineTo(x(at), self.y(segment.target(at)))
                p.drawPath(path)
                if thickness >= 6 and x1 - x0 > 22:
                    p.setPen(QPen(QColor(FIELD), 1.3))
                    p.setBrush(QColor(ink))
                    if begin == note.start:
                        p.drawEllipse(QPointF(x0, self.y(note.pitch_start)), 5, 5)
                    if end == note.end:
                        p.drawEllipse(QPointF(x1, self.y(note.pitch_end)), 5, 5)
                    p.setBrush(Qt.BrushStyle.NoBrush)
            else:
                # Bound the capsule by its actual duration so fast repeats remain separate.
                y = self.y(note.pitch_start)
                width = max(2.0, x1 - x0 - .5)
                caption = ""
                if r.height() >= 186 and width >= 44:
                    pitch = pitch_name(note.pitch_start / UNIT)
                    if p.fontMetrics().horizontalAdvance(pitch) + 12 <= width:
                        caption = pitch
                height = 19 if caption else thickness
                radius = min(height / 2, width / 2, 5)
                body = QRectF(x0, y - height / 2, width, height)
                p.setPen(Qt.PenStyle.NoPen)
                if caption:
                    p.setBrush(QColor(FIELD))
                    p.drawRoundedRect(body.translated(0, 2), radius, radius)
                p.setBrush(QColor(ink))
                p.drawRoundedRect(body, radius, radius)
                if caption:
                    p.fillRect(body.adjusted(5, 1, -5, -16), QColor(255, 255, 255, 100))
                    p.setPen(QColor(DARK))
                    p.drawText(body, CENTER, caption)
                p.setBrush(Qt.BrushStyle.NoBrush)
        p.restore()
        self.paint_overview(p)

    def paint_overview(self, p):
        r = self.overview_rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(FIELD))
        p.drawRoundedRect(r, 6, 6)
        count = max(1, int(r.width() // 4))
        if len(self.bins) != count:
            self.bins = self.timeline.overview(count)
        peak = max(1, max(self.bins))
        rect = self.viewport()
        pens = [QPen(QColor(color), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                for color in ("#60817D", GOLD)]
        for i, value in enumerate(self.bins):
            x = r.left() + (i + .5) * r.width() / count
            p.setPen(pens[rect.left() <= x <= rect.right()])
            height = 1 + (r.height() - 16) * (value / peak) ** .65
            p.drawLine(QPointF(x, r.center().y() - height / 2), QPointF(x, r.center().y() + height / 2))
        p.setBrush(QColor(255, 223, 8, 16))
        p.setPen(QPen(QColor(GOLD), 2 if self.hasFocus() else 1))
        p.drawRoundedRect(rect, 6, 6)
        if rect.width() < r.width():
            p.setPen(QPen(QColor(GOLD), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for at in (rect.left(), rect.right()):
                p.drawLine(QPointF(at, rect.center().y() - 6), QPointF(at, rect.center().y() + 6))


class ChartStats(QWidget):
    """Keep the five readings visible even when the window is narrow."""

    ITEM_GAP = 7

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.line = layout(self, horizontal=True, gap=18)
        self.icons, self.names, self.values = [], [], []
        self.unit = label("", 13, DIM, 450)
        for icon, title in (("notes", "音符"), ("clock", "末音"), ("glide", "滑音"),
                            ("staccato", "短音"), ("density", "平均")):
            if self.icons:
                divider = rule(True)
                divider.setFixedHeight(16)
                self.line.addWidget(divider)
            part = layout(horizontal=True, gap=self.ITEM_GAP)
            marker = Icon(icon, GOLD, 18)
            name = label(title, 13, SUB, 560)
            value = label("", 18, TEXT, 710, tabular=True)
            self.icons.append(marker)
            self.names.append(name)
            self.values.append(value)
            part.addWidget(marker)
            part.addWidget(name)
            part.addWidget(value)
            if icon == "density":
                part.addWidget(self.unit)
            self.line.addLayout(part)
        self.line.addStretch()

    def display(self, notes, first_index):
        stats = helper.chart_density_stats(notes)
        slides = sum(n.pitch_start != n.pitch_end for n in notes)
        self.names[-1].setText("起点前" if first_index else "平均")
        self.unit.setText("个音符" if first_index else "音/秒")
        data = (f"{len(notes):,}", clock(max(n.end for n in notes)), f"{slides:,}", f"{stats['short_120']:,}",
                f"{first_index:,}" if first_index else f"{stats['notes_per_second']:.2f}")
        for title, field, value in zip(self.names, self.values, data, strict=True):
            field.setText(value)
            field.setAccessibleName(f"{title.text()} {value}")
        self.fit()

    def resizeEvent(self, event):
        self.fit()

    def fit(self):
        # Each entry has a label and number. The last also has a unit.
        separators = len(self.values) - 1
        gaps = separators * 2
        needed = sum(w.sizeHint().width() for w in (*self.names, *self.values, self.unit))
        needed += (len(self.values) + 1) * self.ITEM_GAP + separators
        icons_width = sum(icon.width() + self.ITEM_GAP for icon in self.icons)
        show_icons = self.width() >= needed + icons_width + gaps * 10
        if show_icons:
            needed += icons_width
        for icon in self.icons:
            icon.setVisible(show_icons)
        self.line.setSpacing(max(4, min(20, (self.width() - needed) // gaps)))


class ChartPreview(QWidget):
    def __init__(self):
        super().__init__()
        base = layout(self, gap=16)
        top = layout(horizontal=True, gap=12)
        self.back = Button("", "back", height=40, tip="返回曲库   Esc")
        self.title = GameTitle("", 28)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(self.back)
        top.addWidget(self.title, 1)
        self.type_label = label("", 13, TEXT, 600)
        self.format_label = label("", 11, GOLD, 650, tracking=1)
        kind_badge = QFrame()
        kind_badge.setObjectName("kindBadge")
        kind_badge.setStyleSheet(f"QFrame#kindBadge {{ background: {FIELD}; border-radius: 8px; }}")
        kind = layout(kind_badge, horizontal=True, gap=8, margins=(10, 5, 10, 5))
        kind.addWidget(Icon("eye", SUB, 16))
        kind.addWidget(self.type_label)
        kind.addWidget(self.format_label, alignment=Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(kind_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.check = Button("开局时核对", "check", "primary", height=40,
                            tip="带回演奏台，下次开局时核对谱面。仍需在游戏里选歌。")
        top.addWidget(self.check)
        base.addLayout(top)
        frame = panel()
        self.box = box = layout(frame, margins=(16, 12, 16, 6), gap=8)
        self.stats = ChartStats()
        box.addWidget(self.stats)
        box.addWidget(rule())
        toolbar = layout(horizontal=True, gap=8)
        self.legend = legend = layout(horizontal=True, gap=18)
        for mark, name, color in (("sustain", "普通音", GOLD), ("slide", "滑音", MINT), ("short", "短音", RED)):
            item = layout(horizontal=True, gap=6)
            item.addWidget(Icon(mark, color, 19))
            item.addWidget(label(name, 13, SUB, 600))
            if mark == "short":
                item.addWidget(label("≤ 120 ms", 12, DIM, 450, tabular=True))
            legend.addLayout(item)
        toolbar.addLayout(legend)
        toolbar.addStretch()
        self.first = Button("首音", "first", "ghost", height=40, tip="回到首音   Home", size=13)
        toolbar.addWidget(self.first)
        scale = QFrame()
        scale.setObjectName("scale")
        scale.setAccessibleName("可见时间范围")
        segments = layout(scale, horizontal=True, margins=(3, 3, 3, 3), gap=1)
        self.group = QButtonGroup(self)
        for i in range(6):
            b = Button("", kind="scale", height=34, width=50, size=13)
            self.group.addButton(b, i)
            segments.addWidget(b)
        toolbar.addWidget(scale)
        box.addLayout(toolbar)
        box.addWidget(rule())
        self.roll = PianoRoll()
        box.addWidget(self.roll, 1)
        base.addWidget(frame, 1)
        bottom = layout(horizontal=True, gap=10)
        self.detail = label("", 13, SUB, 440, tabular=True)
        self.range = label("", 14, GOLD, 650, tabular=True)
        bottom.addWidget(self.detail)
        bottom.addStretch()
        bottom.addWidget(self.range)
        box.addLayout(bottom)
        self.first.clicked.connect(self.jump)
        self.group.idClicked.connect(self.roll.zoom)
        self.roll.zoom_changed.connect(self.update_zoom)
        self.roll.detail.connect(self.show_detail)
        self.full_title = ""
        self.title.installEventFilter(self)

    def set_compact(self, compact):
        self.roll.setMinimumHeight(140 if compact else 198)
        self.legend.setSpacing(11 if compact else 18)
        self.layout().setSpacing(6 if compact else 16)
        self.box.setSpacing(3 if compact else 10)
        self.box.setContentsMargins(*(12, 5, 12, 5) if compact else (18, 16, 18, 12))

    def jump(self):
        self.roll.timeline.first()
        self.roll.reset_cursor()
        self.roll.update()
        self.roll.setFocus()

    def update_zoom(self, index):
        self.group.button(index).setChecked(True)
        self.show_detail(self.roll.HINT)

    def show_detail(self, text):
        t = self.roll.timeline
        self.detail.setText(text)
        self.range.setText(f"{clock(t.start)}  –  {clock(t.end)}")

    def eventFilter(self, watched, event):
        if watched is self.title and event.type() == QEvent.Type.Resize:
            self.fit_title()
        return super().eventFilter(watched, event)

    def fit_title(self):
        # Use the allocated width, including any change in the format or check button.
        width = max(0, self.title.contentsRect().width() - 3)
        self.title.setText(self.title.fontMetrics().elidedText(self.full_title, Qt.TextElideMode.ElideRight, width))

    def display(self, name, notes, file_format, *, sample=False, can_check=False):
        self.check.setVisible(can_check)
        self.full_title = name
        self.title.setToolTip(name)
        self.title.setAccessibleName(name)
        self.type_label.setText("示例谱面" if sample else "只读预览")
        self.format_label.setText(file_format)
        self.fit_title()
        self.roll.load(notes)
        t = self.roll.timeline
        self.stats.display(notes, t.first_index)
        for i in range(6):
            b = self.group.button(i)
            b.setVisible(i < len(self.roll.spans))
            if i < len(self.roll.spans):
                b.setText("全曲" if i == len(self.roll.spans) - 1 else f"{self.roll.spans[i]} 秒")
        self.update_zoom(self.roll.spans.index(t.span))
