# -*- coding: utf-8 -*-
"""
ui_theme.py — Design Tokens, QSS, Vector Icon Factory & Aviation HUD Widgets.
100% Pure Python + PyQt6 QPainter (No HTML/JS/CSS wrappers).
"""

import math
from PyQt6.QtCore import Qt, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap, QImage,
    QPolygonF,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget

from catalog import FACE_STYLES, LIVERIES

# ---------------------------------------------------------------------------
# SKYBLOOM — Twilight-Cream & Mint-Aqua Storybook Palette (100% Pure Python)
# ---------------------------------------------------------------------------
THEME = {
    "bg_deep": "#081423",
    "bg_panel": "#102235",
    "bg_elevated": "#19344b",
    "bg_well": "#0c1c2d",
    "bg_glass": (20, 23, 38, 196),
    "border_subtle": "#243e54",
    "border_mid": "#34536a",
    "border_active": "#7bf1e1",
    "border_glow": "#8ce9de",
    "cyan": "#7bf1e1",
    "sky": "#8ce9de",
    "amber": "#fbbf24",
    "emerald": "#34d399",
    "emerald_hi": "#7bf1e1",
    "crimson": "#f97066",
    "violet": "#c084fc",
    "text_primary": "#fdf6e3",
    "text_secondary": "#d0deec",
    "text_muted": "#9eb5ca",
}

APP_QSS = f"""
QMainWindow, QWidget {{
    background-color: {THEME['bg_deep']};
    color: {THEME['text_primary']};
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}}
QLabel, QCheckBox {{
    background-color: transparent;
}}
QFrame#Panel, QFrame#KpiCard {{
    background-color: {THEME['bg_panel']};
    border: 1px solid {THEME['border_subtle']};
    border-radius: 12px;
}}
QFrame#WellPanel {{
    background-color: {THEME['bg_well']};
    border: 1px solid {THEME['border_subtle']};
    border-radius: 10px;
}}
QFrame#TopBar {{
    background-color: #0c1c2d;
    border-bottom: 1px solid #243e54;
    border-top: none;
    border-left: none;
    border-right: none;
    border-radius: 0px;
}}
QFrame#NavDock {{
    background-color: #081423;
    border: 1px solid {THEME['border_subtle']};
    border-radius: 10px;
}}
QLabel#TitleLbl {{
    color: {THEME['text_primary']};
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0.2px;
}}
QLabel#SectionLbl {{
    color: {THEME['text_muted']};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.3px;
}}
QComboBox {{
    background-color: {THEME['bg_elevated']};
    border: 1px solid {THEME['border_mid']};
    border-radius: 8px;
    padding: 5px 10px;
    color: {THEME['text_primary']};
}}
QComboBox:hover {{
    border-color: {THEME['cyan']};
    background-color: #2f3454;
}}
QComboBox:focus {{
    border: 2px solid {THEME['amber']};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: #102235;
    color: {THEME['text_primary']};
    border: 1px solid {THEME['border_mid']};
    selection-background-color: #2f3454;
    selection-color: {THEME['cyan']};
}}
QPushButton {{
    background-color: {THEME['bg_elevated']};
    border: 1px solid {THEME['border_mid']};
    border-radius: 8px;
    padding: 5px 10px;
    color: {THEME['text_primary']};
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: #303556;
    border-color: {THEME['cyan']};
}}
QPushButton:focus {{
    border: 2px solid {THEME['amber']};
    outline: none;
}}
QPushButton:pressed {{
    background-color: #3b4168;
}}
QPushButton:disabled {{
    background-color: #0c1c2d;
    color: #6f6d88;
    border-color: #19344b;
}}
QPushButton#NavBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 4px 8px;
    min-width: 0px;
    color: {THEME['text_secondary']};
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#NavBtn:hover {{
    color: {THEME['text_primary']};
    background-color: rgba(123, 241, 225, 28);
}}
QPushButton#NavBtn[active="true"] {{
    background-color: #19344b;
    border: 1px solid {THEME['cyan']};
    color: {THEME['cyan']};
    font-weight: 700;
}}
QPushButton#PresetBtn {{
    background-color: {THEME['bg_well']};
    border: 1px solid {THEME['border_subtle']};
    border-radius: 8px;
    padding: 6px 6px;
    font-size: 11px;
    font-weight: 600;
    color: {THEME['text_secondary']};
}}
QPushButton#PresetBtn:hover {{
    border-color: {THEME['cyan']};
    background-color: #19344b;
    color: {THEME['text_primary']};
}}
QPushButton#PresetBtn[active="true"] {{
    background-color: rgba(123, 241, 225, 36);
    border: 1px solid {THEME['cyan']};
    color: {THEME['cyan']};
    font-weight: 700;
}}
QPushButton#UtilBtn {{
    background-color: {THEME['bg_well']};
    border: 1px solid {THEME['border_subtle']};
    border-radius: 8px;
    padding: 3px 6px;
    min-width: 0px;
    font-size: 11px;
    font-weight: 600;
    color: {THEME['text_secondary']};
}}
QPushButton#UtilBtn:hover {{
    border-color: {THEME['cyan']};
    background-color: #19344b;
    color: {THEME['text_primary']};
}}
QPushButton#UtilBtn[active="true"] {{
    background-color: rgba(123, 241, 225, 42);
    border: 1px solid {THEME['cyan']};
    color: {THEME['cyan']};
    font-weight: 700;
}}
QPushButton#CmdBtn {{
    background-color: {THEME['bg_elevated']};
    border: 1px solid {THEME['border_subtle']};
    border-radius: 8px;
    padding: 6px 6px;
    font-size: 11px;
    font-weight: 600;
    color: {THEME['text_primary']};
}}
QPushButton#CmdBtn:hover {{
    border-color: {THEME['cyan']};
    background-color: #32375a;
}}
QPushButton#PrimaryCTA {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7bf1e1, stop:1 #5ce4cf);
    border: 1px solid #99f6e4;
    border-radius: 10px;
    color: #0f172a;
    font-size: 13px;
    font-weight: 700;
    padding: 9px 14px;
}}
QPushButton#PrimaryCTA:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #99f6e4, stop:1 #7bf1e1);
}}
QPushButton#PrimaryCTA:pressed {{
    background-color: #5eead4;
}}
QPushButton#DangerBtn {{
    background-color: rgba(249, 112, 102, 34);
    border: 1px solid #f97066;
    border-radius: 8px;
    color: #fecaca;
    font-size: 11px;
    font-weight: 700;
    padding: 6px 6px;
}}
QPushButton#DangerBtn:hover {{
    background-color: rgba(249, 112, 102, 58);
}}
QPushButton#WarnBtn {{
    background-color: rgba(251, 191, 36, 34);
    border: 1px solid #fbbf24;
    border-radius: 8px;
    color: #fde68a;
    font-size: 11px;
    font-weight: 700;
    padding: 6px 6px;
}}
QPushButton#WarnBtn:hover {{
    background-color: rgba(251, 191, 36, 58);
}}
QCheckBox {{
    color: {THEME['text_secondary']};
    spacing: 7px;
    font-size: 12px;
}}
QCheckBox:focus {{
    color: {THEME['amber']};
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid {THEME['border_mid']};
    background-color: {THEME['bg_elevated']};
}}
QCheckBox::indicator:checked {{
    border: 3px solid #102235;
    background-color: {THEME['cyan']};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px;
    border-radius: 3px;
}}
QScrollBar::handle:vertical {{
    background: #34536a;
    min-height: 24px;
    border-radius: 3px;
}}
QScrollBar::handle:vertical:hover {{
    background: {THEME['cyan']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""


# ---------------------------------------------------------------------------
# Smooth Frosted Glass Drawing Primitives (QPainter)
# ---------------------------------------------------------------------------
def chamfer_path(rect: QRectF, cut: float = 8.0) -> QPainterPath:
    """Path bo tròn mềm mại theo phong cách Sky Atelier."""
    r = min(max(3.0, cut * 1.15), rect.width() * 0.25, rect.height() * 0.45)
    p = QPainterPath()
    p.addRoundedRect(rect, r, r)
    return p


from threading import local as _thread_local
_panel_tiles = _thread_local()

def draw_hud_panel(
    p: QPainter,
    rect: QRectF,
    bg_color: QColor,
    border_color: QColor,
    cut: float = 8.0,
    bracket_color: QColor = None,
    border_width: float = 1.0,
):
    # Cache only static glass layers. Leave all telemetry and labels live.
    dpr = p.device().devicePixelRatioF()
    key = f"hud:{rect.width()}:{rect.height()}:{cut}:{bg_color.rgba()}:{border_color.rgba()}:{border_width}:{dpr}"
    if not hasattr(_panel_tiles,"items"):
        _panel_tiles.items={}
    tiles=_panel_tiles.items
    tile=tiles.get(key)
    if tile is None:
        tile = QImage(math.ceil((rect.width()+8)*dpr), math.ceil((rect.height()+10)*dpr), QImage.Format.Format_ARGB32_Premultiplied)
        tile.setDevicePixelRatio(dpr)
        tile.fill(Qt.GlobalColor.transparent)
        brush = QPainter(tile)
        brush.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            _paint_panel(brush, QRectF(4,4,rect.width(),rect.height()), bg_color, border_color, cut, border_width)
        finally:
            brush.end()
        if len(tiles)>=96:
            tiles.clear()
        tiles[key]=tile
    p.drawImage(rect.topLeft()-QPointF(4,4),tile)
    p.setBrush(bg_color)
    p.setPen(QPen(QColor(253,246,227,48),1.0))


def _paint_panel(p, rect, bg_color, border_color, cut, border_width):
    r = min(max(3.0, cut * 1.15), rect.width() * 0.25, rect.height() * 0.45)
    shadow = QPainterPath()
    shadow.addRoundedRect(rect.translated(0.0, 2.5), r, r)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(8, 10, 20, 62))
    p.drawPath(shadow)

    path = chamfer_path(rect, cut)
    p.setBrush(bg_color)
    p.setPen(QPen(border_color, border_width))
    p.drawPath(path)

    # Tactile liquid-glass top specular rim (cream + twilight mint refraction)
    inset = min(r, rect.width() * 0.25)
    if rect.right() - inset > rect.left() + inset:
        p.setPen(QPen(QColor(253, 246, 227, 48), 1.0))
        p.drawLine(QPointF(rect.left() + inset, rect.top() + 1.0), QPointF(rect.right() - inset, rect.top() + 1.0))


def draw_corner_brackets(p: QPainter, rect: QRectF, color: QColor, arm: float = 14.0, width: float = 1.6):
    x, y, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    p.setPen(QPen(color, width))
    p.setBrush(Qt.BrushStyle.NoBrush)
    # TL
    p.drawLine(QPointF(x, y + arm), QPointF(x, y))
    p.drawLine(QPointF(x, y), QPointF(x + arm, y))
    # TR
    p.drawLine(QPointF(r - arm, y), QPointF(r, y))
    p.drawLine(QPointF(r, y), QPointF(r, y + arm))
    # BL
    p.drawLine(QPointF(x, b - arm), QPointF(x, b))
    p.drawLine(QPointF(x, b), QPointF(x + arm, b))
    # BR
    p.drawLine(QPointF(r - arm, b), QPointF(r, b))
    p.drawLine(QPointF(r, b), QPointF(r, b - arm))


def draw_segmented_bar(
    p: QPainter,
    rect: QRectF,
    ratio: float,
    fill_col: QColor,
    segments: int = 10,
    threshold_frac: float = None,
):
    ratio = max(0.0, min(1.0, float(ratio)))
    gap = 2.0
    seg_w = max(2.0, (rect.width() - gap * (segments - 1)) / segments)
    filled = int(round(ratio * segments))
    if ratio > 0.01 and filled == 0:
        filled = 1
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(segments):
        sx = rect.left() + i * (seg_w + gap)
        sr = QRectF(sx, rect.top(), seg_w, rect.height())
        if i < filled:
            p.setBrush(fill_col)
        else:
            p.setBrush(QColor(46, 51, 82, 190))
        p.drawRoundedRect(sr, 2.0, 2.0)
    if threshold_frac is not None:
        tx = rect.left() + max(0.0, min(1.0, threshold_frac)) * rect.width()
        p.setPen(QPen(QColor("#fdf6e3"), 1.3))
        p.drawLine(QPointF(tx, rect.top() - 2.0), QPointF(tx, rect.bottom() + 2.0))


def draw_signal_bars(p: QPainter, rect: QRectF, pct: float, color: QColor):
    bars = 4
    gap = 1.8
    bw = max(2.0, (rect.width() - gap * (bars - 1)) / bars)
    lit = max(0, min(bars, int(math.ceil(max(0.0, min(100.0, pct)) / 25.0))))
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(bars):
        bh = rect.height() * (0.35 + 0.65 * ((i + 1) / bars))
        bx = rect.left() + i * (bw + gap)
        by = rect.bottom() - bh
        p.setBrush(color if i < lit else QColor(46, 51, 82, 195))
        p.drawRoundedRect(QRectF(bx, by, bw, bh), 1.0, 1.0)


# ---------------------------------------------------------------------------
# Programmatic Vector Icon Factory (Zero Emojis)
# ---------------------------------------------------------------------------
_CROSSHAIR = [("circle", 0, 0, 0.72), ("circle", 0, 0, 0.24),
              ("line", 0, -0.98, 0, -0.55), ("line", 0, 0.55, 0, 0.98),
              ("line", -0.98, 0, -0.55, 0), ("line", 0.55, 0, 0.98, 0)]
_WARN_TRI = [("polygon", [(0, -0.86), (0.86, 0.75), (-0.86, 0.75)]),
             ("line", 0, -0.30, 0, 0.22), ("point", 0, 0.48)]
_SPEAKER = [("polygon", [(-0.78, -0.28), (-0.38, -0.28), (0.10, -0.70), (0.10, 0.70), (-0.38, 0.28), (-0.78, 0.28)])]
_RELOAD = [("arc", -0.72, -0.72, 1.44, 1.44, 35, 275), ("poly", [(0.32, -0.76), (0.72, -0.52), (0.32, -0.25)])]

_ICON_SHAPES = {
    "drone": [("rect", -0.24, -0.24, 0.48, 0.48)] + [
        op for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1))
        for op in (("line", dx * 0.24, dy * 0.24, dx * 0.68, dy * 0.68), ("circle", dx * 0.68, dy * 0.68, 0.30))
    ],
    "hangar": [("poly", [(-0.9, 0.75), (-0.9, -0.2), (0, -0.85), (0.9, -0.2), (0.9, 0.75)]),
               ("rect", -0.38, 0.05, 0.76, 0.70)],
    "cockpit": [("circle", 0, 0, 0.85), ("dot", 0, 0, 0.16),
                ("line", -1.0, 0, -0.42, 0), ("line", 0.42, 0, 1.0, 0),
                ("line", 0, -1.0, 0, -0.42), ("line", 0, 0.42, 0, 1.0)],
    "blackbox": [("rect", -0.85, -0.75, 1.7, 1.5),
                 ("poly", [(-0.65, 0.1), (-0.28, 0.1), (-0.05, -0.42), (0.22, 0.42), (0.45, -0.05), (0.68, -0.05)])],
    "sar": _CROSSHAIR,
    "gps": _CROSSHAIR,
    "medical": [("rrect", -0.82, -0.82, 1.64, 1.64, 2.5), ("line", -0.42, 0, 0.42, 0), ("line", 0, -0.42, 0, 0.42)],
    "takeoff": [("line", 0, 0.82, 0, -0.72), ("poly", [(-0.52, -0.22), (0, -0.78), (0.52, -0.22)]),
                ("line", -0.68, 0.82, 0.68, 0.82)],
    "land": [("line", 0, -0.82, 0, 0.42), ("poly", [(-0.48, -0.05), (0, 0.45), (0.48, -0.05)]),
             ("line", -0.68, 0.82, 0.68, 0.82)],
    "payload": [("rect", -0.68, -0.35, 1.36, 1.05), ("line", 0, -0.88, 0, -0.35), ("line", -0.4, 0.18, 0.4, 0.18)],
    "auto": [("poly", [(-0.75, 0.65), (-0.25, -0.55), (0.25, 0.35), (0.75, -0.65)]),
             ("dot", -0.75, 0.65, 0.18), ("dot", 0.75, -0.65, 0.18)],
    "rtl": [("arc", -0.68, -0.55, 1.36, 1.25, -20, 210), ("poly", [(-0.85, -0.15), (-0.65, 0.25), (-0.25, 0.05)])],
    "compass": [("circle", 0, 0, 0.82), ("polygon", [(0, -0.56), (0.24, 0), (0, 0.56), (-0.24, 0)])],
    "alert": _WARN_TRI,
    "warn": _WARN_TRI,
    "battery": [("rrect", -0.85, -0.48, 1.54, 0.96, 1.5), ("rect", 0.70, -0.22, 0.22, 0.44), ("frect", -0.65, -0.28, 0.95, 0.56)],
    "sound_on": _SPEAKER + [("arc", 0.15, -0.45, 0.65, 0.90, -55, 110)],
    "sound_off": _SPEAKER + [("line", 0.35, -0.35, 0.85, 0.35), ("line", 0.85, -0.35, 0.35, 0.35)],
    "pause": [("frect", -0.52, -0.65, 0.34, 1.30), ("frect", 0.18, -0.65, 0.34, 1.30)],
    "play": [("fpolygon", [(-0.42, -0.68), (0.72, 0), (-0.42, 0.68)])],
    "reset": _RELOAD,
    "refresh": _RELOAD,
    "fullscreen": [
        op for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1))
        for op in (("line", sx * 0.35, sy * 0.78, sx * 0.78, sy * 0.78), ("line", sx * 0.78, sy * 0.35, sx * 0.78, sy * 0.78))
    ],
    "panel": [("rect", -0.85, -0.68, 1.70, 1.36), ("line", 0.22, -0.68, 0.22, 0.68)],
    "export": [("poly", [(-0.75, 0.25), (-0.75, 0.78), (0.75, 0.78), (0.75, 0.25)]),
               ("line", 0, -0.80, 0, 0.35), ("poly", [(-0.42, -0.05), (0, 0.38), (0.42, -0.05)])],
    "back": [("line", 0.75, 0, -0.65, 0), ("poly", [(-0.15, -0.50), (-0.68, 0), (-0.15, 0.50)])],
    "check": [("poly", [(-0.65, 0.05), (-0.18, 0.55), (0.70, -0.50)])],
    "fail": [("line", -0.55, -0.55, 0.55, 0.55), ("line", 0.55, -0.55, -0.55, 0.55)],
    "clock": [("circle", 0, 0, 0.80), ("line", 0, -0.45, 0, 0), ("line", 0, 0, 0.38, 0.22)],
    "bolt": [("polygon", [(0.15, -0.85), (-0.55, 0.08), (0.05, 0.08), (-0.15, 0.85), (0.55, -0.08), (-0.05, -0.08)])],
    "altitude": [("line", 0, 0.75, 0, -0.75), ("poly", [(-0.42, -0.35), (0, -0.78), (0.42, -0.35)]),
                 ("line", -0.60, 0.75, 0.60, 0.75)],
    "boost": [("polygon", [(0.15, -0.88), (-0.52, 0.06), (0.04, 0.06), (-0.16, 0.88), (0.54, -0.06), (-0.02, -0.06)])],
    "wing": [("polygon", [(0, -0.75), (0.85, 0.35), (0.18, 0.22), (0, 0.72), (-0.18, 0.22), (-0.85, 0.35)])],
    "gate": [("poly", [(-0.70, 0.75), (-0.70, -0.45), (-0.30, -0.78), (0.30, -0.78), (0.70, -0.45), (0.70, 0.75)]),
             ("line", -0.35, 0.15, 0, -0.25), ("line", 0, -0.25, 0.35, 0.15)],
    "sun": [("circle", 0, 0, 0.42), ("line", 0, -0.88, 0, -0.64), ("line", 0, 0.64, 0, 0.88),
            ("line", -0.88, 0, -0.64, 0), ("line", 0.64, 0, 0.88, 0),
            ("line", -0.62, -0.62, -0.46, -0.46), ("line", 0.46, 0.46, 0.62, 0.62),
            ("line", 0.62, -0.62, 0.46, -0.46), ("line", -0.62, 0.62, -0.46, 0.46)],
    "sunset": [("line", -0.85, 0.35, 0.85, 0.35), ("arc", -0.50, -0.15, 1.0, 1.0, 0, 180),
               ("line", -0.55, 0.62, 0.55, 0.62)],
    "moon": [("arc", -0.68, -0.68, 1.36, 1.36, 45, 225), ("dot", 0.45, -0.45, 0.12)],
    "palette": [("circle", -0.28, -0.18, 0.24), ("circle", 0.28, -0.18, 0.22), ("circle", 0.0, 0.32, 0.24)],
    "gear": [
        ("circle", 0, 0, 0.50), ("circle", 0, 0, 0.22),
        ("line", 0, -0.88, 0, -0.52), ("line", 0, 0.52, 0, 0.88),
        ("line", -0.88, 0, -0.52, 0), ("line", 0.52, 0, 0.88, 0),
        ("line", -0.62, -0.62, -0.37, -0.37), ("line", 0.37, 0.37, 0.62, 0.62),
        ("line", 0.62, -0.62, 0.37, -0.37), ("line", -0.37, 0.37, -0.62, 0.62),
    ],
    "user": [
        ("circle", 0, -0.34, 0.32),
        ("arc", -0.66, 0.08, 1.32, 1.36, 0, 180),
    ],
    "info": [
        ("circle", 0, 0, 0.84),
        ("dot", 0, -0.36, 0.09),
        ("line", 0, -0.08, 0, 0.44),
    ],
}


def draw_vector_icon(p: QPainter, name: str, rect: QRectF, color, stroke: float = 1.65):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    col = color if isinstance(color, QColor) else QColor(color)
    p.setPen(QPen(col, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)

    cx, cy = rect.center().x(), rect.center().y()
    s = min(rect.width(), rect.height()) * 0.42

    if name == "fire":
        flame = QPainterPath()
        flame.moveTo(cx, cy - s * 0.92)
        flame.cubicTo(cx + s * 0.65, cy - s * 0.35, cx + s * 0.85, cy + s * 0.35, cx, cy + s * 0.88)
        flame.cubicTo(cx - s * 0.85, cy + s * 0.35, cx - s * 0.65, cy - s * 0.35, cx, cy - s * 0.92)
        p.drawPath(flame)
        p.restore()
        return

    for spec in _ICON_SHAPES.get(name, ()):
        kind = spec[0]
        if kind == "line":
            _, x1, y1, x2, y2 = spec
            p.drawLine(QPointF(cx + x1 * s, cy + y1 * s), QPointF(cx + x2 * s, cy + y2 * s))
        elif kind == "point":
            _, x, y = spec
            p.drawPoint(QPointF(cx + x * s, cy + y * s))
        elif kind in ("circle", "dot"):
            _, x, y, r = spec
            p.setBrush(col if kind == "dot" else Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx + x * s, cy + y * s), r * s, r * s)
            p.setBrush(Qt.BrushStyle.NoBrush)
        elif kind in ("rect", "frect"):
            _, x, y, w, h = spec
            p.setBrush(col if kind == "frect" else Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(cx + x * s, cy + y * s, w * s, h * s))
            p.setBrush(Qt.BrushStyle.NoBrush)
        elif kind == "rrect":
            _, x, y, w, h, rad = spec
            p.drawRoundedRect(QRectF(cx + x * s, cy + y * s, w * s, h * s), rad, rad)
        elif kind == "arc":
            _, x, y, w, h, a0, span = spec
            p.drawArc(QRectF(cx + x * s, cy + y * s, w * s, h * s), a0 * 16, span * 16)
        elif kind in ("poly", "polygon", "fpolygon"):
            poly = QPolygonF([QPointF(cx + px * s, cy + py * s) for px, py in spec[1]])
            if kind == "poly":
                p.drawPolyline(poly)
            else:
                p.setBrush(col if kind == "fpolygon" else Qt.BrushStyle.NoBrush)
                p.drawPolygon(poly)
                p.setBrush(Qt.BrushStyle.NoBrush)
    p.restore()


def make_icon(name: str, color: str = "#cbd5e1", size: int = 16) -> QIcon:
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(float(scale))
    p = QPainter(pm)
    draw_vector_icon(p, name, QRectF(1, 1, size - 2, size - 2), color, stroke=1.6)
    p.end()
    return QIcon(pm)


# ---------------------------------------------------------------------------
# Authored Custom Aviation Widgets (Tab 1 Gauges & Tab 2 Target Progress)
# ---------------------------------------------------------------------------
class SizingGaugesWidget(QWidget):
    """Hiển thị 3 đồng hồ đo chuyên dụng cho Tab 1 Hangar: TWR, Thời gian bay, Khối lượng & N-1."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.twr = 2.27
        self.twr_deg = 0.0
        self.mass_kg = 1.66
        self.ftime_min = 11.6
        self.num_motors = 4
        self.can_fly = True
        self.payload_match = True
        self.n1_safe = False
        self.setFixedHeight(60)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def set_metrics(self, sz: dict, num_motors: int, payload_match: bool, n1_safe: bool = None):
        self.twr = float(sz.get("twr", 0.0))
        self.twr_deg = float(sz.get("twr_degraded", 0.0))
        self.mass_kg = float(sz.get("total_mass_kg", 0.0))
        self.ftime_min = float(sz.get("flight_time_min", 0.0))
        self.num_motors = int(num_motors)
        self.can_fly = bool(sz.get("can_fly", False))
        self.payload_match = bool(payload_match)
        self.n1_safe = (self.num_motors >= 6) if n1_safe is None else bool(n1_safe)
        self.update()

    def _draw_card_base(self, p: QPainter, rect: QRectF, title: str, value: str, val_col: QColor):
        draw_hud_panel(p, rect, QColor(THEME["bg_panel"]), QColor(THEME["border_subtle"]), cut=8.0)
        p.setPen(QColor(THEME["text_muted"]))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(rect.left() + 8, 4, rect.width() - 16, 13), Qt.AlignmentFlag.AlignLeft, title)
        p.setPen(val_col)
        p.setFont(QFont("Consolas", 12, QFont.Weight.Bold))
        p.drawText(QRectF(rect.left() + 8, 17, rect.width() - 16, 16), Qt.AlignmentFlag.AlignLeft, value)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        gap = 6.0
        cw = (w - gap * 2.0) / 3.0

        # Card 1: TWR Gauge
        r1 = QRectF(0, 0, cw, h)
        twr_col = QColor(THEME["emerald_hi"]) if self.twr >= 1.8 else (QColor(THEME["amber"]) if self.twr >= 1.3 else QColor(THEME["crimson"]))
        self._draw_card_base(p, r1, "LỰC ĐẨY TWR", f"{self.twr:.2f}x", twr_col)
        draw_segmented_bar(p, QRectF(r1.left() + 8, 35, cw - 16, 6), min(1.0, self.twr / 3.5), twr_col, segments=9, threshold_frac=1.8 / 3.5)
        p.setPen(QColor(THEME["text_secondary"]))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QRectF(r1.left() + 8, 44, cw - 16, 13), Qt.AlignmentFlag.AlignLeft, f"Hỏng 1M: {self.twr_deg:.2f}x")

        # Card 2: Endurance Gauge
        r2 = QRectF(cw + gap, 0, cw, h)
        ft_col = QColor(THEME["cyan"]) if self.ftime_min >= 10.0 else QColor(THEME["amber"])
        self._draw_card_base(p, r2, "THỜI LƯỢNG", f"~{self.ftime_min:.1f}p", ft_col)
        draw_segmented_bar(p, QRectF(r2.left() + 8, 35, cw - 16, 6), min(1.0, self.ftime_min / 35.0), ft_col, segments=9)
        p.setPen(QColor(THEME["text_secondary"]))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(QRectF(r2.left() + 8, 44, cw - 16, 13), Qt.AlignmentFlag.AlignLeft, "Tải hợp lệ" if self.payload_match else "Lệch tải NV")

        # Card 3: AUW & Redundancy
        r3 = QRectF((cw + gap) * 2.0, 0, cw, h)
        n1_ok = self.n1_safe
        st_col = QColor(THEME["emerald_hi"]) if n1_ok else QColor(THEME["amber"])
        self._draw_card_base(p, r3, "TỔNG AUW", f"{self.mass_kg:.2f}kg", QColor(THEME["text_primary"]))
        pill = QRectF(r3.left() + 8, 36, cw - 16, 17)
        p.setBrush(QColor(16, 185, 129, 45) if n1_ok else QColor(245, 158, 11, 45))
        p.setPen(QPen(st_col, 1.0))
        p.drawRoundedRect(pill, 3.0, 3.0)
        p.setPen(st_col)
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, "N-1 SAFE" if n1_ok else f"{self.num_motors}M QUAD")
        p.end()


class TargetProgressWidget(QWidget):
    """Hiển thị từng mục tiêu nhiệm vụ dạng thanh tiến độ chiến thuật (Tab 2)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []
        self._lang = "vi"
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)

    def set_language(self, lang: str):
        self._lang = "en" if lang == "en" else "vi"
        self.update()

    def set_targets(self, targets: list, progress_map: dict):
        items = [
            (t["name"], t.get("action", ""), float(progress_map.get(t["name"], 0.0)))
            for t in targets
        ]
        if items == self.items:
            return
        self.items = items
        new_h = max(48, len(self.items) * 34 + 6)
        if self.minimumHeight() != new_h:
            self.setMinimumHeight(new_h)
            self.setMaximumHeight(new_h)
        self.update()

    def paintEvent(self, ev):
        from i18n import action_display, target_display
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        draw_hud_panel(p, QRectF(0, 0, w - 1, h - 1), QColor(THEME["bg_well"]), QColor(THEME["border_subtle"]), cut=6.0)
        if not self.items:
            p.setPen(QColor(THEME["text_muted"]))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(QRectF(8, 0, w - 16, h), Qt.AlignmentFlag.AlignCenter,
                       "No targets loaded" if self._lang == "en" else "Chưa nạp mục tiêu")
            p.end()
            return

        y = 6.0
        for name, action, pct in self.items:
            done = pct >= 100.0
            col = QColor(THEME["emerald_hi"]) if done else QColor(THEME["amber"])
            draw_vector_icon(p, "check" if done else "gps", QRectF(8, y + 1, 14, 14), col, stroke=1.7)
            p.setPen(QColor(THEME["text_primary"]) if not done else col)
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            name_w = max(40.0, w - 156.0)
            disp_name = target_display(self._lang, name)
            disp_act = action_display(self._lang, action)
            name_elided = p.fontMetrics().elidedText(disp_name, Qt.TextElideMode.ElideRight, int(name_w))
            p.drawText(QRectF(26, y, name_w, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name_elided)
            p.setPen(QColor(THEME["text_muted"]))
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(QRectF(w - 128, y, 80, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, disp_act)
            p.setPen(col)
            p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            p.drawText(QRectF(w - 46, y, 38, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{pct:.0f}%")

            bar_rect = QRectF(26, y + 19, w - 36, 5.5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#19344b"))
            p.drawRoundedRect(bar_rect, 2.5, 2.5)
            frac = max(0.0, min(1.0, pct / 100.0))
            if frac > 0.01:
                fill_r = QRectF(bar_rect.left(), bar_rect.top(), max(4.0, bar_rect.width() * frac), bar_rect.height())
                p.setBrush(col)
                p.drawRoundedRect(fill_r, 2.5, 2.5)
            y += 33.0
        p.end()


class LiveryPickerWidget(QWidget):
    """Thanh chọn màu sơn (Livery) đồng bộ trực tiếp lên mô hình Drone/UAV 3D (hỗ trợ bàn phím)."""

    liveryChanged = pyqtSignal(str)

    def __init__(self, initial="Stealth Carbon", parent=None):
        super().__init__(parent)
        self.livery = initial if initial in LIVERIES else next(iter(LIVERIES))
        self.language = "vi"
        self._rects = {}
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_language(self, lang: str):
        self.language = "en" if lang == "en" else "vi"
        self.update()

    def set_livery(self, name: str):
        if name in LIVERIES and name != self.livery:
            self.livery = name
            self.update()

    def keyPressEvent(self, ev):
        keys = list(LIVERIES.keys())
        idx = keys.index(self.livery) if self.livery in keys else 0
        if ev.key() in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Space, Qt.Key.Key_Return):
            self.livery = keys[(idx + 1) % len(keys)]
            self.update()
            self.liveryChanged.emit(self.livery)
            ev.accept()
            return
        if ev.key() in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self.livery = keys[(idx - 1) % len(keys)]
            self.update()
            self.liveryChanged.emit(self.livery)
            ev.accept()
            return
        super().keyPressEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            pt = ev.position()
            for name, rect in self._rects.items():
                if rect.contains(pt):
                    self.livery = name
                    self.update()
                    self.liveryChanged.emit(name)
                    return

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        b_col = QColor(THEME["amber"]) if self.hasFocus() else QColor(THEME["border_subtle"])
        draw_hud_panel(p, QRectF(0, 0, w - 1, h - 1), QColor(THEME["bg_well"]), b_col, cut=8.0, border_width=1.8 if self.hasFocus() else 1.0)
        self._rects.clear()

        p.setPen(QColor(THEME["text_secondary"]))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(10, 0, 56, h), Qt.AlignmentFlag.AlignVCenter, "Livery" if self.language == "en" else "Màu sơn")

        x = 70.0
        for name, spec in LIVERIES.items():
            sw = QRectF(x, (h - 20) * 0.5, 20, 20)
            self._rects[name] = sw.adjusted(-2, -2, 2, 2)
            pr = spec["primary"]
            ac = spec["accent"]
            if name == self.livery:
                p.setPen(QPen(QColor(THEME["cyan"]), 2.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(sw.adjusted(-2.5, -2.5, 2.5, 2.5))
            p.setPen(QPen(QColor("#94a3b8"), 1.0))
            p.setBrush(QColor.fromRgbF(pr[0], pr[1], pr[2]))
            p.drawEllipse(sw)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor.fromRgbF(ac[0], ac[1], ac[2]))
            p.drawEllipse(QRectF(sw.center().x() - 4.5, sw.center().y() - 4.5, 9, 9))
            x += 27.0

        p.setPen(QColor(THEME["cyan"]))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(x + 4, 0, max(20.0, w - x - 12), h),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.livery)
        p.end()


class FacePickerWidget(QWidget):
    """Chọn biểu cảm mắt/kính LED ở mũi Drone bạn đồng hành (hỗ trợ bàn phím)."""

    faceChanged = pyqtSignal(str)

    def __init__(self, initial=None, parent=None):
        super().__init__(parent)
        self.face = initial if initial in FACE_STYLES else FACE_STYLES[0]
        self.language = "vi"
        self._rects = {}
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_language(self, lang: str):
        self.language = "en" if lang == "en" else "vi"
        self.update()

    def set_face(self, name: str):
        if name in FACE_STYLES and name != self.face:
            self.face = name
            self.update()

    def keyPressEvent(self, ev):
        idx = FACE_STYLES.index(self.face) if self.face in FACE_STYLES else 0
        if ev.key() in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Space, Qt.Key.Key_Return):
            self.face = FACE_STYLES[(idx + 1) % len(FACE_STYLES)]
            self.update()
            self.faceChanged.emit(self.face)
            ev.accept()
            return
        if ev.key() in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self.face = FACE_STYLES[(idx - 1) % len(FACE_STYLES)]
            self.update()
            self.faceChanged.emit(self.face)
            ev.accept()
            return
        super().keyPressEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            pt = ev.position()
            for name, rect in self._rects.items():
                if rect.contains(pt):
                    self.face = name
                    self.update()
                    self.faceChanged.emit(name)
                    return

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        b_col = QColor(THEME["amber"]) if self.hasFocus() else QColor(THEME["border_subtle"])
        draw_hud_panel(p, QRectF(0, 0, w - 1, h - 1), QColor(THEME["bg_well"]), b_col, cut=8.0, border_width=1.8 if self.hasFocus() else 1.0)
        self._rects.clear()

        p.setPen(QColor(THEME["text_secondary"]))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(10, 0, 56, h), Qt.AlignmentFlag.AlignVCenter, "Face" if self.language == "en" else "Biểu cảm")

        x = 68.0
        avail = max(160.0, w - x - 8.0)
        bw = (avail - 12.0) / max(1, len(FACE_STYLES))
        en_map = {"Kính Phi Công": "Visor", "Kỹ Sư": "Tech", "Mắt Cười": "Smile", "Ngôi Sao": "Star"}
        for name in FACE_STYLES:
            br = QRectF(x, 4.0, bw, h - 8.0)
            self._rects[name] = br
            active = (name == self.face)
            p.setBrush(QColor("#7bf1e1") if active else QColor("#19344b"))
            p.setPen(QPen(QColor("#7bf1e1") if active else QColor("#34536a"), 1.0))
            p.drawRoundedRect(br, 6.0, 6.0)
            p.setPen(QColor("#0f172a") if active else QColor("#d0deec"))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold if active else QFont.Weight.DemiBold))
            disp = en_map.get(name, name) if self.language == "en" else name
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, disp)
            x += bw + 4.0
        p.end()
