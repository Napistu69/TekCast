"""Seek bar: played part, chapter ticks, A/B loop markers, and a hover tip with the time and chapter name."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from ..core.timefmt import fmt_time
from .theme.manager import manager


class SeekBar(QWidget):
    seek_requested = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.duration = 0.0
        self.position = 0.0
        self.chapters: list = []          # engine Chapter objects
        self.a: float | None = None
        self.b: float | None = None
        self._hover_x: float | None = None
        self._dragging = False
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName("Seek bar")
        self.setFocusPolicy(Qt.NoFocus)

    def sizeHint(self) -> QSize:
        return QSize(400, round(manager().base_px * 1.9))

    def minimumSizeHint(self) -> QSize:
        return QSize(80, round(manager().base_px * 1.9))

    # geometry
    def _groove(self) -> QRectF:
        m = round(manager().base_px * 0.6)
        h = max(4.0, manager().base_px * 0.32)
        return QRectF(m, (self.height() - h) / 2, max(1, self.width() - 2 * m), h)

    def x_for(self, t: float) -> float:
        g = self._groove()
        return g.left() + (g.width() * (t / self.duration) if self.duration > 0 else 0)

    def time_at(self, x: float) -> float:
        g = self._groove()
        if self.duration <= 0:
            return 0.0
        return max(0.0, min(self.duration, (x - g.left()) / g.width() * self.duration))

    def chapter_at(self, t: float):
        cur = None
        for c in self.chapters:
            if c.time <= t + 1e-6:
                cur = c
        return cur

    def set_state(self, position: float, duration: float):
        self.position, self.duration = position, duration
        self.update()

    def set_loop(self, a, b):
        self.a, self.b = a, b
        self.update()

    def set_chapters(self, chapters):
        self.chapters = list(chapters)
        self.update()

    # paint
    def paintEvent(self, ev):
        th = manager().theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = self._groove()
        r = g.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 38))
        p.drawRoundedRect(g, r, r)
        if self.a is not None and self.duration > 0:
            xa = self.x_for(self.a)
            xb = self.x_for(self.b) if self.b is not None else self.x_for(self.position)
            loop = QColor(th.action)
            loop.setAlpha(90)
            p.setBrush(loop)
            p.drawRect(QRectF(min(xa, xb), g.top() - 2, abs(xb - xa), g.height() + 4))
        if self.duration > 0:
            played = QRectF(g.left(), g.top(), max(0.0, self.x_for(self.position) - g.left()), g.height())
            p.setBrush(QColor(th.accent_fg))
            p.drawRoundedRect(played, r, r)
        if self._hover_x is not None and self.duration > 0:
            hv = QColor(th.text)
            hv.setAlpha(60)
            p.setBrush(hv)
            p.drawRoundedRect(QRectF(g.left(), g.top(), max(0.0, self._hover_x - g.left()), g.height()), r, r)
        # chapter ticks
        tick = QColor(th.text)
        tick.setAlpha(210)
        for c in self.chapters:
            if c.time <= 0.01 or self.duration <= 0:
                continue
            x = self.x_for(c.time)
            p.setBrush(tick)
            p.drawRect(QRectF(x - 1, g.top() - 3, 2, g.height() + 6))
        # A / B markers
        f = manager().ui_font(0.72, 700)
        p.setFont(f)
        for t, name in ((self.a, "A"), (self.b, "B")):
            if t is None or self.duration <= 0:
                continue
            x = self.x_for(t)
            p.setBrush(QColor(th.action))
            path = QPainterPath()
            path.moveTo(QPointF(x - 5, g.top() - 9))
            path.lineTo(QPointF(x + 5, g.top() - 9))
            path.lineTo(QPointF(x, g.top() - 2))
            path.closeSubpath()
            p.drawPath(path)
            p.setPen(QColor(th.action))
            p.drawText(QRectF(x - 8, g.bottom() + 1, 16, 12), Qt.AlignCenter, name)
            p.setPen(Qt.NoPen)
        # knob
        if self.duration > 0:
            x = self.x_for(self.position)
            p.setBrush(QColor(th.text))
            p.drawEllipse(QPointF(x, g.center().y()), g.height() * 1.15, g.height() * 1.15)
        p.end()

    # mouse
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.duration > 0:
            self._dragging = True
            self.seek_requested.emit(self.time_at(e.position().x()))

    def mouseMoveEvent(self, e):
        x = e.position().x()
        self._hover_x = x
        if self._dragging:
            self.seek_requested.emit(self.time_at(x))
        if self.duration > 0:
            t = self.time_at(x)
            c = self.chapter_at(t)
            tip = fmt_time(t) + (f"  ·  {c.label()}" if c is not None else "")
            QToolTip.showText(e.globalPosition().toPoint(), tip, self)
        self.update()

    def hover_text(self, x: float) -> str:
        t = self.time_at(x)
        c = self.chapter_at(t)
        return fmt_time(t) + (f"  ·  {c.label()}" if c is not None else "")

    def mouseReleaseEvent(self, e):
        self._dragging = False

    def leaveEvent(self, e):
        self._hover_x = None
        self.update()
