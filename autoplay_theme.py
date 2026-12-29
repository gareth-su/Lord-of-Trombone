"""Lord of Trombone desktop palette, scalable icon paths and shared controls."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

ASSETS = Path(__file__).resolve().parent / "assets"
BG = "#062124"
SURFACE = "#091719"
FIELD = "#050E10"
EDGE = "#315152"
TEXT = "#FFF6D9"
SUB = "#D5E5DF"
DIM = "#A3BBB7"
GOLD = "#FFDF08"
BRASS = "#FFC63F"
MINT = "#50F4B3"
RED = "#FF5261"
DARK = "#080907"
CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

ICONS = {
    "mouse": "M12 2a7 7 0 0 0-7 7v6a7 7 0 0 0 14 0V9a7 7 0 0 0-7-7ZM12 2v7M5 10h14M9 18q1 1.5 3 1.5",
    "auto": "M1.5 12a6.5 6.5 0 0 1 6.5-6.5h8a6.5 6.5 0 1 1 0 13H8a6.5 6.5 0 0 1-6.5-6.5ZM8 8.7a3.3 3.3 0 1 0 0 6.6 3.3 3.3 0 1 0 0-6.6ZM17 10v4",
    "reverse": "M3 11a9 9 0 0 1 15.6-5l2.1 2M20.7 3v5H15.6M21 13a9 9 0 0 1-15.6 5l-2.1-2M3.3 21v-5h5.1M8 11v2m4-4v6m4-4v2",
    "key": "M3 5h18a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1M6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15h8",
    "disc": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M14.5 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M6 12a6 6 0 0 1 6-6M18 12a6 6 0 0 1-6 6",
    "next": "M4 12h16m-6-6 6 6-6 6",
    "medal": "M6 3h12v6a6 6 0 0 1-12 0z M6 5H2q0 7 6 7m10-7h4q0 7-6 7m-4 4v4m-5 1h10",
    "fire": "M13 2c0 6 6 8 6 13a7 7 0 1 1-14 0c0-3 2-5 3-6 0 2 1 3 2 3 3-2 4-6 3-10Z",
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    "notes": "M9 16V6l11-3v11M9 10l11-3M9 17a3.5 2.8 0 1 1-7 1 3.5 2.8 0 1 1 7-1M20 14a3.5 2.8 0 1 1-7 1 3.5 2.8 0 1 1 7-1",
    "glide": "M2 18h3C13 18 11 6 19 6h3M4 15v6M20 3v6",
    "staccato": "M3 12h3m4 0h4m4 0h3M5 8v8m7-11v14m7-11v8",
    "density": "M3 10v5M7.5 6v12M12 3v18M16.5 8v8M21 10v4",
    "sustain": "M4 12H20",
    "slide": "M3 17C15 17 9 7 21 7",
    "short": "M9 12h6",
    "wave": "M2 10v4 M7 6v12 M12 2v20 M17 7v10 M22 10v4",
    "library": "M3 5v15 M7 4v16 M11 5v15 M16 4l5 15 M17 8l4-1",
    "sliders": "M3 7h6m4 0h8M3 17h10m4 0h4 M13 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0M18 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0",
    "log": "M5 3h14q1 0 1 1v16q0 1-1 1H5q-1 0-1-1V4q0-1 1-1z M8 8h8 M8 12h8 M8 16h5",
    "play": "M6 4Q6 2 8 3L21 11Q22 12 21 13L8 21Q6 22 6 20Z",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 6v6l4 2",
    "stop": "M5 5h14v14H5z",
    "game": "M8 6h8q4 0 5 6l1 5q0 5-5 0l-1-1H8l-1 1q-5 5-5 0l1-5q1-6 5-6z M6 11h4m-2-2v4m7-1h.2m2-2h.2",
    "bars": "M3 20h18 M5 16v-5h2v5z M11 16V5h2v11z M17 16V8h2v8z",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6",
    "refresh": "M20 10A8 8 0 1 0 19 16 M20 4v6h-6",
    "folder": "M3 6q0-1 1-1h5l3 3h8q1 0 1 1v9q0 1-1 1H4q-1 0-1-1z M3 10h18",
    "check": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M8 12l3 3 5-6",
    "book": "M12 7Q7 4 2 5V18Q7 17 12 20Q17 17 22 18V5Q17 4 12 7V20",
    "clear": "M5 5l14 14M5 19L19 5",
    "copy": "M9 9h11v12H9z M15 5V3H4v12h1",
    "help": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M9 9q0-2 3-2t3 2q0 1-1 2l-2 2v1 M12 17h.01",
    "back": "M20 12H4m7-7-7 7 7 7",
    "down": "M6 9l6 6 6-6",
    "launch": "M14 4h6v6M20 4l-9 9M10 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-4",
    "chart": "M3 4v16h18 M6 14h3m1-5h3m1 3h2m1-7h4",
    "shield": "M12 2Q8 5 3 5v5q0 8 9 12 9-4 9-12V5q-5 0-9-3 M8 11l3 3 5-5",
    "terminal": "M4 5l6 6-6 6 M12 18h8",
    "first": "M5 5v14M19 5 9 12l10 7z",
    "info": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 11v5 M12 7h.01",
    "warning": "M12 3L2 20h20ZM12 9v5m0 3h.01",
    "queue": "M3 5h14M3 11h9M3 17h5M17 17V9l4-1m-4 9a3 2.5 0 1 1-6 0 3 2.5 0 1 1 6 0",
    "eye": "M2 12Q12-3 22 12 12 27 2 12M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
}


_WEIGHT = QFont.Tag("wght")
_OPTICAL_SIZE = QFont.Tag("opsz")
_TABULAR = QFont.Tag("tnum")


def font(size: int, weight: int = 400, *, mono: bool = False, tracking: float = 0,
         tabular: bool = False) -> QFont:
    f = QFont()
    latin = ["Consolas"] if mono else ["Segoe UI Variable", "Segoe UI"]
    f.setFamilies([*latin, "Noto Sans SC", "Microsoft YaHei UI", "Microsoft YaHei", "Malgun Gothic", "Yu Gothic UI"])
    f.setPixelSize(size)
    f.setStyleStrategy(QFont.StyleStrategy.ForceOutline | QFont.StyleStrategy.PreferAntialias
                       | QFont.StyleStrategy.NoSubpixelAntialias)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    f.setWeight(QFont.Weight(weight))
    # Static fallback faces use setWeight. Variable faces can also interpolate
    # intermediate weights and tune letterforms for text vs. display sizes.
    f.setVariableAxis(_WEIGHT, weight)
    f.setVariableAxis(_OPTICAL_SIZE, size)
    if tabular:
        f.setFeature(_TABULAR, 1)
    if tracking:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
    return f


INK = "#020708"
SCARLET = "#FF4055"


def text_path(word, face):
    path = QPainterPath()
    path.addText(QPointF(), face, word)
    path.setFillRule(Qt.FillRule.WindingFill)
    return path


def draw_heading(p, word, bounds, color=TEXT, *, ratio=.88, center=False, lean=.14):
    """Scale the actual glyph bounds, including the fallback CJK face, inside the outline."""
    if not word or bounds.isEmpty():
        return
    path = text_path(word, font(100, 960, tracking=-3.5))
    path = QTransform().shear(-lean, 0).map(path)
    box = path.boundingRect()
    if box.isEmpty():
        return
    h = min(bounds.height() * .79, bounds.width() / (box.width() / box.height() * ratio + .24))
    w = h * box.width() / box.height() * ratio
    x = bounds.center().x() - w / 2 if center else bounds.left() + h * .09
    y = bounds.center().y() - h * .53
    transform = QTransform().translate(x, y).scale(w / box.width(), h / box.height())
    path = transform.translate(-box.left(), -box.top()).map(path)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(INK), max(2.5, h * .129), Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QColor(INK))
    p.drawPath(path.translated(h * .038, h * .074))
    p.drawPath(path)
    p.fillPath(path, QColor(color))
    p.restore()


class GameTitle(QLabel):
    """An outlined heading with a native accessible text value."""

    def __init__(self, text, size=32, color=TEXT):
        super().__init__(text)
        self.ink = color
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFont(font(size, 900))
        self.setMargin(0)

    def sizeHint(self):
        return super().sizeHint() + QSize(14, 3)

    def prepare_lettering(self):
        # Background animation must not repeatedly outline the same Chinese glyphs.
        key = self.text(), self.ink, self.contentsRect(), self.alignment(), self.devicePixelRatioF()
        if key != getattr(self, "_ink_key", None):
            self._ink_key = key
            self._lettering = QPixmap(self.size() * key[-1])
            self._lettering.setDevicePixelRatio(key[-1])
            self._lettering.fill(Qt.GlobalColor.transparent)
            with QPainter(self._lettering) as p:
                draw_heading(p, self.text(), QRectF(self.contentsRect()), self.ink,
                             center=bool(self.alignment() & Qt.AlignmentFlag.AlignHCenter))

    def paintEvent(self, event):
        self.prepare_lettering()
        with QPainter(self) as p:
            p.drawPixmap(0, 0, self._lettering)


def apply_theme(app: QApplication) -> None:
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    app.setStyle("Fusion")
    app.setFont(font(14))
    app.setWindowIcon(QIcon(str(ASSETS / "mark.png")))
    pal = QPalette()
    for key, value in {
        "Window": BG, "WindowText": TEXT, "Text": TEXT, "Base": FIELD, "AlternateBase": SURFACE,
        "Button": SURFACE, "ButtonText": TEXT, "Highlight": "#594932", "HighlightedText": TEXT,
        "ToolTipBase": SURFACE, "ToolTipText": TEXT, "Link": GOLD, "PlaceholderText": DIM,
    }.items():
        pal.setColor(getattr(QPalette.ColorRole, key), QColor(value))
    app.setPalette(pal)
    app.setStyleSheet(f"""
        QFrame#panel {{ background: {SURFACE}; border-radius: 14px; border: 2px solid {TEXT}; }}
        QFrame#scale {{ background: #040D0F; border-radius: 7px; border: 1px solid #41635C; }}
        QLabel#format {{
            background: #2C291D; color: {GOLD}; border: 1px solid #54452B;
            padding: 2px 7px; border-radius: 5px;
        }}
        QLabel#keycap {{
            background: {SURFACE}; color: {SUB}; border: 1px solid #36403B;
            border-radius: 5px; padding: 0 5px;
        }}
        QFrame#rule {{ background: {EDGE}; border: none; }}
        QToolTip {{ color: {TEXT}; background: #222E2B; border: 1px solid #47534B; padding: 6px; }}
        QLineEdit, QComboBox {{
            padding: 0 12px; border: 2px solid #819A94; border-radius: 9px;
            color: {TEXT}; background: {FIELD}; selection-background-color: #635438;
        }}
        QLineEdit:hover, QComboBox:hover {{ border-color: #65726B; }}
        QLineEdit:focus, QComboBox:focus {{ border-color: {GOLD}; }}
        QComboBox {{ padding-right: 24px; }}
        QComboBox::drop-down {{ width: 0; border: none; }}
        QComboBox QAbstractItemView, QMenu {{
            background: #071417; color: {TEXT}; border: 1px solid #ACCAC2;
            selection-color: {GOLD}; selection-background-color: #344745; outline: none; padding: 6px;
        }}
        QComboBox QAbstractItemView::item, QMenu::item {{ min-height: 32px; padding: 8px 18px; border-radius: 6px; }}
        QMenu::item:selected {{ background-color: #344745; color: {GOLD}; }}
        QMenu::separator {{height: 1px; background: {EDGE}; margin: 5px 8px;}}
        QTableView, QPlainTextEdit, QTextBrowser {{ background: transparent; border: none; outline: none; }}
        QHeaderView {{ background: #18211E; border: none; }}
        QHeaderView::section {{
            border: none; border-bottom: 1px solid {EDGE}; background: {SURFACE};
            padding: 0 8px; color: {DIM};
        }}
        QHeaderView::section:hover {{ color: {TEXT}; }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
        QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
        QScrollBar::handle {{ background: #44544D; border-radius: 3px; min-height: 32px; min-width: 32px; }}
        QScrollBar::handle:hover {{ background: #728277; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    """)


def layout(widget=None, *, horizontal=False, gap=0, margins=(0, 0, 0, 0)):
    box = (QHBoxLayout if horizontal else QVBoxLayout)(widget)
    box.setContentsMargins(*margins)
    box.setSpacing(gap)
    return box


class PageStack(QStackedWidget):
    """A hidden preview or tools page must not force scrolling on the active page."""

    def __init__(self, *pages):
        super().__init__()
        for page in pages:
            self.addWidget(page)
        self.currentChanged.connect(self._size_pages)
        self._size_pages(self.currentIndex())

    def heightForWidth(self, width):
        # QStackedLayout also counts hidden widgets with wrapped text, even when
        # their size policy is Ignored. Only the visible page needs vertical space.
        page = self.currentWidget()
        if page is None or not page.hasHeightForWidth():
            return -1
        margins = self.contentsMargins()
        height = page.heightForWidth(max(0, width - margins.left() - margins.right()))
        return max(height, page.minimumSizeHint().height()) + margins.top() + margins.bottom()

    def _size_pages(self, current):
        for i in range(self.count()):
            policy = QSizePolicy.Policy.Preferred if i == current else QSizePolicy.Policy.Ignored
            self.widget(i).setSizePolicy(policy, policy)


def panel() -> QFrame:
    frame = QFrame()
    frame.setObjectName("panel")
    frame.setFrameShape(QFrame.Shape.NoFrame)
    return frame


def rule(vertical=False) -> QFrame:
    line = QFrame()
    line.setObjectName("rule")
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    return line


def tint(widget: QWidget, color: str) -> None:
    palette = widget.palette()
    palette.setColor(QPalette.ColorRole.WindowText, QColor(color))
    widget.setPalette(palette)


def label(text="", size=14, color=TEXT, weight=400, *, mono=False, tracking=0, wrap=False,
          tabular=False) -> QLabel:
    w = QLabel()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setFont(font(size, weight, mono=mono, tracking=tracking, tabular=tabular))
    w.setWordWrap(wrap)
    w.setText(text)
    tint(w, color)
    return w


@lru_cache(maxsize=128)
def _vector(name: str, color: str) -> QSvgRenderer:
    ink = f'fill="{color}"' if name in ("play", "stop") else f'fill="none" stroke="{color}"'
    stroke = 1.25 if name in ("mouse", "auto", "reverse") else 5 if name in ("sustain", "short", "slide") else 1.8
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{ICONS[name]}" {ink} stroke-width="{stroke}" stroke-linecap="round" '
           'stroke-linejoin="round"/></svg>')
    return QSvgRenderer(svg.encode())


def glyph(p: QPainter, name: str, color: str, x: float, y: float, size: float) -> None:
    _vector(name, color).render(p, QRectF(x, y, size, size))


def symbol(name: str, color=SUB, size=18) -> QIcon:
    icon = QIcon()
    for dpr in (1, 2, 3):
        pix = QPixmap(size * dpr, size * dpr)
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        glyph(painter, name, color, 0, 0, size)
        painter.end()
        icon.addPixmap(pix)
    return icon


class Icon(QWidget):
    def __init__(self, name, color=SUB, size=20):
        super().__init__()
        self.name, self.color = name, color
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        p = QPainter(self)
        glyph(p, self.name, self.color, 0, 0, self.width())


class Indicator(QWidget):
    """A round status mark whose size and baseline do not depend on the typeface."""

    def __init__(self, color, *, halo=False):
        super().__init__()
        self.color = color
        self.halo = halo
        self.setFixedSize(13 if halo else 7, 14)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            center = QRectF(self.rect()).center()
            ink = QColor(self.color)
            if self.halo:
                glow = QColor(ink)
                glow.setAlpha(35)
                p.setBrush(glow)
                p.drawEllipse(center, 6.5, 6.5)
            p.setBrush(ink)
            p.drawEllipse(center, 3.25, 3.25)


def motion_allowed(widget):
    """Dialogs share the owner's motion policy, even while their owner is inactive."""
    if QApplication.applicationState() != Qt.ApplicationState.ApplicationActive:
        return False
    window = widget.window()
    while window is not None:
        motion = getattr(window, "motion", None)
        if motion is not None:
            return (motion.enabled and not window.live and not window.closing
                    and not motion.stage.live and not window.isMinimized())
        parent = window.parentWidget()
        window = parent.window() if parent else None
    return False


class Tween(QVariantAnimation):
    """A short visual transition that can reverse without snapping back."""

    def __init__(self, widget, duration=145):
        super().__init__(widget, duration=duration)
        self.amount = 0.
        self.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.valueChanged.connect(self.frame)

    def frame(self, value):
        if self.state() == self.State.Running and not motion_allowed(self.parent()):
            self.stop()
            value = self.endValue()
        self.amount = value
        self.parent().update()

    def move_to(self, target, *, start=None):
        self.stop()
        owner = self.parent()
        target = float(target)
        origin = self.amount if start is None else float(start)
        if origin == target or not (owner.isVisible() and motion_allowed(owner)):
            self.frame(target)
            return
        self.setStartValue(origin)
        self.setEndValue(target)
        self.start()


class Combo(QComboBox):
    def __init__(self, name: str, options: dict, width=150):
        super().__init__()
        self.setAccessibleName(name)
        self.setFont(font(14))
        self.setFixedSize(width, 40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.turn = Tween(self, 170)
        for value, title in options.items():
            self.addItem(title, value)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()

    def showPopup(self):
        super().showPopup()
        self.turn.move_to(self.view().isVisible())

    def hidePopup(self):
        super().hidePopup()
        self.turn.move_to(False)

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            p.translate(self.width() - 20, self.height() / 2)
            p.rotate(self.turn.amount * 180)
            glyph(p, "down", GOLD if self.turn.amount else SUB, -8, -8, 16)


class Button(QPushButton):
    """Native keyboard, focus and accessibility with the same paint at every DPI."""

    def __init__(self, text="", icon="", kind="secondary", *, height=40, width=0, tip="", size=14):
        super().__init__(text)
        self.icon_name, self.kind = icon, kind
        self.hover_amount = 0.
        self.hover_animation = QVariantAnimation(self, duration=145)
        self.hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.hover_animation.valueChanged.connect(self.hover_frame)
        if kind in ("primary", "secondary", "danger"):
            self.travel = Tween(self, 165)
            self.travel.setEasingCurve(QEasingCurve.Type.OutBack)
            self.released.connect(self.rebound_face)
        if kind == "scale":
            self.highlight = Tween(self, 135)
            self.toggled.connect(self.highlight.move_to)
        weight = {"primary": 650, "danger": 650, "ghost": 480, "scale": 550}.get(kind, 575)
        self.setFont(font(size, max(590, weight) if kind in ("link", "ghost") else 760, tabular=kind == "scale"))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(height)
        self.setAutoDefault(False)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setToolTip(tip)
        if not text and tip:
            self.setAccessibleName(tip)
        if width:
            self.setFixedWidth(width)
        if kind in ("nav", "segment", "scale", "mode"):
            self.setCheckable(True)

    def hover_frame(self, value):
        self.hover_amount = value
        self.update()

    def hover_to(self, target):
        self.hover_animation.stop()
        if not motion_allowed(self):
            self.hover_frame(target)
            return
        self.hover_animation.setStartValue(self.hover_amount)
        self.hover_animation.setEndValue(target)
        self.hover_animation.start()

    def rebound_face(self):
        self.travel.move_to(0, start=1)

    def enterEvent(self, event):
        self.hover_to(1.)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hover_to(0.)
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers():
            if not event.isAutoRepeat():
                self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def content_width(self):
        return ((22 if self.kind == "inline" else 0) + self.fontMetrics().horizontalAdvance(self.text())
                + (self.icon_size() if self.icon_name else 0)
                + (9 if self.icon_name and self.text() else 0))

    def icon_size(self):
        return 20 if self.height() >= 44 or not self.text() else 17

    def sizeHint(self):
        padding = 4 if self.kind == "inline" else 42 if self.height() >= 44 else 28
        return QSize(self.content_width() + padding if self.text() else self.height(), self.height())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hovered, pressed, active = self.underMouse(), self.isDown(), self.isChecked()
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if not self.isEnabled():
            p.setOpacity(.48)
        fg, bg, edge = TEXT, None, None
        if self.kind in ("primary", "danger"):
            danger = self.kind == "danger"
            fg = "#321713" if danger else DARK
            top, base = ("#FF7467", "#FF405A") if danger else ("#FFEC32", "#FFD400")
            g = QLinearGradient(0, 0, 0, rect.height())
            light = 100 + round(self.hover_amount * 7)
            g.setColorAt(0, QColor(top).lighter(light))
            g.setColorAt(1, QColor(base).lighter(light))
            bg = QColor(base) if pressed else g
            edge = "#FF8D6D" if danger else "#FFF27A"
        elif self.kind == "accent":
            fg, edge = GOLD, "#705B3E" if hovered else "#55472F"
            bg = QColor("#272219" if pressed else "#3A3022" if hovered else "#2B261E")
        elif self.kind == "scale":
            if active or self.highlight.amount:
                mix = self.highlight.amount
                fg = DARK if mix >= .55 else TEXT
                bg = QColor(GOLD)
                bg.setAlphaF(mix)
            elif pressed or hovered:
                fg, bg = TEXT, QColor("#22302C" if pressed else "#2C3833")
            else:
                fg = SUB
        elif self.kind in ("nav", "segment"):
            fg = GOLD if active else (TEXT if hovered else SUB)
            if self.kind == "nav":
                if active or hovered:
                    width = self.content_width() if active else self.content_width() * self.hover_amount
                    p.setPen(QPen(QColor(GOLD if active else DIM), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF((self.width() - width) / 2, self.height() - 1.5),
                               QPointF((self.width() + width) / 2, self.height() - 1.5))
            else:
                bg = QColor("#393127" if active else "#27332E" if hovered else SURFACE)
                edge = "#705B3E" if active else None
        elif self.kind == "inline":
            fg = GOLD if hovered else SUB
        elif self.kind == "shortcut":
            fg = TEXT if hovered else SUB
            bg = QColor(SURFACE).lighter(100 + round(self.hover_amount * 24))
        elif self.kind in ("ghost", "link"):
            fg = GOLD if self.kind == "link" else (TEXT if hovered else SUB)
            bg = QColor(181, 207, 193, round(self.hover_amount * 24)) if self.hover_amount else None
        else:
            bg = QColor("#071012" if pressed else "#101F22").lighter(100 + round(self.hover_amount * 60))
            edge = GOLD if hovered else "#788A82"
        if self.kind in ("primary", "secondary", "danger"):
            rect.adjust(0, 0, 0, -3)
            p.setPen(QPen(QColor(INK), 2))
            lip = "#F28A00" if self.kind == "primary" else "#B52434" if self.kind == "danger" else SCARLET
            p.setBrush(QColor(lip))
            p.drawRoundedRect(rect.translated(0, 3), 8, 8)
            rect.translate(0, 2 if pressed else self.travel.amount * 2)
        pill = self.kind == "nav"
        if bg:
            p.setPen(QPen(QColor(edge), 1) if edge else Qt.PenStyle.NoPen)
            p.setBrush(bg)
            radius = rect.height() / 2 if pill else 5 if self.kind == "scale" else 7
            p.drawRoundedRect(rect, radius, radius)
        if self.hasFocus() and self.window().testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange):
            p.setBrush(Qt.BrushStyle.NoBrush)
            invert = self.kind in ("primary", "danger") or (self.kind == "scale" and active)
            p.setPen(QPen(QColor(DARK if invert else GOLD), 1.5))
            focus_radius = (self.height() - 8) / 2 if pill else 5
            p.drawRoundedRect(rect.adjusted(3, 3, -3, -3), focus_radius, focus_radius)
        x = (self.width() - self.content_width()) / 2
        if self.kind == "inline":
            glyph(p, "down", fg, self.width() - 17, self.height() / 2 - 7, 14)
        if self.kind == "shortcut":
            x = 16
            glyph(p, "next", GOLD if hovered else DIM, self.width() - 34 + 3 * self.hover_amount,
                  self.height() / 2 - 8, 16)
        if pressed:
            p.translate(0, 1)
        elif self.kind in ("primary", "secondary", "danger"):
            p.translate(0, self.travel.amount)
        if self.icon_name:
            size = self.icon_size()
            glyph(p, self.icon_name, fg, x, (self.height() - size) / 2, size)
            x += size + 9
        p.setPen(QColor(fg))
        p.drawText(QRectF(x, -1.5, self.width() - x, self.height()), LEFT, self.text())
