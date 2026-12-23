# -*- coding: utf-8 -*-
"""Interactive 2D meter-scale tactical map & A* flight-path planner (shared coords 0..600m x 0..450m)."""

import math
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from catalog import WORLD_HEIGHT_M, WORLD_WIDTH_M
from ui_theme import THEME


def world_to_screen(x_m: float, y_m: float, rect: QRectF) -> QPointF:
    return QPointF(
        rect.left() + (x_m / WORLD_WIDTH_M) * rect.width(),
        rect.top() + (y_m / WORLD_HEIGHT_M) * rect.height(),
    )


def screen_to_world(px: float, py: float, rect: QRectF):
    wx = max(25.0, min(WORLD_WIDTH_M - 25.0, ((px - rect.left()) / max(1.0, rect.width())) * WORLD_WIDTH_M))
    wy = max(25.0, min(WORLD_HEIGHT_M - 25.0, ((py - rect.top()) / max(1.0, rect.height())) * WORLD_HEIGHT_M))
    return round(wx, 1), round(wy, 1)


class MapCanvas2D(QWidget):
    pointClicked = pyqtSignal(float, float)

    def __init__(self, sim, parent=None):
        super().__init__(parent)
        self.sim = sim
        self.setMinimumSize(640, 460)
        self.setMouseTracking(True)
        self._hover_xy = None

    def _map_rect(self) -> QRectF:
        pad = 28.0
        aw = max(100.0, self.width() - pad * 2.0)
        ah = max(80.0, self.height() - pad * 2.0)
        aspect = WORLD_WIDTH_M / WORLD_HEIGHT_M
        if aw / ah > aspect:
            h = ah
            w = h * aspect
        else:
            w = aw
            h = w / aspect
        return QRectF((self.width() - w) * 0.5, (self.height() - h) * 0.5, w, h)

    def mouseMoveEvent(self, ev):
        r = self._map_rect()
        if r.contains(ev.position()):
            self._hover_xy = screen_to_world(ev.position().x(), ev.position().y(), r)
        else:
            self._hover_xy = None
        self.update()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            r = self._map_rect()
            if r.contains(ev.position()):
                wx, wy = screen_to_world(ev.position().x(), ev.position().y(), r)
                self.pointClicked.emit(wx, wy)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0d1322"))
        r = self._map_rect()
        s = self.sim

        p.fillRect(r, QColor("#112031" if s.testing else "#131b2c"))
        # 50 m major grid + 10 m ticks in test range
        step = 20.0 if s.testing else 50.0
        p.setFont(QFont("Consolas", 8))
        x = 0.0
        while x <= WORLD_WIDTH_M:
            pt = world_to_screen(x, 0.0, r)
            major = (int(x) % 100 == 0)
            p.setPen(QPen(QColor(80, 148, 162, 72 if major else 28), 1.0))
            p.drawLine(QPointF(pt.x(), r.top()), QPointF(pt.x(), r.bottom()))
            if major:
                p.setPen(QColor("#8aa0bc"))
                p.drawText(QRectF(pt.x() - 22, r.top() - 18, 44, 14), Qt.AlignmentFlag.AlignCenter, f"{int(x)}m")
            x += step
        y = 0.0
        while y <= WORLD_HEIGHT_M:
            pt = world_to_screen(0.0, y, r)
            major = (int(y) % 100 == 0)
            p.setPen(QPen(QColor(80, 148, 162, 72 if major else 28), 1.0))
            p.drawLine(QPointF(r.left(), pt.y()), QPointF(r.right(), pt.y()))
            if major:
                p.setPen(QColor("#8aa0bc"))
                p.drawText(QRectF(r.left() - 32, pt.y() - 7, 30, 14), Qt.AlignmentFlag.AlignRight, f"{int(y)}")
            y += step

        # Geofence border
        gx1, gy1, gx2, gy2 = s.mission["geofence"]
        p0 = world_to_screen(gx1, gy1, r)
        p1 = world_to_screen(gx2, gy2, r)
        p.setPen(QPen(QColor("#f59e0b"), 1.6, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(p0, p1))

        scale_x = r.width() / WORLD_WIDTH_M
        scale_y = r.height() / WORLD_HEIGHT_M

        # Hills, Water, Landmarks, Buildings, Solar & NFZ zones (1:1 synced with 3D scene)
        from catalog import MAPS
        from trees import LIGHTHOUSE_POS, SOLAR_ARRAYS, TURBINE_PTS, URBAN_BUILDINGS, VOLCANO_SPECS
        mp_cfg = {} if s.testing else MAPS.get(getattr(s, "map_id", ""), {})
        if mp_cfg.get("lake"):
            lx, ly, lr = mp_cfg["lake"]
            p.setBrush(QColor(14, 116, 144, 65))
            p.setPen(QPen(QColor("#38bdf8"), 1.0))
            p.drawEllipse(world_to_screen(lx, ly, r), lr * scale_x, lr * scale_y)
        if mp_cfg.get("river"):
            p.setPen(QPen(QColor(56, 189, 248, 120), max(3.0, 14.0 * scale_x)))
            prev_rp = None
            for ry_w in range(0, int(WORLD_HEIGHT_M) + 1, 15):
                rx_w = 250.0 + 62.0 * math.sin(ry_w * 0.014)
                cur_rp = world_to_screen(rx_w, ry_w, r)
                if prev_rp is not None:
                    p.drawLine(prev_rp, cur_rp)
                prev_rp = cur_rp
        if mp_cfg.get("urban"):
            p.setBrush(QColor(71, 85, 105, 150))
            p.setPen(QPen(QColor("#94a3b8"), 1.0))
            for bx, by, hw, hd, _bh, _ in URBAN_BUILDINGS:
                tl = world_to_screen(bx - hw, by - hd, r)
                br = world_to_screen(bx + hw, by + hd, r)
                p.drawRect(QRectF(tl, br))
        if mp_cfg.get("solar"):
            p.setBrush(QColor(30, 64, 175, 140))
            p.setPen(QPen(QColor("#60a5fa"), 0.8))
            for sx, sy, sw, sd in SOLAR_ARRAYS:
                tl = world_to_screen(sx - sw * 0.5, sy - sd * 0.5, r)
                br = world_to_screen(sx + sw * 0.5, sy + sd * 0.5, r)
                p.drawRect(QRectF(tl, br))
        if mp_cfg.get("lava"):
            p.setBrush(QColor(185, 28, 28, 80))
            p.setPen(QPen(QColor("#fb923c"), 1.1))
            for vx, vy, _vh, vr in VOLCANO_SPECS:
                p.drawEllipse(world_to_screen(vx, vy, r), vr * scale_x, vr * scale_y)
        for wx_t, wy_t in TURBINE_PTS[:int(mp_cfg.get("turbine_count", 0))]:
            tp_w = world_to_screen(wx_t, wy_t, r)
            p.setBrush(QColor("#e2e8f0"))
            p.setPen(QPen(QColor("#38bdf8"), 1.0))
            p.drawEllipse(tp_w, 4.0, 4.0)
        if mp_cfg.get("lighthouse"):
            lp_w = world_to_screen(LIGHTHOUSE_POS[0], LIGHTHOUSE_POS[1], r)
            p.setBrush(QColor("#f97066"))
            p.setPen(QPen(QColor("#fef08a"), 1.2))
            p.drawEllipse(lp_w, 5.0, 5.0)
        for h in s.mission["hills"]:
            cp = world_to_screen(h["x"], h["y"], r)
            p.setBrush(QColor(120, 110, 96, 85))
            p.setPen(QPen(QColor(180, 168, 148, 140), 1.0))
            p.drawEllipse(cp, h["r"] * scale_x, h["r"] * scale_y)
            p.setPen(QColor("#d6d3d1"))
            p.drawText(QRectF(cp.x() - 48, cp.y() - 8, 96, 16), Qt.AlignmentFlag.AlignCenter, h["name"].split("(")[0].strip())

        for z in s.mission["nfz_zones"]:
            cp = world_to_screen(z["x"], z["y"], r)
            p.setBrush(QColor(225, 29, 72, 46))
            p.setPen(QPen(QColor("#f97066"), 1.5))
            p.drawEllipse(cp, z["r"] * scale_x, z["r"] * scale_y)
            p.setPen(QColor("#fda4af"))
            p.drawText(QRectF(cp.x() - 52, cp.y() - 8, 104, 16), Qt.AlignmentFlag.AlignCenter, "NFZ")

        # Targets
        for idx, t in enumerate(s.mission["targets"]):
            cp = world_to_screen(t["x"], t["y"], r)
            done = t["name"] in s.completed_targets
            col = QColor("#34d399") if done else QColor("#fbbf24")
            p.setBrush(col)
            p.setPen(QPen(QColor("#0f172a"), 1.0))
            p.drawEllipse(cp, 6.0, 6.0)
            p.setPen(col)
            p.drawText(QRectF(cp.x() - 44, cp.y() + 8, 88, 14), Qt.AlignmentFlag.AlignCenter, f"{idx + 1}. {t['name'][:14]}")

        # Trail
        if len(s.trail) >= 2:
            p.setPen(QPen(QColor(76, 235, 214, 175), 1.6))
            for a, b in zip(s.trail, s.trail[1:]):
                p.drawLine(world_to_screen(a[0], a[1], r), world_to_screen(b[0], b[1], r))

        # Planned A* waypoints
        if s.waypoints:
            p.setPen(QPen(QColor("#38bdf8"), 2.0, Qt.PenStyle.DashDotLine))
            pts = [world_to_screen(s.x, s.y, r)] + [world_to_screen(w["x"], w["y"], r) for w in s.waypoints[s.wp_index:]]
            for a, b in zip(pts, pts[1:]):
                p.drawLine(a, b)
            for idx_w, wp in enumerate(s.waypoints):
                cp = world_to_screen(wp["x"], wp["y"], r)
                p.setBrush(QColor("#38bdf8"))
                p.setPen(QPen(QColor("#0f172a"), 1.0))
                p.drawEllipse(cp, 4.5, 4.5)
                p.setPen(QColor("#bae6fd"))
                p.drawText(QRectF(cp.x() - 18, cp.y() - 18, 36, 12), Qt.AlignmentFlag.AlignCenter, f"W{idx_w + 1}")

        # Home pad
        hp = world_to_screen(s.home_x, s.home_y, r)
        p.setBrush(QColor("#0f766e"))
        p.setPen(QPen(QColor("#7bf1e1"), 1.5))
        p.drawRect(QRectF(hp.x() - 6, hp.y() - 6, 12, 12))
        p.setPen(QColor("#fdf6e3"))
        p.drawText(QRectF(hp.x() - 6, hp.y() - 6, 12, 12), Qt.AlignmentFlag.AlignCenter, "H")

        # Live UAV triangle icon
        up = world_to_screen(s.x, s.y, r)
        ang = math.radians(s.yaw_deg)
        fx, fy = math.sin(ang), -math.cos(ang)
        rx, ry = math.cos(ang), math.sin(ang)
        tri = QPolygonF([
            QPointF(up.x() + fx * 10, up.y() + fy * 10),
            QPointF(up.x() - fx * 7 + rx * 6, up.y() - fy * 7 + ry * 6),
            QPointF(up.x() - fx * 7 - rx * 6, up.y() - fy * 7 - ry * 6),
        ])
        p.setBrush(QColor("#7bf1e1"))
        p.setPen(QPen(QColor("#0f172a"), 1.4))
        p.drawPolygon(tri)

        p.setPen(QColor("#cbd5e1"))
        if self._hover_xy:
            p.drawText(QRectF(r.left() + 6, r.bottom() + 6, 280, 18), Qt.AlignmentFlag.AlignLeft,
                       f"Con trỏ: X={self._hover_xy[0]:.1f} m  •  Y={self._hover_xy[1]:.1f} m  •  (Click để thêm WP A*)")
        p.drawText(QRectF(r.right() - 230, r.bottom() + 6, 230, 18), Qt.AlignmentFlag.AlignRight,
                   f"UAV: ({s.x:.1f} m, {s.y:.1f} m, z={s.z:.1f} m)")


class MapPlannerDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        en = (getattr(win, "settings", {}).get("language") == "en")
        self._en = en
        self.setWindowTitle("CODE UAV TO PASS  /  2D Tactical Map & A* Planner (m)" if en else "CODE UAV TO PASS  /  Bản đồ 2D & Lập kế hoạch đường bay (mét)")
        self.resize(820, 580)
        vl = QVBoxLayout(self)
        vl.setContentsMargins(14, 12, 14, 12)
        vl.setSpacing(8)

        hdr = QLabel(
            (f"<b>Shared simulation coordinates ({int(WORLD_WIDTH_M)}×{int(WORLD_HEIGHT_M)} m)</b> — "
             "Click on the map to add NFZ-safe A* Waypoints.")
            if en else
            (f"<b>Tọa độ mô phỏng chung theo mét ({int(WORLD_WIDTH_M)}×{int(WORLD_HEIGHT_M)} m)</b> — "
             "Click lên bản đồ để thêm Waypoint né NFZ bằng A*.")
        )
        hdr.setStyleSheet(f"color:{THEME['text_primary']};font-size:12px;")
        vl.addWidget(hdr)

        self.canvas = MapCanvas2D(win.sim, self)
        self.canvas.pointClicked.connect(self._on_add_wp)
        vl.addWidget(self.canvas, 1)

        row = QHBoxLayout()
        row.addWidget(QLabel("WP Altitude (m):" if en else "Độ cao WP (m):"))
        self.spin_alt = QDoubleSpinBox()
        self.spin_alt.setRange(5.0, 100.0)
        self.spin_alt.setValue(25.0)
        self.spin_alt.setSingleStep(5.0)
        row.addWidget(self.spin_alt)

        self.summary=QLabel()
        vl.addWidget(self.summary)
        self._estimate()
        self.lbl_status = QLabel(f"{len(win.sim.waypoints)} waypoints queued." if en else f"Hiện có {len(win.sim.waypoints)} điểm bay.")
        self.lbl_status.setStyleSheet(f"color:{THEME['cyan']};font-size:11px;")
        row.addWidget(self.lbl_status, 1)

        for lbl, fn in (
            ("Clear WPs" if en else "Xóa WP", self._clear),
            ("Run AUTO" if en else "Chạy AUTO", self._run_auto),
            ("Close" if en else "Đóng", self.accept),
        ):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            row.addWidget(b)
        vl.addLayout(row)

    def _estimate(self):
        from path_planner import path_length_m
        sim=self.win.sim
        pts=[(r["x"],r["y"]) for r in sim.waypoints[sim.wp_index:]]
        if not pts:
            self.summary.setText("Tọa độ cục bộ (m) • chưa lập tuyến")
            return
        distance=path_length_m((sim.x,sim.y),pts+[(sim.home_x,sim.home_y)])
        seconds=distance/10
        energy=seconds*sim.sizing["p_hover_w"]/3600
        warning=" • CẢNH BÁO THỜI LƯỢNG" if seconds>sim.sizing["flight_time_min"]*60*sim.soc_pct/100 else ""
        self.summary.setText(f"Ước tính gồm về thẳng • {distance:.0f} m • {seconds:.0f} s ở 10 m/s • {energy:.2f} Wh theo công suất treo"+warning)

    def _on_add_wp(self, wx: float, wy: float):
        ok = self.win.sim.add_waypoint(wx, wy, alt=float(self.spin_alt.value()), target_name=f"WP ({wx:.0f},{wy:.0f})")
        self.lbl_status.setText(
            f"Đã thêm WP ({wx:.0f}m, {wy:.0f}m, z={self.spin_alt.value():.0f}m) — tổng {len(self.win.sim.waypoints)} điểm."
            if ok else self.win.sim.route_error
        )
        self._estimate()
        self.canvas.update()

    def _clear(self):
        if not self.win.sim.clear_waypoints():
            self.lbl_status.setText("Dừng AUTO trước khi xóa.")
            return
        self.lbl_status.setText("Đã xóa toàn bộ Waypoint.")
        self._estimate()
        self.canvas.update()

    def _run_auto(self):
        ok, msg = self.win.sim.start_auto()
        self.lbl_status.setText(msg)
        if ok:
            self.win._dirty_build=False
            self.win.flight_gl.show_title_screen=False
            self.win.flight_side_scroll.setVisible(True)
            self.win.switch_tab(1)
            self.accept()
