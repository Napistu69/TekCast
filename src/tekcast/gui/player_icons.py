"""Extra line icons for the player, drawn on the glass kit's 24x24 grid and registered into its icon table
(so the shared theme/ folder stays an unchanged copy)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainterPath

from .theme import icons as kit


def _stop(p):
    kit._rrect(p, 6.5, 6.5, 11, 11, 1.5)


def _prev(p):
    kit._line(p, 6, 6, 6, 18)
    kit._poly(p, [(18, 6), (9, 12), (18, 18)], True)


def _next(p):
    kit._line(p, 18, 6, 18, 18)
    kit._poly(p, [(6, 6), (15, 12), (6, 18)], True)


def _frame_back(p):
    kit._poly(p, [(14, 7), (8, 12), (14, 17)])
    kit._line(p, 17, 7, 17, 17)


def _frame_fwd(p):
    kit._poly(p, [(10, 7), (16, 12), (10, 17)])
    kit._line(p, 7, 7, 7, 17)


def _fullscreen(p):
    for (x, y, dx, dy) in ((4.5, 4.5, 1, 1), (19.5, 4.5, -1, 1), (4.5, 19.5, 1, -1), (19.5, 19.5, -1, -1)):
        kit._poly(p, [(x, y + 5 * dy), (x, y), (x + 5 * dx, y)])


def _camera(p):
    kit._rrect(p, 3.5, 7, 17, 12, 2.5)
    kit._poly(p, [(8.5, 7), (10, 4.5), (14, 4.5), (15.5, 7)])
    p.drawEllipse(QPointF(12, 13), 3.3, 3.3)


def _subtitles(p):
    kit._rrect(p, 3.5, 5.5, 17, 13, 2.5)
    kit._line(p, 7, 11, 11, 11)
    kit._line(p, 13, 11, 17, 11)
    kit._line(p, 7, 14.5, 14, 14.5)


def _audio(p):
    path = QPainterPath(QPointF(4.5, 15))
    path.lineTo(QPointF(4.5, 12))
    path.cubicTo(QPointF(4.5, 2.5), QPointF(19.5, 2.5), QPointF(19.5, 12))
    path.lineTo(QPointF(19.5, 15))
    p.drawPath(path)
    kit._rrect(p, 3.5, 13, 4, 6, 1.5)
    kit._rrect(p, 16.5, 13, 4, 6, 1.5)


def _loop(p):
    path = QPainterPath(QPointF(5, 13))
    path.arcTo(QRectF(5, 6, 14, 12), 180, -180)
    p.drawPath(path)
    kit._poly(p, [(16.5, 9.5), (19, 12), (21.5, 9.5)])
    path2 = QPainterPath(QPointF(19, 12))
    path2.arcTo(QRectF(5, 6, 14, 12), 0, -180)
    p.drawPath(path2)


def _playlist(p):
    for y in (7, 12, 17):
        kit._line(p, 4, y, 14, y)
    kit._poly(p, [(17, 10), (21, 13), (17, 16)], True)


def _speed(p):
    path = QPainterPath(QPointF(4.5, 17))
    path.arcTo(QRectF(4.5, 6, 15, 15), 180, -180)
    p.drawPath(path)
    kit._line(p, 12, 13.5, 16, 9)


def _shuffle(p):
    kit._poly(p, [(4, 7), (8, 7), (16, 17), (20, 17)])
    kit._poly(p, [(4, 17), (8, 17), (16, 7), (20, 7)])
    kit._poly(p, [(17.5, 4.5), (20, 7), (17.5, 9.5)])
    kit._poly(p, [(17.5, 14.5), (20, 17), (17.5, 19.5)])


def _repeat(p):
    kit._poly(p, [(5, 11), (5, 8), (18, 8)])
    kit._poly(p, [(15.5, 5.5), (18, 8), (15.5, 10.5)])
    kit._poly(p, [(19, 13), (19, 16), (6, 16)])
    kit._poly(p, [(8.5, 13.5), (6, 16), (8.5, 18.5)])


def _chapters(p):
    kit._line(p, 4, 12, 20, 12)
    for x in (6, 11, 17):
        kit._line(p, x, 8.5, x, 15.5)


def _cast(p):  # microphone with waves: TekCast's glyph
    kit._rrect(p, 9.5, 3.5, 5, 10, 2.5)
    path = QPainterPath()
    path.moveTo(QPointF(7, 11))
    path.quadTo(QPointF(7, 17), QPointF(12, 17))
    path.quadTo(QPointF(17, 17), QPointF(17, 11))
    p.drawPath(path)
    kit._line(p, 12, 17, 12, 20.5)
    kit._line(p, 9, 20.5, 15, 20.5)


def _back(p):  # skip back: curved arrow
    path = QPainterPath()
    path.moveTo(QPointF(7, 8))
    path.arcTo(QRectF(5, 5, 14, 14), 150, -300)
    p.drawPath(path)
    kit._poly(p, [(4.5, 5), (7, 8.5), (10.5, 7)])


def _fwd(p):  # skip forward
    path = QPainterPath()
    path.moveTo(QPointF(17, 8))
    path.arcTo(QRectF(5, 5, 14, 14), 30, 300)
    p.drawPath(path)
    kit._poly(p, [(19.5, 5), (17, 8.5), (13.5, 7)])


def _moon(p):  # sleep timer
    path = QPainterPath()
    path.moveTo(QPointF(15, 4.5))
    path.arcTo(QRectF(4.5, 4.5, 15, 15), 70, 250)
    path.quadTo(QPointF(9, 12), QPointF(15, 4.5))
    p.drawPath(path)


def _transcript(p):
    kit._rrect(p, 4.5, 4.5, 15, 15, 2)
    for y in (9, 12, 15):
        kit._line(p, 7.5, y, 16.5 if y != 15 else 13, y)


EXTRA = {"stop": _stop, "prev": _prev, "next": _next, "frame_back": _frame_back, "frame_fwd": _frame_fwd,
         "fullscreen": _fullscreen, "camera": _camera, "subtitles": _subtitles, "audio": _audio, "loop": _loop,
         "playlist": _playlist, "speed": _speed, "shuffle": _shuffle, "repeat": _repeat, "chapters": _chapters,
         "cast": _cast, "back": _back, "fwd": _fwd, "moon": _moon, "transcript": _transcript}


def register() -> None:
    for k, fn in EXTRA.items():
        kit.ICONS.setdefault(k, fn)


register()
