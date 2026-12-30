"""Game menu silhouettes, identity and procedural print textures."""

from __future__ import annotations

from functools import lru_cache
from math import hypot, pi, sin
from zlib import crc32

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import QWidget

from lord_of_trombone.ui.theme.widgets import GOLD, INK, TEXT, font, text_path


def sparkle(p, x, y, r, ink=TEXT):
    path = QPainterPath(QPointF(x, y - r))
    path.quadTo(x + r * .13, y - r * .14, x + r, y)
    path.quadTo(x + r * .13, y + r * .14, x, y + r)
    path.quadTo(x - r * .13, y + r * .14, x - r, y)
    path.quadTo(x - r * .13, y - r * .14, x, y - r)
    p.fillPath(path, QColor(ink))


def backdrop(size: QSize, scale: float) -> QPixmap:
    """Radial half-tone print rendered at display density. Cache on each window."""
    w, h = size.width(), size.height()
    pix = QPixmap(size * scale)
    pix.setDevicePixelRatio(scale)
    pix.fill(QColor("#069990"))
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        burst = QRadialGradient(w * .515, h * .49, max(w * .69, h * .89))
        for t, c in ((0, "#46F0D1"), (.46, "#0BD6C3"), (.78, "#00ADA8"), (1, "#007C83")):
            burst.setColorAt(t, QColor(c))
        p.fillRect(QRectF(0, 0, w, h), burst)
        pitch = max(9., min(w, 1.52 * h) / 88)
        p.setBrush(QColor(0, 59, 66, 115))
        for dx in range(int(.37 * w / pitch) + 1):
            for dy in range(int(.46 * h / pitch) + 1):
                x, y = (dx + .5 * (dy % 2)) * pitch, dy * pitch
                f = 1 - x / (.36 * w) - y / (.44 * h)
                if f <= .05:
                    break
                r = pitch * .44 * f ** .76
                for px in (x, w - x):
                    for py in (y, h - y):
                        p.drawEllipse(QPointF(px, py), r, r)
    return pix


@lru_cache(maxsize=1)
def rays():
    path = QPainterPath()
    for i in range(20):
        ray = QPolygonF([QPointF(), QPointF(1, -.08), QPointF(1, .06 if i % 3 else .105)])
        path.addPolygon(QTransform().rotate((i+1)*18).map(ray))
        path.closeSubpath()
    # Rasterize the low-contrast spokes just once. Transforming the whole
    # antialiased path every frame is expensive on the Qt software renderer.
    stamp = QPixmap(1152, 1152)
    stamp.fill(Qt.GlobalColor.transparent)
    with QPainter(stamp) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(stamp.width()/2, stamp.height()/2)
        p.scale(stamp.width(), stamp.height())
        p.fillPath(path, QColor(0, 88, 94, 40))
    return stamp


def draw_burst(p, w, h, seconds):
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.save()
    p.translate(.52 * w, .48 * h)
    p.rotate(seconds * 1.15)
    stamp = rays()
    k = hypot(w, h) * 1.05 / stamp.width()
    p.scale(k, k)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawPixmap(-stamp.width()//2, -stamp.height()//2, stamp)
    p.restore()
    stars = ((.025, .81, .013), (.938, .265, .019), (.962, .29, .008),
             (.44, .916, .015), (.49, .874, .007), (.162, .19, .011))
    for i, (x, y, r) in enumerate(stars):
        # A glint grows and falls back over a short part of each star's cycle.
        t = (seconds / (3.4 + i*.31) + i*.38) % 1
        glint = sin(pi * t / .32) ** 2 if t < .32 else 0.
        p.save()
        p.translate(x*w, y*h)
        p.rotate(19 * glint)
        size = min(w, h) * r * (.80 + .44 * glint)
        sparkle(p, 0, 0, size)
        p.restore()


def sticker(p, path, ink, thickness, depth):
    p.setPen(QPen(QColor(INK), thickness, Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QColor(INK))
    p.drawPath(path.translated(0, depth))
    p.drawPath(path)
    p.fillPath(path, QColor(ink))


def crown(p, x, y, scale):
    p.save()
    p.translate(x, y)
    p.scale(scale, scale)
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(a, b) for a, b in (
        (1, 4), (10, 10), (16, 0), (22, 10), (31, 4), (27, 19), (5, 19), (1, 4))]))
    sticker(p, path, GOLD, 5, 2)
    sparkle(p, 16, 12, 4.5, INK)
    p.restore()


def mark(size=256):
    """Draw the original high-contrast application icon at native resolution."""
    icon = QPixmap(size, size)
    icon.fill(Qt.GlobalColor.transparent)
    with QPainter(icon) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 128, size / 128)
        p.setBrush(QColor(INK))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(0, 0, 128, 128), 27, 27)
        p.setBrush(QColor("#03C7BA"))
        p.drawRoundedRect(QRectF(6, 6, 116, 116), 23, 23)
        p.translate(64, 64)
        p.rotate(-13)
        p.translate(-64, -64)
        crown(p, 25, 14, 1.42)
        tube = QPainterPath(QPointF(30, 96))
        tube.lineTo(96, 96)
        tube.arcTo(QRectF(85, 74, 22, 22), -90, 180)
        tube.lineTo(29, 74)
        tube.arcTo(QRectF(18, 52, 22, 22), -90, -180)
        tube.lineTo(65, 52)
        tube.moveTo(43, 52)
        tube.lineTo(43, 96)
        for col, thick in ((INK, 16), (GOLD, 8)):
            p.setPen(QPen(QColor(col), thick, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.strokePath(tube, p.pen())
        horn = QPainterPath(QPointF(59, 48))
        horn.quadTo(86, 48, 98, 32)
        horn.lineTo(98, 72)
        horn.quadTo(86, 56, 59, 56)
        sticker(p, horn, GOLD, 7, 0)
    return icon


class Wordmark(QWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Lord of Trombone")
        self.beat = 0.
        self._cache_key = None

    def paintEvent(self, event):
        key = self.size(), self.devicePixelRatioF()
        k = min(self.width() / 318, self.height() / 134)
        if self._cache_key != key:
            self._cache_key = key
            self._wordmark = QPixmap(self.size() * key[1])
            self._wordmark.setDevicePixelRatio(key[1])
            self._wordmark.fill(Qt.GlobalColor.transparent)
            self.render_mark(k)
        with QPainter(self) as p:
            if self.beat:
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.translate(0, -2.6 * k * self.beat)
            p.drawPixmap(0, 0, self._wordmark)
            if self.beat:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                sparkle(p, 66*k, (self.height()-118*k)/2 + 21*k, 10*k*self.beat)

    def render_mark(self, k):
        with QPainter(self._wordmark) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(0, (self.height() - 118 * k) / 2)
            p.scale(k, k)
            p.translate(13, 40)
            p.rotate(-4)
            p.shear(-.2, 0)

            def lettering(word, x, y, w, h, ink):
                path = text_path(word, font(100, 1000, tracking=-4))
                box = path.boundingRect()
                shape = QTransform().translate(x, y).scale(w / box.width(), h / box.height())
                shape.translate(-box.left(), -box.top())
                sticker(p, shape.map(path), ink, 8, 4)

            sweep = QPainterPath(QPointF(13, 72))
            sweep.quadTo(132, 55, 278, 68)
            sweep.lineTo(263, 78)
            sweep.quadTo(154, 64, 13, 72)
            sticker(p, sweep, GOLD, 6, 2)
            crown(p, 22, -15, 1.16)
            lettering("Lord of", 69, -20, 119, 29, TEXT)
            lettering("Trombone", 4, 11, 273, 51, GOLD)
            for i in range(3):
                p.save()
                p.translate(280, 29)
                p.rotate(i * 39 - 48)
                ray = QPainterPath()
                ray.addPolygon(QPolygonF([QPointF(4, 0), QPointF(22, -5), QPointF(22, 4), QPointF(4, 0)]))
                sticker(p, ray, GOLD, 4, 1)
                p.restore()


@lru_cache(maxsize=192)
def sleeve(reference: str, size: int, scale: float) -> QPixmap:
    """A stable abstract motif, no file or network access during row painting."""
    seed = crc32(reference.encode("utf-8", "replace"))
    palette = (
        ("#FF6334", "#FFE5A4", "#281B14"), ("#F0B642", "#0F3C38", "#FFF1BC"),
        ("#8FC6BB", "#153A39", "#F7E9BA"), ("#262A42", "#FDAFA0", "#E75B37"),
        ("#F1E2BF", "#D24C23", "#2C3730"), ("#264F57", "#FAB84B", "#FFF0BF"),
        ("#BE3E32", "#FAB76B", "#351F23"), ("#ABADC9", "#2C3155", "#FDE6AE"),
    )
    paper, primary, secondary = (QColor(c) for c in palette[seed % len(palette)])
    pix = QPixmap(round(size * scale), round(size * scale))
    pix.setDevicePixelRatio(scale)
    pix.fill(Qt.GlobalColor.transparent)
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 36, size / 36)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, 36, 36), 2.8, 2.8)
        p.setClipPath(path)
        p.fillPath(path, paper)
        p.translate(18, 18)
        p.setPen(Qt.PenStyle.NoPen)
        motif = (seed >> 8) % 6
        if motif == 0:
            # A low sun over waves of sound.
            p.setBrush(primary)
            p.drawEllipse(QPointF(6, -5), 10, 10)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(secondary, 1.5))
            for i in range(10):
                y = 4 + 3 * i
                curve = QPainterPath(QPointF(-25, y))
                curve.cubicTo(-7, y - 20, 8, y + 12, 25, y - 10)
                p.drawPath(curve)
        elif motif == 1:
            p.rotate(-22)
            for i in range(5):
                x = i * 8 - 17
                p.fillRect(QRectF(x, -27, 4, 56), primary)
            p.setBrush(secondary)
            p.drawEllipse(QPointF(4, -2), 9, 9)
        elif motif == 2:
            for i in range(8, 0, -1):
                p.setBrush(secondary if i == 1 else primary if i % 2 else paper)
                p.drawEllipse(QPointF(-5, 7), 3.5 * i, 3.5 * i)
        elif motif == 3:
            for i in range(4):
                p.setBrush(primary if i % 2 else secondary)
                p.drawPie(QRectF(-17, -17, 34, 34), 0, 88 * 16)
                p.rotate(90)
            p.setBrush(paper)
            p.drawEllipse(QPointF(), 5, 5)
        elif motif == 4:
            p.translate(-5, 3)
            p.setPen(QPen(primary, 2))
            for i in range(20):
                p.rotate(18)
                p.drawLine(QPointF(5, 0), QPointF(28, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(secondary)
            p.drawEllipse(QPointF(8, -7), 7, 7)
        else:
            p.rotate(23)
            for i in range(5):
                p.setBrush(primary if i % 2 else secondary)
                p.drawRoundedRect(QRectF(i * 8 - 19, -11 + ((seed >> i) % 7), 5, 23), 2.5, 2.5)
    return pix
