# -*- coding: utf-8 -*-
"""
replay_panel.py — Flight Replay dialog for Blackbox CSV / live flight records (100% pure Python).
Provides timeline scrubbing, Play/Pause, variable speed (0.5x–4x), 3D isometric trajectory preview,
artificial horizon (Roll/Pitch/Yaw), motor force bars, and optional live 3D viewport sync.
"""

import json
import math
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from catalog import WORLD_HEIGHT_M, WORLD_WIDTH_M
from ui_theme import THEME


class _ReplayCanvas(QWidget):
    """3D-projected isometric trajectory + attitude indicator + motor force telemetry."""

    def __init__(self, parent=None, world=None):
        super().__init__(parent)
        self.setMinimumSize(680, 390)
        self.records = []
        self.world = world or {}
        self.idx = 0
        self.orbit_deg = 28.0

    def set_state(self, records, idx):
        self.records = records or []
        self.idx = max(0, min(len(self.records) - 1, idx)) if self.records else 0
        self.update()

    def _iso(self, x_m, y_m, z_m, cx, cy, scale):
        ang = math.radians(self.orbit_deg)
        dx = x_m - WORLD_WIDTH_M * 0.5
        dy = y_m - WORLD_HEIGHT_M * 0.5
        rx = dx * math.cos(ang) - dy * math.sin(ang)
        ry = dx * math.sin(ang) + dy * math.cos(ang)
        sx = cx + rx * scale
        sy = cy + ry * scale * 0.44 - z_m * scale * 1.65
        return QPointF(sx, sy)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#0c1220"))

        if not self.records:
            p.setPen(QColor("#94a3b8"))
            p.setFont(QFont("Segoe UI", 12))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Chưa có dữ liệu chuyến bay để phát lại.")
            return

        # Main 3D isometric trajectory area (left 72%)
        map_w = int(w * 0.72)
        cx, cy = map_w * 0.5, h * 0.66
        scale = min(map_w / 720.0, h / 380.0)

        # Ground reference grid + real map NFZs, hills & targets
        p.setPen(QPen(QColor(72, 118, 148, 55), 1.0))
        for gx in range(0, int(WORLD_WIDTH_M) + 1, 100):
            p.drawLine(self._iso(gx, 0, 0, cx, cy, scale), self._iso(gx, WORLD_HEIGHT_M, 0, cx, cy, scale))
        for gy in range(0, int(WORLD_HEIGHT_M) + 1, 90):
            p.drawLine(self._iso(0, gy, 0, cx, cy, scale), self._iso(WORLD_WIDTH_M, gy, 0, cx, cy, scale))

        for z in self.world.get("nfz_zones", []):
            cp = self._iso(z["x"], z["y"], 0.0, cx, cy, scale)
            rx = max(6.0, z["r"] * scale)
            p.setBrush(QColor(225, 29, 72, 42))
            p.setPen(QPen(QColor("#f97066"), 1.2))
            p.drawEllipse(cp, rx, rx * 0.44)
        for t in self.world.get("targets", []):
            tp = self._iso(t["x"], t["y"], t.get("alt", 0.0) * 0.5, cx, cy, scale)
            p.setBrush(QColor("#fbbf24"))
            p.setPen(QPen(QColor("#0f172a"), 1.0))
            p.drawEllipse(tp, 4.5, 4.5)

        # Decimated trajectory ghost + active flown segment for smooth rendering on long flights
        n_rec = len(self.records)
        step = max(1, n_rec // 900)
        dec_idx = list(range(0, n_rec, step))
        if dec_idx[-1] != n_rec - 1:
            dec_idx.append(n_rec - 1)
        all_pts = [self._iso(self.records[i]["x_m"], self.records[i]["y_m"], self.records[i]["alt_m"], cx, cy, scale) for i in dec_idx]
        gnd_pts = [self._iso(self.records[i]["x_m"], self.records[i]["y_m"], 0.0, cx, cy, scale) for i in dec_idx]

        p.setPen(QPen(QColor(148, 163, 184, 70), 1.2, Qt.PenStyle.DashLine))
        for a, b in zip(gnd_pts, gnd_pts[1:]):
            p.drawLine(a, b)

        p.setPen(QPen(QColor(56, 189, 248, 95), 1.5))
        for a, b in zip(all_pts, all_pts[1:]):
            p.drawLine(a, b)

        cur = self.records[self.idx]
        cur_pt = self._iso(cur["x_m"], cur["y_m"], cur["alt_m"], cx, cy, scale)
        sh_pt = self._iso(cur["x_m"], cur["y_m"], 0.0, cx, cy, scale)
        flown_pts = [pt for i_rec, pt in zip(dec_idx, all_pts) if i_rec <= self.idx]
        if not flown_pts or flown_pts[-1] != cur_pt:
            flown_pts.append(cur_pt)
        p.setPen(QPen(QColor("#34d399"), 2.4))
        for a, b in zip(flown_pts, flown_pts[1:]):
            p.drawLine(a, b)
        # Altitude drop-line
        p.setPen(QPen(QColor(251, 191, 36, 175), 1.3, Qt.PenStyle.DotLine))
        p.drawLine(sh_pt, cur_pt)
        p.setBrush(QColor(0, 0, 0, 120))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(sh_pt, 5.0, 3.0)
        p.setBrush(QColor("#7bf1e1"))
        p.setPen(QPen(QColor("#0f172a"), 1.4))
        p.drawEllipse(cur_pt, 7.0, 7.0)

        p.setPen(QColor("#cbd5e1"))
        p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
        p.drawText(14, 24, f"t = {cur['time_s']:.2f}s   •   Mode: {cur['mode']}")
        p.setPen(QColor("#7bf1e1"))
        p.drawText(14, 42, f"X={cur['x_m']:.1f}m  Y={cur['y_m']:.1f}m  Z={cur['alt_m']:.1f}m (đặt {cur['target_alt_m']:.1f}m)")

        # Right telemetry sidebar: Artificial horizon + Motor forces
        px = map_w + 10
        pw = w - px - 14
        p.fillRect(QRectF(px, 12, pw, h - 24), QColor("#111a2d"))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#2a3a58"), 1.0))
        p.drawRect(QRectF(px, 12, pw, h - 24))

        # Mini artificial horizon
        ah_r = QRectF(px + (pw - 110) * 0.5, 26, 110, 110)
        p.save()
        p.setClipRect(ah_r)
        p.translate(ah_r.center())
        p.rotate(-float(cur.get("roll_deg", 0.0)))
        pitch_px = float(cur.get("pitch_deg", 0.0)) * 1.4
        p.fillRect(QRectF(-120, -120 + pitch_px, 240, 120), QColor("#1e5b88"))
        p.fillRect(QRectF(-120, pitch_px, 240, 120), QColor("#6e4b30"))
        p.setPen(QPen(QColor("#fdf6e3"), 1.5))
        p.drawLine(QPointF(-60, pitch_px), QPointF(60, pitch_px))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#7bf1e1"), 1.3))
        p.drawRect(ah_r)
        p.drawLine(QPointF(ah_r.center().x() - 18, ah_r.center().y()), QPointF(ah_r.center().x() + 18, ah_r.center().y()))

        # Readouts
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        rows = [
            ("Roll / Pitch", f"{cur.get('roll_deg', 0):.1f}° / {cur.get('pitch_deg', 0):.1f}°"),
            ("Yaw", f"{cur.get('yaw_deg', 0):.1f}°"),
            ("Vận tốc (Vz)", f"{cur.get('vz', 0):+.2f} m/s"),
            ("Điện áp / Dòng", f"{cur['voltage_v']:.2f}V / {cur['current_a']:.1f}A"),
            ("Pin SOC", f"{cur['soc_pct']:.1f}%"),
        ]
        yy = 152
        for lbl, val in rows:
            p.setPen(QColor("#94a3b8"))
            p.drawText(px + 10, yy, lbl)
            p.setPen(QColor("#e2e8f0"))
            p.drawText(QRectF(px + 10, yy - 12, pw - 20, 16), Qt.AlignmentFlag.AlignRight, val)
            yy += 20

        # Motor force bars
        try:
            forces = json.loads(cur.get("motor_forces_n", "[]") or "[]")
        except Exception:
            forces = []
        p.setPen(QColor("#7bf1e1"))
        p.drawText(px + 10, yy + 8, f"Lực đẩy motor ({len(forces)} trục)")
        yy += 18
        if forces:
            max_f = max(12.0, max(forces))
            bw = max(8.0, (pw - 24 - (len(forces) - 1) * 4) / max(1, len(forces)))
            bh_max = max(36.0, h - yy - 42)
            for i, fv in enumerate(forces):
                bx = px + 12 + i * (bw + 4)
                fh = max(2.0, (float(fv) / max_f) * bh_max)
                p.fillRect(QRectF(bx, yy + bh_max - fh, bw, fh), QColor("#34d399" if i % 2 == 0 else "#38bdf8"))
                p.setPen(QColor("#94a3b8"))
                p.drawText(QRectF(bx, yy + bh_max + 2, bw, 14), Qt.AlignmentFlag.AlignCenter, f"M{i+1}")
        else:
            p.setPen(QColor("#64748b"))
            p.drawText(px + 10, yy + 16, "Không có dữ liệu lực đẩy.")


class FlightReplayDialog(QDialog):
    """Interactive Flight Replay dialog reading any Blackbox record list."""

    def __init__(self, records, title_label="Chuyến bay hiện tại", parent=None, on_sync_3d=None, world=None, language: str = "vi"):
        super().__init__(parent)
        self.records = list(records or [])
        self.on_sync_3d = on_sync_3d
        self.lang = language
        en = (language == "en")
        self.idx = 0
        self.playing = False
        self.setWindowTitle(f"CODE UAV TO PASS  /  {'Flight Replay' if en else 'Phát lại chuyến bay'} — {title_label}")
        self.resize(980, 520)
        self.setStyleSheet(f"QDialog{{background:{THEME['bg_deep']};color:{THEME['text_primary']};}}")

        vl = QVBoxLayout(self)
        vl.setContentsMargins(14, 12, 14, 12)
        vl.setSpacing(8)

        self.canvas = _ReplayCanvas(self, world=world)
        self.canvas.set_state(self.records, 0)
        vl.addWidget(self.canvas, 1)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, max(0, len(self.records) - 1))
        self.slider.valueChanged.connect(self._on_scrub)
        vl.addWidget(self.slider)

        row = QHBoxLayout()
        self.btn_play = QPushButton("Play" if en else "Phát")
        self.btn_play.clicked.connect(self._toggle_play)
        row.addWidget(self.btn_play)

        btn_restart = QPushButton("Restart" if en else "Về đầu")
        btn_restart.clicked.connect(lambda: self.slider.setValue(0))
        row.addWidget(btn_restart)

        row.addWidget(QLabel("Speed:" if en else "Tốc độ:"))
        self.cmb_speed = QComboBox()
        for lbl, mult in (("0.5x", 0.5), ("1x", 1.0), ("2x", 2.0), ("4x", 4.0)):
            self.cmb_speed.addItem(lbl, mult)
        self.cmb_speed.setCurrentIndex(1)
        row.addWidget(self.cmb_speed)

        self.lbl_pos = QLabel(f"{'Sample' if en else 'Mẫu'} 0 / {len(self.records)}")
        self.lbl_pos.setStyleSheet(f"color:{THEME['cyan']};font-family:Consolas;")
        row.addWidget(self.lbl_pos, 1)

        btn_rot = QPushButton("Rotate view" if en else "Xoay góc nhìn")
        btn_rot.clicked.connect(self._rotate_view)
        row.addWidget(btn_rot)

        if self.on_sync_3d is not None and self.records:
            btn_3d = QPushButton("3D Replay" if en else "Xem 3D riêng")
            btn_3d.clicked.connect(lambda: self.on_sync_3d(self.records[self.idx]))
            row.addWidget(btn_3d)

        btn_close = QPushButton("Close" if en else "Đóng")
        btn_close.clicked.connect(self.accept)
        row.addWidget(btn_close)
        vl.addLayout(row)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._accum = 0.0

    def _rotate_view(self):
        self.canvas.orbit_deg = (self.canvas.orbit_deg + 35.0) % 360.0
        self.canvas.update()

    def _on_scrub(self, v):
        self.idx = max(0, min(len(self.records) - 1, int(v))) if self.records else 0
        self.canvas.set_state(self.records, self.idx)
        if self.records:
            prefix = "Sample" if self.lang == "en" else "Mẫu"
            self.lbl_pos.setText(f"{prefix} {self.idx + 1} / {len(self.records)}  •  {self.records[self.idx]['time_s']:.2f}s")

    def _toggle_play(self):
        if not self.records:
            return
        self.playing = not self.playing
        en = (self.lang == "en")
        self.btn_play.setText(("Pause" if en else "Tạm dừng") if self.playing else ("Play" if en else "Phát"))
        if self.playing:
            if self.idx >= len(self.records) - 1:
                self.slider.setValue(0)
            self._timer.start(40)
        else:
            self._timer.stop()

    def _advance(self):
        if not self.records:
            self._timer.stop()
            return
        mult = float(self.cmb_speed.currentData() or 1.0)
        step = max(1, int(round(mult)))
        nxt = min(len(self.records) - 1, self.idx + step)
        self.slider.setValue(nxt)
        if nxt >= len(self.records) - 1:
            self.playing = False
            self.btn_play.setText("Play" if self.lang == "en" else "Phát")
            self._timer.stop()

    def closeEvent(self, ev):
        self._timer.stop()
        super().closeEvent(ev)
