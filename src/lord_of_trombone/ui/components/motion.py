"""Time-based display effects. Never delay input, move layouts, or change session data."""

from __future__ import annotations

from math import cos, pi, sin

from PySide6.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QObject,
    QPoint,
    QPointF,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QAction, QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QGraphicsEffect, QMenu, QWidget

from lord_of_trombone.ui.pages.console import Phase
from lord_of_trombone.ui.theme.art import sparkle
from lord_of_trombone.ui.theme.widgets import GOLD, MINT, SCARLET, TEXT, Tween, motion_allowed


class Reveal(QGraphicsEffect):
    """Transient compositing only. Widget geometry, keyboard focus and hit areas stay fixed."""

    def __init__(self, target, delay, duration, offset, scale=0., spring=False, minimum_opacity=0.):
        super().__init__(target)
        self.delay, self.duration = delay, duration
        self.offset, self.scale = offset, scale
        self.minimum_opacity = minimum_opacity
        self.curve = QEasingCurve(QEasingCurve.Type.OutBack if spring else QEasingCurve.Type.OutCubic)
        if spring:
            self.curve.setOvershoot(1.08)
        self.elapsed = 0
        target.setGraphicsEffect(self)

    def draw(self, painter):
        t = max(0., min(1., (self.elapsed - self.delay) / self.duration))
        if t == 0 and not self.minimum_opacity:
            return
        if t >= 1:
            self.drawSource(painter)
            return
        lag = 1 - self.curve.valueForProgress(t)
        opacity = min(1., t * 1.65)
        rect = self.sourceBoundingRect()
        origin = rect.center()
        pos = QPoint()
        pix = self.sourcePixmap(Qt.CoordinateSystem.LogicalCoordinates, pos)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, bool(self.scale))
        alpha = opacity * opacity * (3 - 2 * opacity)
        painter.setOpacity(self.minimum_opacity + alpha * (1-self.minimum_opacity))
        painter.translate(origin + self.offset * lag)
        painter.scale(1 - self.scale * lag, 1 - self.scale * lag)
        painter.translate(-origin)
        painter.drawPixmap(pos, pix)
        painter.restore()


class PanelMenu(QMenu):
    """Keep the native menu behavior. Only its highlight and gold trim move."""

    def __init__(self, owner):
        super().__init__(owner)
        self.trim = Tween(self, 170)
        self.cursor_y = Tween(self, 118)
        self.hovered.connect(self.follow_item)

    def showEvent(self, event):
        super().showEvent(event)
        self.trim.move_to(1, start=0)

    def follow_item(self, action):
        y = self.actionGeometry(action).center().y()
        if self.cursor_y.amount:
            self.cursor_y.move_to(y)
        else:
            self.cursor_y.frame(y)

    def hideEvent(self, event):
        self.trim.stop()
        self.cursor_y.stop()
        self.cursor_y.frame(0.)
        super().hideEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(GOLD), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x = self.width() - 10.
            p.drawLine(QPointF(x, 2.), QPointF(x - (x - 10)*self.trim.amount, 2.))
            if self.activeAction() and self.cursor_y.amount:
                y = self.cursor_y.amount
                p.drawLine(QPointF(4., y - 7), QPointF(4., y + 7))


class DialogTransition(QVariantAnimation):
    """Own one temporary effect per visible panel and release it on interruption."""

    def __init__(self, owner):
        super().__init__(owner)
        self.panels = {}
        self.setStartValue(0.)
        self.setEndValue(1.)
        self.valueChanged.connect(self.advance)
        self.finished.connect(self.finish)

    def reveal(self, panels, *, direction=0):
        self.finish()
        if not motion_allowed(self.parent()):
            return
        duration = 155 if direction else 205
        offset = QPointF(direction * 12, 0) if direction else QPointF(0, 11)
        for panel in panels:
            if not panel.isHidden() and panel.graphicsEffect() is None:
                delay = min(2, len(self.panels)) * 32
                self.panels[panel] = Reveal(panel, delay, duration, offset, minimum_opacity=.65 if direction else .5)
        if self.panels:
            self.setDuration(duration + delay)
            self.start()

    def advance(self, value):
        if not motion_allowed(self.parent()):
            self.finish()
            return
        for effect in self.panels.values():
            effect.elapsed = value * self.duration()
            effect.update()

    def finish(self):
        self.stop()
        for panel in self.panels:
            panel.setGraphicsEffect(None)
        self.panels.clear()


class Fanfare(QWidget):
    """Short arc of ink and gold on either side of the result, clear of the grade figures."""

    def __init__(self, stage):
        super().__init__(stage)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.progress = 0.
        self.hide()

    def paintEvent(self, event):
        t = self.progress
        w, h = self.width(), self.height()
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            # Fan out through the gap below the boards. A narrow spray follows
            # the central gutter, clear of the score, caption and judgment counts.
            for i in range(42):
                u = (t - (i % 5) * .023) / .9
                if not 0 < u < 1:
                    continue
                side = -1 if i % 2 else 1
                spread = .09 + .38 * ((i*7)%17)/16
                spread_y = .18 + .16 * ((i*11)%13)/12
                if i < 10:
                    spread, spread_y = .008 + .009*(i%4)/3, .45 + .36*(i%5)/4
                x = .5 + side * spread * (1 - (1-u)**2)
                y = .955 - spread_y * 4*u*(1-u) + .137*u
                p.save()
                p.translate(x*w, y*h)
                p.setOpacity(min(1., (1-u)*2.3))
                p.rotate(i*25 + side*190*u)
                color = (GOLD, TEXT, SCARLET, GOLD, MINT)[i % 5]
                size = min(w, h) * (.008 + .01 * (i % 3)) * (1 - u*.4)
                if i % 3 == 0:
                    sparkle(p, 0, 0, size, color)
                else:
                    p.setPen(QPen(QColor(color), max(1.5, size*.44), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(0, -size*.65), QPointF(0, size*.65))
                p.restore()


class Motion(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.stage = window.home.stage
        self.fanfare = Fanfare(self.stage)
        self.time = 0.
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=33, timerType=Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.intro_pending = True
        self.effects = {}
        self.entrance = self.animation(self.reveal_frame, self.finish_entrance)
        self.celebration = self.animation(self.result_frame, self.finish_result)
        self.last_result = None
        self.enabled = True
        self.reduce_action = QAction("减少动效（本次）", self, checkable=True)
        self.reduce_action.toggled.connect(self.preference)
        self.hints = QApplication.styleHints()
        self.accessibility = self.hints.accessibility()
        self.accessibility.motionPreferenceChanged.connect(self.preference)
        window.catalog.preview_state.connect(self.preview_transition)
        self.preference()

    def animation(self, frame, finish):
        anim = QVariantAnimation(self)
        anim.setStartValue(0.)
        anim.setEndValue(1.)
        anim.valueChanged.connect(frame)
        anim.finished.connect(finish)
        return anim

    def preference(self):
        reduced = self.accessibility.motionPreference() == Qt.MotionPreference.ReducedMotion
        self.reduce_action.setEnabled(not reduced)
        self.reduce_action.setText("系统已减少动效" if reduced else "减少动效（本次）")
        self.set_enabled(not (reduced or self.reduce_action.isChecked()))

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.stage.motion_enabled = enabled
        if not enabled:
            self.intro_pending = False
            self.pause()
        self.sync()

    def show(self):
        if self.intro_pending and self.enabled:
            self.intro_pending = False
            self.stage.prepare_opening()
            header = self.window.header
            self.effects[header.brand] = Reveal(header.brand, 0, 375, QPointF(-22, -5), .048, True)
            for i, button in enumerate([*header.tabs.buttons(), header.help]):
                self.effects[button] = Reveal(button, 58 + i*43, 285, QPointF(0, -12), .035, True)
            viewport = self.window.viewport
            self.effects[viewport] = Reveal(viewport, 158, 330, QPointF(0, 19))
            self.entrance.setDuration(488)
            self.entrance.start()
        self.sync()

    def reveal_frame(self, value):
        for effect in self.effects.values():
            effect.elapsed = value * self.entrance.duration()
            effect.update()

    def finish_entrance(self):
        self.entrance.stop()
        for widget in self.effects:
            widget.setGraphicsEffect(None)
        self.effects.clear()

    def change_page(self, direction):
        self.finish_entrance()
        if not self.running:
            return
        viewport = self.window.viewport
        self.effects[viewport] = Reveal(viewport, 0, 195, QPointF(direction * 16, 0), minimum_opacity=.56)
        self.entrance.setDuration(195)
        self.entrance.start()

    def preview_transition(self, opened):
        # A shortcut from home already animates this viewport. Do not nest effects.
        if self.window.catalog.isVisible() and not self.effects:
            self.change_page(1 if opened else -1)

    @property
    def running(self):
        w = self.window
        return (self.enabled and w.isVisible() and w.isActiveWindow() and not w.isMinimized()
                and not w.live and not w.closing and not w.home.stage.live)

    def sync(self):
        w = self.window
        if not self.running:
            if self.timer.isActive() or (self.effects and (w.live or w.closing)):
                self.pause()
            return
        self.stage.motion_enabled = True
        if not self.timer.isActive():
            self.clock.start()
            self.timer.start()
        completed = w.phase == self.stage.phase == Phase.DONE and w.progress and w.progress.complete
        if not completed:
            self.last_result = None
        if not completed or not self.stage.results.isVisible():
            self.finish_result()
        elif w.progress is not self.last_result:
            self.last_result = w.progress
            self.celebration.setDuration(940 if w.progress.perfect else 550)
            self.celebration.start()
            self.result_frame(0.)

    def pause(self):
        self.timer.stop()
        self.finish_entrance()
        self.finish_result()
        self.stage.motion_enabled = False
        self.stage.settle_pointer()
        self.window.header.brand.beat = 0.
        self.window.header.brand.update()

    def tick(self):
        if not self.running:
            self.pause()
            return
        seconds = min(100, self.clock.restart()) / 1000.
        # The transition already requests its own frames. Avoid rendering it
        # a second time in between two animation steps on high-DPI displays.
        if self.effects:
            return
        self.time += seconds
        pulse = (self.time + 5.35) % 6.8
        self.window.header.brand.beat = sin(pi * pulse / .56)**2 if pulse < .56 else 0.
        self.stage.bob = 2.3 * (1 - cos(self.time * 4.2))
        self.window.update(self.window.rect().adjusted(0, self.window.caption_bar.height(), 0, 0))

    def result_frame(self, value):
        t = min(1., value * self.celebration.duration() / 510)
        self.stage.results.roll(1 - (1-t)**3)
        if self.last_result and self.last_result.perfect:
            self.fanfare.setGeometry(self.stage.rect())
            self.fanfare.progress = value
            self.fanfare.show()
            self.fanfare.lower()
            self.fanfare.update()

    def finish_result(self):
        self.celebration.stop()
        self.stage.results.roll(1.)
        self.fanfare.hide()
