"""The custom title strip. Qt's window manager still owns moving and sizing."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QRegion
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from lord_of_trombone.core.cli import APP_NAME
from lord_of_trombone.ui.theme.art import crown
from lord_of_trombone.ui.theme.widgets import GOLD, INK, LEFT, SCARLET, TEXT, Button, font, layout

_BORDER = 5
_CORNER = 13
_FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowSystemMenuHint
          | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowCloseButtonHint)


def resize_edges(point, size):
    """Keep the long grab areas thin, with wider targets for diagonal moves."""
    x, y = point.x(), point.y()
    w, h = size.width(), size.height()
    edges = Qt.Edge(0)
    if not (0 <= x < w and 0 <= y < h) or min(x, y, w - x - 1, h - y - 1) >= _BORDER:
        return edges
    if x < _CORNER:
        edges |= Qt.Edge.LeftEdge
    elif x >= w - _CORNER:
        edges |= Qt.Edge.RightEdge
    if y < _CORNER:
        edges |= Qt.Edge.TopEdge
    elif y >= h - _CORNER:
        edges |= Qt.Edge.BottomEdge
    return edges


_CURSORS = {
    Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor,
    Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
    Qt.Edge.TopEdge | Qt.Edge.LeftEdge: Qt.CursorShape.SizeFDiagCursor,
    Qt.Edge.BottomEdge | Qt.Edge.RightEdge: Qt.CursorShape.SizeFDiagCursor,
    Qt.Edge.TopEdge | Qt.Edge.RightEdge: Qt.CursorShape.SizeBDiagCursor,
    Qt.Edge.BottomEdge | Qt.Edge.LeftEdge: Qt.CursorShape.SizeBDiagCursor,
}


class ResizeRim(QWidget):
    """Only the perimeter takes mouse events, even over child scroll areas."""

    def __init__(self, window):
        super().__init__(window)
        self.setMouseTracking(True)

    def fit(self):
        window = self.window()
        if window.isMaximized() or window.isFullScreen():
            self.hide()
            return
        self.setGeometry(window.rect())
        inner = self.rect().adjusted(_BORDER, _BORDER, -_BORDER, -_BORDER)
        self.setMask(QRegion(self.rect()) - QRegion(inner))
        self.show()
        self.raise_()

    def mouseMoveEvent(self, event):
        edges = resize_edges(event.position().toPoint(), self.size())
        self.setCursor(_CURSORS.get(edges, Qt.CursorShape.ArrowCursor))

    def mousePressEvent(self, event):
        edges = resize_edges(event.position().toPoint(), self.size())
        if event.button() == Qt.MouseButton.LeftButton and edges:
            self.window().windowHandle().startSystemResize(edges)
        else:
            event.ignore()


class CaptionButton(Button):
    def __init__(self, role, title):
        super().__init__(height=34, width=46, tip=title)
        self.role = role
        # A title button must never become the default action on Enter.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if not self.isEnabled():
                p.setOpacity(.45)
            close = self.role == "close"
            lift = self.hover_amount if not self.isDown() else -1.5
            p.translate(self.width() * .5, self.height() * .5 - lift)
            p.save()
            p.shear(-.22, 0)
            r = QRectF(-18, -11, 36, 21)
            p.setPen(QPen(QColor(INK), 2))
            p.setBrush(QColor("#AE1430" if close else "#245D5D"))
            p.drawRoundedRect(r.translated(0, 2), 5, 5)
            face = QColor(SCARLET if close else "#102D30")
            face = face.lighter(100 + round((25 if close else 65) * self.hover_amount))
            p.setBrush(face)
            p.drawRoundedRect(r, 5, 5)
            p.restore()
            color = GOLD if self.underMouse() and not close else TEXT
            p.setPen(QPen(QColor(color), 2.1, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            if close:
                p.drawLine(-5, -5, 5, 5)
                p.drawLine(-5, 5, 5, -5)
            elif self.role == "minimize":
                p.drawLine(-6, 2, 6, 2)
            elif self.window().isMaximized():
                p.drawRect(QRectF(-2, -6, 9, 8))
                p.setBrush(face)
                p.drawRect(QRectF(-6, -2, 9, 8))
            else:
                p.drawRect(QRectF(-5.5, -5, 11, 10))


class CaptionBar(QWidget):
    def __init__(self, window, *, dialog=False):
        super().__init__(window)
        self.dialog = dialog
        self.rim = ResizeRim(window)
        self.press = None
        self.setAccessibleName("标题栏")
        row = layout(self, horizontal=True, margins=(0, 0, 0 if dialog else 8, 0))
        if dialog:
            # Dialog titles, icons and edition badges are draggable too.
            plate = QWidget()
            plate.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.content = layout(plate, horizontal=True, gap=12, margins=(0, 0, 10, 0))
            row.addWidget(plate, 1)
            self.minimize = None
        else:
            self.setFixedHeight(34)
            row.addStretch()
            self.minimize = CaptionButton("minimize", "最小化")
            self.minimize.clicked.connect(window.showMinimized)
            row.addWidget(self.minimize)
        self.maximize = CaptionButton("maximize", "最大化")
        self.maximize.clicked.connect(self.toggle)
        row.addWidget(self.maximize)
        self.dismiss = CaptionButton("close", "关闭")
        self.dismiss.setToolTip("关闭   Esc" if dialog else "关闭   Alt+F4")
        self.dismiss.clicked.connect(window.reject if dialog else window.close)
        row.addWidget(self.dismiss)
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.WindowStateChange, QEvent.Type.Show, QEvent.Type.Resize):
            self.rim.fit()
            title = "还原" if watched.isMaximized() else "最大化"
            if title != self.maximize.toolTip():
                self.maximize.setToolTip(title)
                self.maximize.setAccessibleName(title)
                self.maximize.update()
        return False

    def toggle(self):
        window = self.window()
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()

    def mouseDoubleClickEvent(self, event):
        self.press = None
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press = event.globalPosition()

    def mouseReleaseEvent(self, event):
        self.press = None

    def mouseMoveEvent(self, event):
        # Wait for a drag so two stationary clicks can still toggle maximize.
        if self.press is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return
        current = event.globalPosition()
        if (current - self.press).manhattanLength() < QApplication.startDragDistance():
            return
        window = self.window()
        anchor = window.mapFromGlobal(self.press)
        self.press = None
        if window.isMaximized():
            fraction = anchor.x() / window.width()
            window.showNormal()
            window.move((current - QPointF(fraction * window.width(), anchor.y())).toPoint())
        window.windowHandle().startSystemMove()

    def paintEvent(self, event):
        if self.dialog:
            return
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(self.rect(), QColor("#041B1D"))
            crown(p, 15, 11, .61)
            p.setFont(font(13, 740, tracking=.25))
            p.setPen(QColor(TEXT))
            p.drawText(self.rect().adjusted(43, -1, 0, 0), LEFT, APP_NAME)
            p.setPen(QPen(QColor("#428180"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for i in range(-2, 3):
                x = self.width() // 2 + 6 * i
                p.drawLine(x + 1, 14, x - 1, 20)


class FrameWindow(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.Window | _FLAGS | Qt.WindowType.WindowMinimizeButtonHint)
        self.caption_bar = CaptionBar(self)


class FrameDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Dialog | _FLAGS)
        self.caption_bar = CaptionBar(self, dialog=True)
