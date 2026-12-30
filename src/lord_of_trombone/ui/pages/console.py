"""The performance console. State and scores come from the controller, never from the artwork."""

from __future__ import annotations

from enum import Enum, auto

from PySide6.QtCore import QEasingCurve, QPointF, QRect, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import QButtonGroup, QLabel, QSizePolicy, QWidget

from lord_of_trombone.core.cli import APP_VERSION
from lord_of_trombone.core.session import GRADE_NAMES
from lord_of_trombone.library.timeline import clock
from lord_of_trombone.ui.feedback import diagnose
from lord_of_trombone.ui.theme.art import Wordmark, sparkle, sticker
from lord_of_trombone.ui.theme.widgets import (
    CENTER,
    DIM,
    EDGE,
    GOLD,
    INK,
    LEFT,
    MINT,
    RED,
    SCARLET,
    SUB,
    TEXT,
    Button,
    GameTitle,
    font,
    glyph,
    label,
    layout,
    rule,
)


class Phase(Enum):
    IDLE = auto()
    LAUNCHING = auto()
    STARTING = auto()
    WAITING = auto()
    PLAYING = auto()
    STOPPING = auto()
    CANCELLED = auto()
    ERROR = auto()
    DONE = auto()


class GameButton(Button):
    """Large controls share one silhouette, focus ring, and short press travel."""

    def __init__(self, title, role, icon="", tip="", detail=""):
        super().__init__(title, icon, role, height=40, tip=tip)
        self.role = role
        self.detail = detail
        self.press_depth = 0.
        self.rebound = None
        self.released.connect(self.release_key)
        self.setFont(font(14, 700))
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setCheckable(role in ("tab", "mode"))
        if detail:
            self.setAccessibleDescription(detail)

    def release_key(self):
        motion = getattr(self.window(), "motion", None)
        if not motion or not motion.running or not self.isVisible():
            return
        if self.rebound is None:
            self.rebound = QVariantAnimation(self, duration=180)
            self.rebound.setStartValue(1.)
            self.rebound.setEndValue(0.)
            self.rebound.setEasingCurve(QEasingCurve.Type.OutBack)
            self.rebound.valueChanged.connect(self.set_depth)
        self.rebound.stop()
        self.rebound.start()
        self.set_depth(1.)

    def set_depth(self, value):
        self.press_depth = value
        self.update()

    def sizeHint(self):
        return QSize(60, 32)

    def content_width(self):
        return self.fontMetrics().horizontalAdvance(self.text())

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.paint(p)

    def paint(self, p):
        role = self.role
        w, h = self.width(), self.height()
        active = self.isChecked()
        hover = self.hover_amount if self.isEnabled() else 0
        focus = self.hasFocus() and self.window().testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange)
        motion = getattr(self.window(), "motion", None)
        if motion and not motion.enabled:
            hover = 0.
        step = 2 if self.isDown() else -hover * 1.8 + self.press_depth * (2 + hover * 1.8)
        p.translate(0, step)
        cream = TEXT if self.isEnabled() else "#94A29C"
        yellow = GOLD if self.isEnabled() else "#BBAB53"
        if role == "arrow":
            p.translate(w / 2, h / 2)
            p.scale((1 if self.icon_name == "next" else -1) * min(w, h) / 40, min(w, h) / 40)
            triangle(p, -8, -13, 20, 26, cream if hover or focus else yellow)
            return
        if role in ("help", "shortcut"):
            d = min(w, h) - (9 if role == "help" else 5)
            p.setBrush(QColor(INK))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(w / 2, h / 2 + 2), d / 2, d / 2)
            p.setBrush(QColor("#071011"))
            p.setPen(QPen(QColor(GOLD if hover or focus or self.kind == "link" else TEXT), d * .072))
            p.drawEllipse(QPointF(w / 2, h / 2), d * .41, d * .41)
            if role == "shortcut":
                side = .47 * d
                glyph(p, self.icon_name, yellow if focus or hover else cream, (w-side)/2, (h-side)/2, side)
                return
            p.setFont(font(round(d * .65), 1000))
            p.drawText(QRectF(0, -.06 * d, w, h), CENTER, "?" if self.kind != "link" else "!")
            return

        p.setPen(Qt.PenStyle.NoPen)
        if role == "mode":
            self.paint_mode(p, w, h, active, focus, hover)
            return
        if role == "key":
            p.setPen(QPen(QColor(yellow if hover or focus else cream), 2))
            p.setBrush(QColor("#071416"))
            r = QRectF(2, 2, w - 4, h - 4)
            p.drawRoundedRect(r, h * .19, h * .19)
            p.setPen(QColor(yellow if hover or focus else cream))
            p.setFont(font(round(min(h * .55, w / 4.45)), 880))
            p.drawText(r.translated(0, -1), CENTER, self.text())
            return
        if role in ("go", "stop"):
            # Thick, right-pointing confirmation key with a distinct bottom lip.
            r = QRectF(6, 6, w - 12, h - 19)
            x, y, a, b = r.getRect()
            shape = QPainterPath(QPointF(x + .33*b, y))
            shape.lineTo(x + a - .45*b, y)
            shape.lineTo(x + a, y + .5*b)
            shape.lineTo(x + a - .45*b, y + b)
            shape.lineTo(x, y + b)
            shape.closeSubpath()
            hot = role == "stop"
            base = "#FF5B5E" if hot else yellow
            lip = "#A41935" if hot else "#FA9000"
            sticker(p, shape, lip, 8, 6)
            light = QLinearGradient(0, y, 0, y + b)
            light.setColorAt(0, QColor(base).lighter(110 + round(15 * hover)))
            light.setColorAt(1, QColor(base))
            p.fillPath(shape.translated(0, -b * .065), light)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(cream if focus else INK), 3.4, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(shape.translated(0, -b * .065))
            p.setPen(QPen(QColor(255, 255, 238, 212), max(2, h * .043), Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x + .395*b, y + .035*b), QPointF(x + .86*b, y + .035*b))
            p.drawLine(QPointF(x + .34*b, y + .14*b), QPointF(x + .295*b, y + .25*b))
            fs = round(min(.68*b, (a - b*1.46) / max(2, len(self.text()))))
            p.setFont(font(fs, 970))
            p.setPen(QColor(INK))
            p.drawText(r.translated(-.09*b, -.086*b), CENTER, self.text())
            if hot:
                glyph(p, "stop", INK, a - .61*b + hover * 3, y + b * .19, b * .49)
            else:
                cx, cy = a - .37*b + hover * 3, y + b * .44
                p.setPen(QPen(QColor(INK), b*.088, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawLine(QPointF(cx - .11*b, cy - .22*b), QPointF(cx + .11*b, cy))
                p.drawLine(QPointF(cx - .11*b, cy + .22*b), QPointF(cx + .11*b, cy))
            return

        # Top tabs and the lower guide key.
        a = min(h * .20, w * .1)
        r = QRectF(5 + a, 6, w - 10 - 2*a, h - 18)
        path = QPainterPath()
        path.addRoundedRect(r, h * .155, h * .155)
        path = QTransform().translate(h * .18, 0).shear(-.36, 0).map(path)
        sticker(p, path, INK if active else SCARLET, max(4, h * .105), 7)
        bg = QColor(yellow if active else "#040A0B").lighter(100 + round(hover * 12))
        p.fillPath(path.translated(0, -4), bg)
        if active:
            p.setPen(QPen(QColor(TEXT), max(2, h * .04), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(r.x() + .27*h, 6), QPointF(r.x() + .66*h, 6))
        if focus or hover > .1:
            p.setPen(QPen(QColor(cream if active else yellow), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path.translated(0, -4))
        p.translate(w / 2, h / 2 - 7)
        p.shear(-.12, 0)
        size = round(min(h * .49, w / (len(self.text()) + (4.0 if self.icon_name else 1.65))))
        p.setFont(font(size, 950))
        ink = INK if active else cream
        p.setPen(QColor(ink))
        if self.icon_name:
            glyph(p, self.icon_name, ink, -(p.fontMetrics().horizontalAdvance(self.text()) / 2 + size * .6),
                  -size * .56, size * 1.12)
            p.translate(.78 * size, 0)
        p.drawText(QRectF(-w / 2, -h / 2 - 1, w, h), CENTER, self.text())

    def paint_mode(self, p, w, h, active, focus, hover):
        pad = min(.29 * h, .082 * w)
        r = QRectF(pad + 4, 6, w - pad - 10, h - 18)
        shape = QPainterPath()
        shape.addRoundedRect(r, h * .155, h * .155)
        blend = getattr(self, "highlight", float(active))
        col = QColor(255, round(71 + 152*blend), round(92 - 84*blend))
        sticker(p, shape, INK, max(5, .07 * h), .048 * h)
        p.setBrush(QColor(2 + round(15*hover), 6 + round(31*hover), 7 + round(31*hover)))
        p.setPen(QPen(col, max(3, .054 * h)))
        p.drawPath(shape)
        if focus:
            p.setPen(QPen(QColor(TEXT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(6, 6, -6, -6), .11 * h, .11 * h)
        block = min(r.width() * .236, r.height() * 1.1)
        cx, cy = r.x() + block * .63, r.center().y()
        d = min(block * .74, r.height() * .66)
        ink = GOLD if active else TEXT
        if self.icon_name == "play":
            triangle(p, cx - d * .36, cy - d * .52, d * .91, d * 1.04, ink)
        else:
            glyph(p, self.icon_name, ink, cx - .57*d, cy - .57*d, d * 1.14)
        left = cx + block * .65
        width = r.right() - left - 10
        title = min(r.height() * .39, width / (len(self.text()) + .32))
        p.save()
        p.translate(left, cy)
        p.shear(-.12, 0)
        p.setFont(font(round(title), 955))
        p.setPen(QColor(ink))
        p.drawText(QRectF(0, -1.15 * title, width, 1.41 * title), LEFT, self.text())
        p.restore()
        p.setPen(QColor("#F5F6F9"))
        sub = min(title * .62, width / (len(self.detail) + .6))
        p.setFont(font(round(sub), 700))
        p.drawText(QRectF(left, cy - .02 * title, width, .94 * title), LEFT, self.detail)


def triangle(p, x, y, w, h, ink):
    path = QPainterPath(QPointF(x, y + .09*h))
    path.quadTo(x, y - .04*h, x + .13*w, y + .02*h)
    path.lineTo(x + .94*w, y + .43*h)
    path.quadTo(x + 1.07*w, y + .5*h, x + .94*w, y + .57*h)
    path.lineTo(x + .13*w, y + .98*h)
    path.quadTo(x, y + 1.04*h, x, y + .91*h)
    path.closeSubpath()
    sticker(p, path, ink, max(2, h * .077), 1)
    p.setPen(QPen(QColor(TEXT), max(1, h * .04), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x + .09*w, y + .13*h), QPointF(x + .27*w, y + .21*h))


class Header(QWidget):
    def __init__(self):
        super().__init__()
        row = layout(self, horizontal=True)
        self.brand = Wordmark()
        row.addWidget(self.brand, 35)
        row.addSpacing(12)
        self.tabs = QButtonGroup(self)
        for i, name in enumerate(("演奏台", "曲库", "工具")):
            b = GameButton(name, "tab", tip=f"{name}   Ctrl+{i+1}")
            self.tabs.addButton(b, i)
            row.addWidget(b, 18)
        self.tabs.button(0).setChecked(True)
        row.addSpacing(10)
        self.help = GameButton("?", "help", tip="帮助与关于")
        row.addWidget(self.help, 8)


def shortcut_row(*bindings):
    strip = QWidget()
    row = layout(strip, horizontal=True, gap=24)
    for keys, action in bindings:
        pair = layout(horizontal=True, gap=4)
        for key in keys:
            cap = label(key, 12 if len(key) > 1 else 14, SUB, 550)
            cap.setObjectName("keycap")
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setMinimumWidth(23)
            cap.setFixedHeight(23)
            pair.addWidget(cap)
        pair.addSpacing(4)
        pair.addWidget(label(action, 13, DIM, 450))
        row.addLayout(pair)
    return strip


class Footer(QWidget):
    def __init__(self):
        super().__init__()
        col = layout(self)
        col.addWidget(rule())
        self.row = row = layout(horizontal=True, gap=12)
        col.addLayout(row, 1)
        self.library_keys = shortcut_row((("Ctrl", "F"), "搜索曲库"), (("Ctrl", "O"), "打开谱面"))
        self.preview_keys = shortcut_row((("←", "→"), "平移"), (("+", "−"), "缩放"),
                                         (("Home",), "首音"), (("End",), "末尾"))
        row.addWidget(self.library_keys)
        row.addWidget(self.preview_keys)
        self.hint = label("", 13, DIM, 460)
        row.addWidget(self.hint)
        row.addStretch()
        self.cancel = Button("取消任务", "stop", "ghost", height=36, size=13, tip="停止当前任务")
        row.addWidget(self.cancel)
        row.addWidget(label(f"v{APP_VERSION}", 13, DIM, 500, tabular=True))

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor("#08191C"))

    def display(self, action: str, *, shortcuts: QWidget | None, stopping: bool):
        self.library_keys.setVisible(shortcuts is self.library_keys)
        self.preview_keys.setVisible(shortcuts is self.preview_keys)
        self.hint.setText(action)
        self.hint.setVisible(bool(action))
        self.cancel.setVisible(bool(action))
        self.cancel.setEnabled(not stopping)
        self.setVisible(bool(action) or shortcuts is not None)


class GradesMeter(QWidget):
    COLORS = (GOLD, MINT, "#83BDED", "#C3A6F5", RED)

    def __init__(self):
        super().__init__()
        self.progress = None
        self.setFixedHeight(8)
        self.setAccessibleName("各档判定占总组数的比例")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 4, 4)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor("#333B3D"))
        if self.progress and self.progress.grades:
            x = 0
            for count, color in zip(self.progress.grades, self.COLORS):
                width = self.width() * count / self.progress.total
                if width:
                    p.fillRect(QRectF(x, 0, width, self.height()), QColor(color))
                x += width

def perfect_rate(progress):
    ratio = (progress.grades or (0,))[0] / progress.total
    if progress.perfect:
        return "100%"
    return "< 100%" if ratio < 1 and f"{ratio:.2%}" == "100.00%" else f"{ratio:.2%}"


class StartGuide(QWidget):
    def __init__(self, setup=False):
        super().__init__()
        self.setup = setup
        if setup:
            self.setAccessibleDescription("音高用鼠标绝对位置，关闭自动吹奏和反向吹奏")
        self.guide = GameButton("设置指引", "guide", "book")
        self.guide.setParent(self)
        if setup:
            self.skip = Button("本次跳过", kind="ghost", height=30, size=12)
            self.dismiss = Button("不再提示", kind="link", height=30, size=12)
            for button in (self.skip, self.dismiss):
                button.setParent(self)
        else:
            self.sample = GameButton("", "shortcut", "notes", tip="示例谱面")
            self.local = GameButton("", "shortcut", "folder", tip="打开本地谱面   Ctrl+O")
            self.doctor = GameButton("", "shortcut", "shield", tip="只读检查游戏兼容性")
            for button in (self.sample, self.local, self.doctor):
                button.setParent(self)

    def resizeEvent(self, event):
        w, h = self.width(), self.height()
        a = round(min(w * .5, h * 3.1))
        self.guide.setGeometry(0, 0, a, h)
        if self.setup:
            for i, b in enumerate((self.skip, self.dismiss)):
                bw = (w - a - 10) // 2
                b.setFont(font(min(16, max(12, h // 7)), 720))
                b.setGeometry(a + 5 + i * bw, h - 35, bw, 30)
        else:
            s = min(62, (w - a - 32) // 3, round(h * .6))
            for i, b in enumerate((self.sample, self.local, self.doctor)):
                b.setFixedSize(s, s)
                b.move(a + 10 + i * (s + 8), (h - s) // 2)

    def paintEvent(self, event):
        if self.setup:
            with QPainter(self) as p:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setBrush(QColor(INK))
                p.setPen(Qt.PenStyle.NoPen)
                x = self.guide.width() + 3
                box = QRectF(x, 4, self.width() - x, self.height() - 10)
                p.drawRoundedRect(box, 12, 12)
                p.setPen(QColor(TEXT))
                p.setFont(font(max(11, round(min(box.width() / 12, (box.height() - 30) / 3, 21))), 720))
                p.drawText(box.adjusted(0, 0, 0, -28), CENTER, "音高用鼠标绝对位置\n关闭自动吹奏和反向吹奏")
                p.setPen(QColor(EDGE))
                p.drawLine(box.left() + 12, box.bottom() - 29, box.right() - 12, box.bottom() - 29)


class RollingScore(QLabel):
    """Animate the painted digits only. The actual value is available immediately."""

    fraction = 1.

    def paintEvent(self, event):
        digits = self.text().replace(",", "")
        if self.fraction >= 1 or not digits.isdecimal():
            super().paintEvent(event)
            return
        with QPainter(self) as p:
            p.setPen(QColor(GOLD))
            p.drawText(self.rect(), LEFT, f"{round(int(digits)*self.fraction):,}")


class Results(QWidget):
    """Performance or final grades in the same space as the action list."""

    def __init__(self):
        super().__init__()
        self.title = GameTitle("本局表现")
        self.progress_text = label("", 15, GOLD, 730, tabular=True)
        self.details = Button("判定日志", "log", "link", height=30, size=13)
        self.meter = GradesMeter()
        self.keys = []
        self.values = []
        for i, name in enumerate(("得分", "最高连击", *GRADE_NAMES)):
            self.keys.append(label(name, 14, TEXT if i < 2 else self.meter.COLORS[i-2], 700))
            field = label("", 22, TEXT, 800, tabular=True) if i else RollingScore()
            if not i:
                field.setStyleSheet(f"color: {GOLD}")
                field.setTextFormat(Qt.TextFormat.PlainText)
            field.setAccessibleName(name)
            self.values.append(field)
        for widget in (self.title, self.progress_text, self.details, self.meter, *self.keys, *self.values):
            widget.setParent(self)

    def resizeEvent(self, event):
        w, h = self.width(), self.height()
        pad = round(w * .06)
        self.title.setGeometry(pad, int(.04*h), w//2, int(.17*h))
        self.details.move(w - pad - self.details.sizeHint().width(), int(.12*h - 15))
        for i, (key, value) in enumerate(zip(self.keys, self.values)):
            if i < 2:
                x, y = pad if not i else int(w * .63), int(h * .235)
                width, fs = int(w * (.565 if not i else .325)), min(h * .12, w * .085)
            else:
                width = (w - pad * 2) // 5
                x, y, fs = pad + width * (i - 2), int(h * .536), min(h * .096, w * .045)
            key.setFont(font(round(min(h * .064, w * .039)), 690))
            key.setGeometry(x, y, width, int(h * .102))
            value.setFont(font(round(fs * (.8 if i == 0 else 1)), 880, tabular=True, tracking=-.35))
            value.setGeometry(x, y + int(h * .085), width, int(h * (.17 if i < 2 else .15)))
        self.progress_text.setGeometry(pad, int(.766*h), w - pad*2, int(h * .114))
        self.meter.setGeometry(pad, int(.898*h), w - pad*2, 8)

    def paintEvent(self, event):
        board(self, self.rect())

    def roll(self, fraction):
        score = self.values[0]
        if score.fraction != fraction:
            score.fraction = fraction
            score.update()

    def display(self, progress, completed):
        for field, value in zip(self.values, (progress.score, progress.combo, *progress.grades)):
            field.setText(f"{value:,}" if value is not None else "—")
        self.meter.progress = progress
        self.meter.update()
        text = f"{'完美' if completed else '已判定'}  {progress.grades[0] if completed else progress.judged:,} / {progress.total:,} 组"
        self.progress_text.setText(text)
        self.meter.setAccessibleDescription(text)
        self.details.setVisible(completed and not progress.perfect)


class Notice(QWidget):
    def __init__(self):
        super().__init__()
        self.title = GameTitle("", 25)
        self.reason = label("", 16, TEXT, 570, wrap=True)
        self.logs = Button("查看日志", "log", "link")
        for widget in (self.title, self.reason, self.logs):
            widget.setParent(self)

    def resizeEvent(self, event):
        w, h = self.width(), self.height()
        x = int(w * .075)
        self.title.setGeometry(x, h//10, w - 2*x, int(h * .2))
        self.reason.setGeometry(x, int(h*.32), w - 2*x, int(.42*h))
        self.logs.move(x, int(h*.75))
        self.reason.setFont(font(round(min(h*.062, w*.045)), 600))

    def paintEvent(self, event):
        board(self, self.rect())

    def display(self, title, reason, *, error=False):
        self.title.setText(title)
        self.title.ink = RED if error else GOLD
        self.reason.setToolTip(reason)
        self.reason.setText(reason if len(reason) <= 75 else reason[:73] + "…")
        self.logs.setVisible(error)


def prepare_board(widget, bounds):
    key = bounds.size(), widget.devicePixelRatioF()
    if key != getattr(widget, "_panel_key", None):
        widget._panel_key = key
        widget._panel = board_texture(bounds, key[1])


def board(widget, bounds):
    prepare_board(widget, bounds)
    with QPainter(widget) as p:
        p.drawPixmap(0, 0, widget._panel)


def board_texture(bounds, ratio):
    texture = QPixmap(bounds.size() * ratio)
    texture.setDevicePixelRatio(ratio)
    texture.fill(Qt.GlobalColor.transparent)
    with QPainter(texture) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        unit = min(bounds.width() / 450, bounds.height() / 370)
        r = QRectF(bounds).adjusted(4, 4, -6, -10)
        path = QPainterPath()
        path.addRoundedRect(r, 26*unit, 26*unit)
        sticker(p, path, "#041718", 7*unit, 6*unit)
        base = QLinearGradient(0, r.y(), 0, r.bottom())
        base.setColorAt(0, QColor("#042629"))
        base.setColorAt(1, QColor("#030E10"))
        p.fillPath(path, base)
        p.setClipPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(131, 221, 209, 9))
        for x, a in ((.36, .14), (.55, .045), (1.02, .28)):
            p.drawPolygon(QPolygonF([QPointF(r.left() + i*r.width(), r.top()+j*r.height())
                                     for i, j in ((x, 0), (x+a, 0), (x+a-.95, 1), (x-.95, 1))]))
        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(TEXT), max(2, 4*unit)))
        p.drawRoundedRect(r.adjusted(3*unit, 3*unit, -3*unit, -3*unit), 23*unit, 23*unit)
    return texture


class Stage(QWidget):
    def __init__(self):
        super().__init__()
        self.status = label("", 18, TEXT, 800)
        self.heading = GameTitle("准备演奏")
        self.caption = label("", 17, TEXT, 660, tabular=True)
        self.binding = GameButton("空格", "key", tip="选择本次吹奏键")
        self.prev = GameButton("", "arrow", "back", "上一个吹奏键")
        self.next = GameButton("", "arrow", "next", "下一个吹奏键")
        self.pinned = label("", 15, GOLD, 700)
        self.unpin = Button("", "clear", "ghost", height=28, tip="取消本次谱面核对")
        self.choice = GameTitle("演奏方式")
        self.auto = GameButton("自动演奏", "mode", "play", detail="自动按回车开局")
        self.wait = GameButton("等待下一局", "mode", "clock", detail="在游戏中手动开始")
        self.modes = QButtonGroup(self)
        self.modes.addButton(self.auto, 0)
        self.modes.addButton(self.wait, 1)
        self.auto.setChecked(True)
        self.modes.idClicked.connect(self.selection)
        self.motion_enabled = False
        self.pointer = self.bob = 0.
        self.glide = QVariantAnimation(self, duration=235)
        self.glide.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.glide.valueChanged.connect(self.point_at)
        self.primary = GameButton("开始", "go")
        self.stop = GameButton("停止演奏", "stop", tip="停止本局   Esc")
        self.recover = GameButton("", "go")
        self.back = GameButton("返回", "guide", "back")
        self.reset = GameButton("切换模式", "guide", "back")
        self.setup = StartGuide(True)
        self.start = StartGuide()
        self.results = Results()
        self.notice = Notice()
        self.keys = (self.binding, self.prev, self.next)
        self.options = (self.choice, self.auto, self.wait)
        self.available = self.live = False
        self.phase = self.position = self.dial = None
        self.is_pinned = False
        for control in (self.status, self.heading, self.caption, *self.keys, self.pinned, self.unpin,
                        *self.options, self.primary, self.stop, self.recover, self.back, self.reset,
                        self.setup, self.start, self.results, self.notice):
            control.setParent(self)
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def point_at(self, value):
        self.pointer = value
        self.wait.highlight = value
        self.auto.highlight = 1. - value
        self.update()

    def settle_pointer(self):
        self.glide.stop()
        self.bob = 0.
        self.point_at(float(self.wait.isChecked()))

    def selection(self, clicked=None):
        target = float(self.wait.isChecked())
        if clicked is not None and self.motion_enabled and self.pointer != target:
            self.glide.stop()
            self.glide.setStartValue(self.pointer)
            self.glide.setEndValue(target)
            self.glide.start()
        elif self.glide.state() != QVariantAnimation.State.Running or self.glide.endValue() != target:
            self.settle_pointer()
        if self.available and self.phase in (Phase.IDLE, Phase.CANCELLED):
            if not self.is_pinned:
                first = "在游戏中重新选曲" if self.phase == Phase.CANCELLED else "在游戏中选好曲目"
                self.caption.setText("点击「开始等待」后回到游戏\n手动点击「开始」或「重试」" if self.wait.isChecked()
                                     else first + "\n停在可以按回车的开始页")
            self.primary.setText("开始等待" if self.wait.isChecked() else "开始")
        self.primary.setToolTip((self.wait.detail if self.wait.isChecked() else self.auto.detail)
                                if self.available else "通过 Steam 启动游戏，不会自动开局")
        self.arrange()

    def set_transport(self, phase, progress):
        self.position = self.dial = None
        if phase == Phase.DONE and progress and progress.complete:
            self.dial = (perfect_rate(progress), "完美率", None, True)
        elif phase in (Phase.PLAYING, Phase.STARTING, Phase.STOPPING) and progress:
            if progress.position is not None and progress.last and progress.last > 0:
                self.position = max(0., min(1., progress.position / progress.last))
                self.dial = (clock(progress.position), "曲内时间", self.position, False)
        self.update()

    def resizeEvent(self, event):
        self.arrange()

    def arrange(self):
        w, h = self.width(), self.height()
        a = round(w * .474)
        b = round(w * .515)
        t = round(.704 * h)
        self.board = QRect(0, 0, a, t)
        x = round(a * .084)
        unit = min(a / 474, t / 410)
        self.status.setFont(font(round(22*unit), 820))
        status_x = x + round(33*unit)
        self.status.setGeometry(status_x, round(.059*t), a - status_x - x, round(.12*t))
        # Keep the status and key selector anchored while the idle title fills
        # the space normally reserved for a task description.
        has_caption = bool(self.caption.text())
        self.caption.setVisible(has_caption)
        top, height = (.157, .305) if has_caption else (.19, .405)
        self.heading.setGeometry(x - 3, round(top*t), a - 2*x + 6, round(height*t))
        self.heading.setFont(font(round(min(t*.2, (a - 2*x)/(len(self.heading.text())+.3))), 980))
        self.caption.setGeometry(x, round(.51*t), a-2*x, round(.218*t))
        self.caption.setFont(font(round(22*unit), 690, tabular=True))
        while (self.caption.font().pixelSize() > 11 and
               max(self.caption.fontMetrics().horizontalAdvance(line) for line in self.caption.text().split("\n"))
               > a - 2*x - 1):
            self.caption.setFont(font(self.caption.font().pixelSize()-1, 650, tabular=True))
        self.choice.setGeometry(b + round(w*.03), 0, w-b-round(w*.03), round(.193*t))
        self.choice.setFont(font(round(unit*49), 960))
        self.auto.setGeometry(b, int(.22*t), w-b, int(.368*t))
        self.wait.setGeometry(b, int(.615*t), w-b, int(.375*t))
        for widget in (self.notice, self.results):
            widget.setGeometry(b + 6, 0, w-b-6, t)
        fy, fh = int(.77*h), max(70, int(.214*h))
        fy = min(fy, h - fh - 3)
        for button in (self.primary, self.stop, self.recover):
            button.setGeometry(round(w*.603), fy, round(w*.395), fh)
        self.back.setGeometry(0, fy, round(w*.237), fh)
        self.reset.setGeometry(0, fy, round(w*.297), fh)
        for guide in (self.setup, self.start):
            guide.setGeometry(0, fy, int(w*.56), fh)
        self.keybox = QRectF(x*.78, .75*t, a-x*1.56, t*.163)
        kw, kh = self.keybox.width(), self.keybox.height()
        ky = round(self.keybox.top())
        self.prev.setGeometry(round(self.keybox.left() + kw*.434), ky, round(.11*kw), round(kh))
        self.binding.setGeometry(round(self.keybox.left()+kw*.55), ky+4, round(.32*kw), round(kh)-8)
        self.next.setGeometry(round(self.keybox.left()+kw*.875), ky, round(.115*kw), round(kh))
        self.pinned.setGeometry(x, ky, a - 2*x - 34, round(kh))
        self.unpin.move(a - x - 30, ky + round(kh/2)-14)
        if self.is_pinned:
            self.pinned.setText(self.pinned.fontMetrics().elidedText(
                self.pinned.toolTip(), Qt.TextElideMode.ElideRight, self.pinned.width()-4))
        self.update()

    def prepare_opening(self):
        # First use of complex CJK outlines can otherwise stall the middle of the entrance.
        if hasattr(self, "board"):
            prepare_board(self, self.board)
            self.heading.prepare_lettering()
            self.choice.prepare_lettering()

    def paintEvent(self, event):
        if not hasattr(self, "board"):
            return
        board(self, self.board)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if not self.auto.isHidden():
                # The cursor travels in the shared gutter, never clipped by either button.
                pad = min(self.auto.height() * .29, self.auto.width() * .082)
                arrow = pad * .74
                y = self.auto.geometry().center().y() * (1-self.pointer)
                y += self.wait.geometry().center().y() * self.pointer
                triangle(p, self.auto.x() + 1 + self.bob, y - 3 - arrow*.69, arrow, arrow*1.38, GOLD)
            a, t = self.board.width(), self.board.height()
            r = min(t*.028, a*.024)
            center = QPointF(a*.086 + r, self.status.geometry().center().y())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#44F978" if self.available else "#9CAFAA"))
            p.drawEllipse(center, r, r)
            p.setBrush(QColor(255, 255, 220, 80))
            p.drawEllipse(center - QPointF(0, r*.21), r*.74, r*.61)
            y = t * (.646 if self.caption.isHidden() else .474)
            p.setPen(QPen(QColor(GOLD), max(2, .007*t), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for start, end in ((.085, .46), (.54, .915)):
                p.drawLine(QPointF(a*start, y), QPointF(a*end, y))
            sparkle(p, a/2, y, t*.032, GOLD)
            if not self.binding.isHidden():
                r = self.keybox
                p.setBrush(QColor(INK))
                p.setPen(QPen(QColor(TEXT), 2.4))
                p.drawRoundedRect(r, t*.034, t*.034)
                d = min(r.height()*.57, r.width()*.098)
                glyph(p, "key", TEXT, r.x()+d*.35, r.center().y()-d/2, d)
                p.setPen(QColor(TEXT))
                p.setFont(font(round(d*.67), 850))
                p.drawText(r.adjusted(d*1.6, -1, 0, 0), LEFT, "吹奏键")
            elif self.dial:
                value, legend, fraction, _ = self.dial
                p.setPen(QColor(GOLD))
                p.setFont(font(round(t*.067), 860, tabular=True))
                p.drawText(self.keybox, LEFT, f"{legend}   {value}" if fraction is None else "演奏进度")
                if fraction is not None:
                    bar = self.keybox.adjusted(a*.52, .067*t, 0, -.067*t)
                    p.fillRect(bar, QColor(EDGE))
                    bar.setWidth(bar.width() * fraction)
                    p.fillRect(bar, QColor(GOLD))
            elif self.live:
                p.setPen(QColor(GOLD))
                p.setFont(font(round(t*.054), 800))
                p.drawText(self.keybox, LEFT, "请保持游戏在前台")


class Home(QWidget):
    def __init__(self):
        super().__init__()
        self.column = layout(self)
        self.stage = Stage()
        self.column.addWidget(self.stage, 1)
        self.show_setup = True
        self.remedy = None
        self.setup, self.start = self.stage.setup, self.stage.start
        self.results, self.notice = self.stage.results, self.stage.notice
        self.refresh(Phase.IDLE, False)

    def refresh(self, phase, available, progress=None, error="", pinned=""):
        s = self.stage
        live = phase in (Phase.STARTING, Phase.PLAYING, Phase.STOPPING, Phase.WAITING)
        failed = phase == Phase.ERROR
        done = bool(phase == Phase.DONE and progress and progress.complete and not pinned)
        scores = bool(progress and progress.judged and (live or done))
        if phase != s.phase or bool(pinned) != s.is_pinned:
            if phase in (Phase.CANCELLED, Phase.DONE) and not pinned:
                s.wait.setChecked(True)
            elif not live and phase != Phase.LAUNCHING and s.phase != Phase.LAUNCHING:
                s.auto.setChecked(True)
        s.phase, s.available, s.live, s.is_pinned = phase, available, live, bool(pinned)
        self.remedy = diagnose(error, available) if failed else None
        s.status.setText("已检测到游戏" if available else "游戏未启动")
        s.set_transport(phase, progress)
        if pinned:
            s.dial = None if not live else s.dial
        s.primary.setVisible(not (failed or live))
        s.primary.setText("正在启动" if phase == Phase.LAUNCHING else "启动游戏" if not available
                          else "等待重试" if done else "开始")
        s.stop.setVisible(live)
        s.stop.setEnabled(phase != Phase.STOPPING)
        s.stop.setText("正在停止" if phase == Phase.STOPPING else "停止演奏")
        s.recover.setVisible(failed)
        s.back.setVisible(failed)
        s.reset.setVisible(done)
        s.pinned.setVisible(bool(pinned) and not (failed or live))
        s.unpin.setVisible(not s.pinned.isHidden())
        s.pinned.setToolTip("本局核对   ·   " + pinned)
        for control in s.keys:
            control.setVisible(not (failed or live or pinned or done))
        self.setup.setVisible(self.show_setup and not (live or failed or done))
        self.start.setVisible(not (failed or live or done) and self.setup.isHidden())
        self.results.setVisible(scores)
        self.notice.setVisible((live or failed) and not scores)
        for control in s.options:
            control.setVisible(not (live or failed or scores))

        heading = "准备演奏"
        caption = ""
        if pinned and not live:
            caption = "请在游戏中选择同一首曲目\n开局时自动核对谱面"
        if phase == Phase.LAUNCHING:
            heading, caption = "正在启动", "正在等待游戏窗口出现\n请稍候"
        if live:
            heading, caption = "正在开局", "正在读取游戏中的曲目"
            self.notice.display("等待首音", "收到第一个判定后，这里会显示得分、连击和本局表现。")
            if phase == Phase.WAITING:
                heading, caption = "等待下一局", "请在游戏中点击\n「重试」或「开始」"
                self.notice.display("等待开局", "两分钟内进入新一局就会自动跟随，超时后停止等待。")
            elif phase == Phase.STOPPING:
                heading, caption = "正在停止", "正在松开吹奏键"
                self.notice.display("正在结束", "等待演奏任务退出。")
            elif progress:
                heading = "正在演奏" if phase == Phase.PLAYING else "已读取谱面"
                stats = f"{progress.bpm:g} BPM  ·  {progress.total:,} 组"
                caption = f"{stats}\n首音 {progress.first:.3f} 秒"
                if progress.position is not None:
                    if progress.position < progress.first:
                        gap = progress.first - progress.position
                        self.notice.display(f"距首音约 {gap:.1f} 秒", "正在跟随游戏进度，请保持游戏在前台。")
                    else:
                        tick = clock(progress.position)
                        if progress.last is not None:
                            tick += " / " + clock(progress.last)
                        caption = f"{tick}\n{stats}"
                        self.notice.display("等待判定", "已跟随首音，等待游戏给出判定。")
        if failed:
            heading, caption = self.remedy.title, self.remedy.hint
            if len(caption) > 16:
                cut = next((i+1 for i, char in enumerate(caption) if char in "，。；" and 5 <= i <= 14), len(caption)//2)
                caption = caption[:cut] + "\n" + caption[cut:]
            self.notice.display("本次停止原因", error, error=True)
            s.recover.setText(self.remedy.button)
            s.recover.setToolTip(self.remedy.hint)
        elif phase == Phase.CANCELLED:
            heading, caption = "演奏已停止", "本局未结算\n可重新选曲或等待重试"
        elif done:
            heading = "全曲完美" if progress.perfect else "演奏结束"
            caption = "点击「等待重试」后\n在游戏中点「重试」"
        if scores:
            self.results.display(progress, done)
        s.heading.setText(heading)
        s.caption.setText(caption)
        s.selection()
