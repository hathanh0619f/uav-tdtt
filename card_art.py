# -*- coding: utf-8 -*-
"""Procedural QPainter mini-thumbnails for Map & Weather wizard cards (100% pure Python)."""

import math
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient


def make_map_thumbnail(map_id: str, w: int = 360, h: int = 96) -> QPixmap:
    pm = QPixmap(w, h)
    pm.fill(QColor(18, 20, 34))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    sky = QLinearGradient(0, 0, 0, h * 0.62)
    if map_id == "canyon":
        sky.setColorAt(0.0, QColor(92, 46, 58))
        sky.setColorAt(1.0, QColor(235, 134, 76))
    elif map_id == "pine_valley":
        sky.setColorAt(0.0, QColor(42, 86, 108))
        sky.setColorAt(1.0, QColor(156, 204, 184))
    elif map_id == "burn_forest":
        sky.setColorAt(0.0, QColor(36, 22, 32))
        sky.setColorAt(1.0, QColor(148, 58, 34))
    elif map_id == "urban_grid":
        sky.setColorAt(0.0, QColor(28, 38, 62))
        sky.setColorAt(1.0, QColor(112, 134, 168))
    elif map_id == "solar_farm":
        sky.setColorAt(0.0, QColor(38, 72, 118))
        sky.setColorAt(1.0, QColor(218, 186, 118))
    else:
        sky.setColorAt(0.0, QColor(34, 96, 152))
        sky.setColorAt(1.0, QColor(142, 208, 238))
    p.fillRect(0, 0, w, h, sky)

    # Sun / horizon glow
    sun_g = QRadialGradient(w * 0.78, h * 0.30, h * 0.42)
    sun_g.setColorAt(0.0, QColor(255, 228, 168, 210))
    sun_g.setColorAt(1.0, QColor(255, 180, 110, 0))
    p.fillRect(0, 0, w, h, sun_g)

    p.setPen(Qt.PenStyle.NoPen)
    if map_id == "canyon":
        # Terraced terracotta mesas
        for bx, bw, bh, col in (
            (30, 68, 48, QColor(186, 98, 72)),
            (118, 54, 62, QColor(158, 86, 96)),
            (218, 82, 54, QColor(208, 118, 78)),
            (305, 58, 42, QColor(146, 78, 88)),
        ):
            for tier in range(3):
                tw = bw * (1.0 - tier * 0.24)
                th = bh / 3.0
                p.setBrush(col.lighter(100 + tier * 7))
                p.drawRect(QRectF(bx + (bw - tw) * 0.5, h * 0.68 - (tier + 1) * th, tw, th + 1))
        ground = QLinearGradient(0, h * 0.62, 0, h)
        ground.setColorAt(0.0, QColor(196, 108, 62))
        ground.setColorAt(1.0, QColor(138, 62, 38))
        p.fillRect(QRectF(0, h * 0.62, w, h * 0.38), ground)
    elif map_id == "pine_valley":
        # Alpine ridges
        mtn = QPainterPath()
        mtn.moveTo(0, h * 0.66)
        for px, py in ((55, 22), (112, 48), (178, 16), (242, 46), (308, 24), (w, 54), (w, h), (0, h)):
            mtn.lineTo(px, py)
        p.setBrush(QColor(64, 96, 82))
        p.drawPath(mtn)
        p.fillRect(QRectF(0, h * 0.62, w, h * 0.38), QColor(36, 94, 46))
        # Winding river
        riv = QPainterPath()
        riv.moveTo(w * 0.42, h * 0.62)
        riv.cubicTo(w * 0.28, h * 0.78, w * 0.68, h * 0.84, w * 0.52, h)
        p.setPen(QPen(QColor(56, 196, 224), 12.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(riv)
        p.setPen(Qt.PenStyle.NoPen)
        # Pine silhouettes
        p.setBrush(QColor(18, 68, 36))
        for tx in (24, 46, 78, 214, 246, 282, 316, 338):
            th = 18 + (tx % 11)
            tri = QPainterPath()
            tri.moveTo(tx, h * 0.66 - th)
            tri.lineTo(tx - 8, h * 0.66 + 4)
            tri.lineTo(tx + 8, h * 0.66 + 4)
            tri.closeSubpath()
            p.drawPath(tri)
    elif map_id == "burn_forest":
        # Volcano cone + smoke plume
        p.setBrush(QColor(48, 44, 48, 150))
        for i in range(4):
            p.drawEllipse(QPointF(186 + i * 16, 22 - i * 4), 10 + i * 5, 6 + i * 2)
        vol = QPainterPath()
        vol.moveTo(110, h * 0.68)
        vol.lineTo(168, 26)
        vol.lineTo(198, 26)
        vol.lineTo(256, h * 0.68)
        vol.closeSubpath()
        p.setBrush(QColor(34, 30, 34))
        p.drawPath(vol)
        p.setBrush(QColor(255, 108, 24))
        p.drawEllipse(QPointF(183, 27), 15, 3.5)
        p.fillRect(QRectF(0, h * 0.62, w, h * 0.38), QColor(24, 20, 22))
        # Molten lava veins
        p.setPen(QPen(QColor(255, 92, 18), 2.4))
        p.drawLine(QPointF(24, h * 0.86), QPointF(108, h * 0.72))
        p.drawLine(QPointF(108, h * 0.72), QPointF(186, h * 0.90))
        p.drawLine(QPointF(186, h * 0.90), QPointF(315, h * 0.70))
        p.setPen(QPen(QColor(255, 198, 66), 1.0))
        p.drawLine(QPointF(110, h * 0.72), QPointF(186, h * 0.90))
    elif map_id == "urban_grid":
        p.fillRect(QRectF(0, h * 0.68, w, h * 0.32), QColor(44, 48, 58))
        for bx, bw, bh, col in (
            (18, 32, 48, QColor(58, 74, 98)),
            (58, 26, 62, QColor(44, 58, 82)),
            (94, 40, 38, QColor(72, 86, 110)),
            (146, 30, 58, QColor(48, 64, 90)),
            (186, 44, 44, QColor(64, 78, 102)),
            (242, 34, 64, QColor(42, 56, 78)),
            (288, 38, 50, QColor(56, 72, 96)),
            (334, 24, 38, QColor(70, 82, 104)),
        ):
            top = h * 0.72 - bh
            p.setBrush(col)
            p.drawRect(QRectF(bx, top, bw, bh + 4))
            p.setBrush(QColor(178, 224, 250, 150))
            for wy in range(int(top + 5), int(h * 0.68), 8):
                for wx in range(int(bx + 4), int(bx + bw - 5), 7):
                    p.drawRect(QRectF(wx, wy, 4, 4))
        p.setPen(QPen(QColor(250, 204, 21, 180), 1.6, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(0, h * 0.84), QPointF(w, h * 0.84))
    elif map_id == "solar_farm":
        p.fillRect(QRectF(0, h * 0.60, w, h * 0.40), QColor(148, 128, 86))
        for ry in (h * 0.62, h * 0.73, h * 0.85):
            for cx in range(18, w - 34, 48):
                pan = QPainterPath()
                pan.moveTo(cx + 6, ry)
                pan.lineTo(cx + 42, ry)
                pan.lineTo(cx + 38, ry + 10)
                pan.lineTo(cx, ry + 10)
                pan.closeSubpath()
                p.setBrush(QColor(24, 68, 138))
                p.drawPath(pan)
                p.setPen(QPen(QColor(148, 204, 250, 160), 0.8))
                p.drawLine(QPointF(cx + 22, ry), QPointF(cx + 18, ry + 10))
                p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(238, 242, 248))
        p.drawRect(QRectF(w * 0.78, h * 0.42, 28, 22))
    else:
        # Coastal hills + turquoise bay + golden beach + lighthouse + turbines
        mtn = QPainterPath()
        mtn.moveTo(0, h * 0.58)
        for px, py in ((65, 28), (138, 46), (220, 24), (295, 42), (w, 34), (w, h), (0, h)):
            mtn.lineTo(px, py)
        p.setBrush(QColor(56, 108, 86))
        p.drawPath(mtn)
        p.fillRect(QRectF(0, h * 0.56, w, h * 0.16), QColor(226, 204, 142))
        sea = QLinearGradient(0, h * 0.66, 0, h)
        sea.setColorAt(0.0, QColor(42, 198, 218))
        sea.setColorAt(1.0, QColor(14, 118, 162))
        p.fillRect(QRectF(0, h * 0.66, w, h * 0.34), sea)
        # Wind turbines
        p.setPen(QPen(QColor(240, 246, 250), 2.0))
        for tx in (72, 108, 142):
            p.drawLine(QPointF(tx, h * 0.58), QPointF(tx, 22))
            for b in range(3):
                ang = b * math.tau / 3.0 + 0.4
                p.drawLine(QPointF(tx, 22), QPointF(tx + math.cos(ang) * 11, 22 + math.sin(ang) * 11))
        # Red-white lighthouse
        p.setPen(Qt.PenStyle.NoPen)
        for li in range(5):
            p.setBrush(QColor(238, 62, 56) if li % 2 == 0 else QColor(246, 248, 250))
            p.drawRect(QRectF(276 - (4 - li) * 0.4, 52 - li * 7, 10 + (4 - li) * 0.8, 7))
        p.setBrush(QColor(255, 238, 142))
        p.drawEllipse(QPointF(281, 19), 5, 5)

    # Subtle bottom edge fade into card body
    fade = QLinearGradient(0, h * 0.72, 0, h)
    fade.setColorAt(0.0, QColor(25, 28, 48, 0))
    fade.setColorAt(1.0, QColor(25, 28, 48, 175))
    p.fillRect(0, 0, w, h, fade)
    p.end()
    return pm


def make_weather_thumbnail(weather_id: str, w: int = 360, h: int = 72) -> QPixmap:
    pm = QPixmap(w, h)
    pm.fill(QColor(20, 24, 42))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QLinearGradient(0, 0, w, h)
    if weather_id == "clear":
        grad.setColorAt(0.0, QColor(42, 128, 176))
        grad.setColorAt(1.0, QColor(96, 214, 198))
    elif weather_id == "windy":
        grad.setColorAt(0.0, QColor(62, 74, 112))
        grad.setColorAt(1.0, QColor(172, 138, 64))
    elif weather_id == "storm":
        grad.setColorAt(0.0, QColor(26, 36, 58))
        grad.setColorAt(1.0, QColor(58, 92, 136))
    else:
        grad.setColorAt(0.0, QColor(42, 24, 38))
        grad.setColorAt(1.0, QColor(118, 48, 56))
    p.fillRect(0, 0, w, h, grad)

    if weather_id == "clear":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 236, 168, 220))
        p.drawEllipse(QPointF(w * 0.82, h * 0.42), 18, 18)
        p.setBrush(QColor(255, 255, 255, 90))
        p.drawEllipse(QPointF(w * 0.28, h * 0.50), 34, 10)
        p.drawEllipse(QPointF(w * 0.34, h * 0.40), 22, 10)
    elif weather_id == "windy":
        p.setPen(QPen(QColor(255, 238, 190, 175), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for yi, ln in ((18, 120), (34, 180), (50, 140), (26, 95)):
            sx = (yi * 5) % 180
            p.drawLine(QPointF(sx, yi), QPointF(sx + ln, yi - 2))
    elif weather_id == "storm":
        p.setPen(QPen(QColor(186, 220, 255, 165), 1.6))
        for i in range(28):
            rx = (i * 19) % w
            ry = (i * 11) % h
            p.drawLine(QPointF(rx, ry), QPointF(rx - 7, ry + 18))
        # Subtle lightning bolt
        p.setPen(QPen(QColor(245, 250, 255, 230), 2.4))
        p.drawLine(QPointF(w * 0.72, 6), QPointF(w * 0.69, 32))
        p.drawLine(QPointF(w * 0.69, 32), QPointF(w * 0.74, 32))
        p.drawLine(QPointF(w * 0.74, 32), QPointF(w * 0.70, 62))
    else:
        # Swirl funnel graphic
        for ti in range(9):
            frac = ti / 8.0
            rw = 8.0 + frac * 42.0
            p.setPen(QPen(QColor(248, 142, 132, 175 - ti * 12), 2.2))
            p.drawEllipse(QPointF(w * 0.56 + math.sin(frac * 3.0) * 6.0, h * 0.86 - frac * h * 0.74), rw, 5.5)

    p.end()
    return pm
