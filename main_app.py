# -*- coding: utf-8 -*-
"""
main_app.py — PyGCS & UAV Sizing Studio 3D (100% Python + PyQt6 + OpenGL).
Chạy trực tiếp: python main_app.py
"""

import html
import math
import os
import random
import sys
import time

from PyQt6.QtCore import (
    Qt,
    QEasingCurve,
    QEvent,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    QTimer,
    pyqtProperty,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QSurfaceFormat,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import json
import logging
from flight_metrics import energy_label
from blackbox import save_log, BlackboxRecorder, analyze_records, list_saved_logs, load_log

_log = logging.getLogger(__name__)
from card_art import make_map_thumbnail, make_weather_thumbnail
from catalog import (
    BATTERIES,
    CELL_CUTOFF_V,
    CELL_LOW_V,
    ENV_PRESETS,
    FACE_STYLES,
    FRAMES,
    MAPS,
    MISSIONS,
    MISSION_DRONE_CHOICES,
    MOTORS,
    PAYLOADS,
    PRESET_BUILDS,
    PROPS,
    WEATHER_PRESETS,
    resolve_auto_sky_idx,
    resolve_mission_for_map,
)
from gl_renderer_3d import FlightGLWidget, HangarGLWidget
from i18n import (
    check_display,
    log_display,
    map_text,
    mission_display,
    part_display,
    payload_type_display,
    tr,
    weather_text,
)
from settings_dialog import DEFAULT_SETTINGS, GuideDialog, SettingsDialog, load_settings, save_settings
from sound_fx import RotorAudioEngine, SoundFX
from gamepad import GamepadInput
from mission_builder import load_saved_custom_missions
from sitl_bridge import SITLBridge
from flight_controls import process_controls,flight_readout,FlightReadout
from uav_core import UAVSimulator, compute_battery_weight_curve, validate_uav_build
from uav_link import UAVLinkAdapter
from ui_theme import (
    APP_QSS,
    THEME,
    FacePickerWidget,
    LiveryPickerWidget,
    TargetProgressWidget,
    draw_hud_panel,
    draw_vector_icon,
    make_icon,
)


# ---------------------------------------------------------------------------
# Đồ thị Pin vs Khối lượng (Tab 1 - QPainter + Gradient Area Fill)
# ---------------------------------------------------------------------------
class BatteryCurveWidget(QWidget):
    """Vẽ đường cong Suy giảm Lợi nhuận Pin (Khối lượng pin vs Thời gian bay)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.points = []
        self.current_bat_mass = 0.46
        self.current_time = 15.0
        self.language = "vi"
        self.setMinimumHeight(74)

    def set_language(self, lang: str):
        self.language = "en" if lang == "en" else "vi"
        self.update()

    def set_data(self, pts, bat_mass, ftime):
        self.points = pts
        self.current_bat_mass = bat_mass
        self.current_time = ftime
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        draw_hud_panel(p, QRectF(0, 0, w - 1, h - 1), QColor(THEME["bg_well"]), QColor(THEME["border_subtle"]), cut=6.0)

        p.setPen(QColor(THEME["text_muted"]))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(10, 16, tr(self.language, "bat_curve_title", "Hiệu suất Pin theo khối lượng (P ∝ m^1.5)"))

        if len(self.points) < 2:
            p.end()
            return

        pad_l, pad_r, pad_t, pad_b = 30, 14, 24, 20
        pw, ph = max(10, w - pad_l - pad_r), max(10, h - pad_t - pad_b)
        xs = [pt[0] for pt in self.points]
        ys = [pt[1] for pt in self.points]
        x0, x1 = min(xs), max(xs) + 0.01
        y0, y1 = 0.0, max(max(ys), self.current_time, 10.0) * 1.18

        def to_px(xm, ym):
            return QPointF(
                pad_l + ((xm - x0) / (x1 - x0)) * pw,
                pad_t + ph - ((ym - y0) / (y1 - y0)) * ph,
            )

        # Subtle horizontal gridlines
        grid_pen = QPen(QColor("#2e3352"), 1.0, Qt.PenStyle.DashLine)
        p.setPen(grid_pen)
        for frac in (0.33, 0.66, 1.0):
            gy = pad_t + ph * (1.0 - frac)
            p.drawLine(QPointF(pad_l, gy), QPointF(pad_l + pw, gy))

        path = QPainterPath()
        area = QPainterPath()
        first_pt = to_px(*self.points[0])
        last_pt = to_px(*self.points[-1])
        path.moveTo(first_pt)
        area.moveTo(first_pt.x(), pad_t + ph)
        area.lineTo(first_pt)
        for xm, ym in self.points[1:]:
            pt = to_px(xm, ym)
            path.lineTo(pt)
            area.lineTo(pt)
        area.lineTo(last_pt.x(), pad_t + ph)
        area.closeSubpath()

        grad = QLinearGradient(0, pad_t, 0, pad_t + ph)
        grad.setColorAt(0.0, QColor(123, 241, 225, 68))
        grad.setColorAt(1.0, QColor(123, 241, 225, 4))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawPath(area)

        p.setPen(QPen(QColor(THEME["cyan"]), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

        # Peak efficiency marker
        peak_i = max(range(len(self.points)), key=lambda i: self.points[i][1])
        pk_pt = to_px(*self.points[peak_i])
        p.setPen(QPen(QColor(THEME["amber"]), 1.3))
        p.setBrush(QColor("#1d2036"))
        p.drawRect(QRectF(pk_pt.x() - 3, pk_pt.y() - 3, 6, 6))

        # Operating point crosshair & marker
        cur_pt = to_px(self.current_bat_mass, self.current_time)
        p.setPen(QPen(QColor(123, 241, 225, 130), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(cur_pt.x(), pad_t), QPointF(cur_pt.x(), pad_t + ph))
        p.setBrush(QColor(THEME["emerald"]))
        p.setPen(QPen(QColor("#fdf6e3"), 1.4))
        p.drawEllipse(cur_pt, 5.0, 5.0)

        p.setPen(QColor(THEME["text_muted"]))
        p.setFont(QFont("Consolas", 8))
        p.drawText(pad_l, h - 5, f"{x0:.1f}kg")
        p.drawText(w - 46, h - 5, f"{x1:.1f}kg")
        p.setPen(QColor(THEME["emerald"]))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        lbl_x = max(pad_l + 6, min(w - 58, int(cur_pt.x()) + 10))
        lbl_y = max(28, int(cur_pt.y()) - 10)
        p.drawText(lbl_x, lbl_y, f"{self.current_time:.1f}p")
        p.end()


# ---------------------------------------------------------------------------
# Đồ thị Blackbox (Tab 3 - QPainter + Area Fill & Peak/Sag Callouts)
# ---------------------------------------------------------------------------
class BlackboxChartWidget(QWidget):
    """Vẽ song song 2 đồ thị Blackbox: Độ cao PID & Sụt áp Pin LiPo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.records = []
        self.cells = 4
        self.chart_mode = "alt_bat"
        self.language = "vi"
        self.setMinimumHeight(320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_language(self, lang: str):
        self.language = "en" if lang == "en" else "vi"
        self.update()

    def set_chart_mode(self, mode: str):
        self.chart_mode = mode if mode in ("alt_bat", "attitude", "motors") else "alt_bat"
        self.update()

    def set_data(self, records, cells):
        self.records = list(records)
        self.cells = max(1, int(cells))
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        en = (self.language == "en")
        if len(self.records) < 2:
            box_r = QRectF(4, 4, max(20, w - 8), max(20, h - 8))
            draw_hud_panel(p, box_r, QColor(22, 26, 44, 198), QColor(123, 241, 225, 88), cut=12.0)
            draw_vector_icon(p, "blackbox", QRectF(w / 2.0 - 20, h / 2.0 - 54, 40, 40), QColor(THEME["cyan"]), stroke=1.6)
            p.setPen(QColor(THEME["text_primary"]))
            p.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
            p.drawText(QRectF(24, h / 2.0 - 6, max(20, w - 48), 26), Qt.AlignmentFlag.AlignCenter,
                       "No flight data recorded yet" if en else "Hộp đen chưa có dữ liệu bay")
            p.setPen(QColor(THEME["text_muted"]))
            p.setFont(QFont("Segoe UI", 10))
            p.drawText(
                QRectF(24, h / 2.0 + 20, max(20, w - 48), 44),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                "Launch 3D Flight and press [T] to take off or [G] for AUTO to record PID altitude & LiPo sag curves."
                if en else
                "Chuyển sang Buồng lái 3D, nhấn [T] để cất cánh hoặc [G] bay AUTO để ghi lại đường cong PID & sụt áp LiPo.",
            )
            p.end()
            return

        half_h = (h - 14) // 2
        if self.chart_mode == "attitude":
            rolls = [r.get("roll_deg", 0.0) for r in self.records]
            pitches = [r.get("pitch_deg", 0.0) for r in self.records]
            vzs = [r.get("vz", 0.0) for r in self.records]
            thrs = [r.get("throttle", 0.0) * 100.0 for r in self.records]
            lim_rp = max(20.0, max(abs(x) for x in rolls + pitches) * 1.15)
            self._draw_panel(
                p, QRectF(2, 2, w - 4, half_h),
                "1. Attitude Roll / Pitch (°)" if en else "1. Góc nghiêng Roll / Pitch (°)",
                [
                    ("Roll (°)", rolls, QColor("#38bdf8"), False, False),
                    ("Pitch (°)", pitches, QColor("#fbbf24"), False, False),
                ],
                y_min=-lim_rp, y_max=lim_rp, unit="°",
            )
            lim_vz = max(5.0, max(abs(x) for x in vzs) * 1.2)
            self._draw_panel(
                p, QRectF(2, 10 + half_h, w - 4, half_h),
                "2. Climb Rate Vz (m/s) & Throttle (%)" if en else "2. Vận tốc leo Vz (m/s) & Ga (%)",
                [
                    ("Vz (m/s)", vzs, QColor(THEME["cyan"]), False, False),
                    ("Thr ×0.1 (%)" if en else "Ga ×0.1 (%)", [t * 0.1 for t in thrs], QColor("#c084fc"), True, False),
                ],
                y_min=-lim_vz, y_max=max(lim_vz, 10.5), unit="m/s",
            )
            p.end()
            return
        if self.chart_mode == "motors":
            parsed = []
            max_m = 0
            for r in self.records:
                raw_m = r.get("motor_forces_n", "[]")
                try:
                    arr = json.loads(raw_m) if isinstance(raw_m, str) else list(raw_m)
                except Exception:
                    arr = []
                parsed.append(arr)
                max_m = max(max_m, len(arr))
            if max_m == 0:
                self._draw_panel(p, QRectF(2, 2, w - 4, h - 4),
                                 "Per-Motor Thrust (N) — No motor data" if en else "Lực đẩy từng Motor (N) — Chưa có dữ liệu motor",
                                 [("M1", [0.0 for _ in self.records], QColor(THEME["cyan"]), False, False)],
                                 y_min=0.0, y_max=10.0, unit="N")
                p.end()
                return
            pal = [QColor("#7bf1e1"), QColor("#fbbf24"), QColor("#38bdf8"), QColor("#f472b6"),
                   QColor("#34d399"), QColor("#fb923c"), QColor("#c084fc"), QColor("#f87171")]
            series = []
            peak_f = 1.0
            for mi in range(min(max_m, 8)):
                vals = [arr[mi] if mi < len(arr) else 0.0 for arr in parsed]
                peak_f = max(peak_f, max(vals, default=0.0))
                series.append((f"M{mi + 1}", vals, pal[mi % len(pal)], False, False))
            self._draw_panel(
                p, QRectF(2, 2, w - 4, h - 4),
                (f"Per-Motor Thrust (M1–M{min(max_m, 8)}, N)" if en else f"Lực đẩy từng Motor (M1–M{min(max_m, 8)}, đơn vị N)"),
                series, y_min=0.0, y_max=max(4.0, peak_f * 1.18), unit="N",
            )
            p.end()
            return

        alts = [r["alt_m"] for r in self.records]
        tgts = [r["target_alt_m"] for r in self.records]
        max_alt = max(alts)
        max_alt_i = alts.index(max_alt)
        self._draw_panel(
            p, QRectF(2, 2, w - 4, half_h),
            "1. Altitude Response & PID Overshoot (m)" if en else "1. Đáp ứng độ cao & PID Overshoot (m)",
            [
                ("Target (target_alt)" if en else "Đặt (target_alt)", tgts, QColor("#94a3b8"), True, False),
                ("Actual (alt_m)" if en else "Thực tế (alt_m)", alts, QColor(THEME["cyan"]), False, True),
            ],
            y_min=0.0,
            y_max=max(max_alt, max(tgts), 25.0) * 1.18,
            unit="m",
            callout=(max_alt_i, max_alt, f"MAX {max_alt:.1f}m", QColor(THEME["cyan"])),
        )
        vcells = [r["voltage_v"] / self.cells for r in self.records]
        currents = [r["current_a"] for r in self.records]
        peak_i = max(currents) if currents else 0.0
        i_scale = max(peak_i * 1.15, 30.0)
        i_norm = [3.0 + (c / i_scale) * 1.35 for c in currents]
        min_v = min(vcells)
        min_v_i = vcells.index(min_v)
        sag_col = QColor(THEME["crimson"]) if min_v < CELL_LOW_V else QColor(THEME["emerald"])
        self._draw_panel(
            p, QRectF(2, 10 + half_h, w - 4, half_h),
            "2. LiPo Voltage Sag (V/cell) & Current (A)" if en else "2. Sụt áp Pin LiPo (V/cell) & Dòng xả (A)",
            [
                ("V/cell (V)" if en else "Áp/cell (V)", vcells, QColor(THEME["emerald"]), False, True),
                (f"Current (peak {peak_i:.0f}A)" if en else f"Dòng xả (đỉnh {peak_i:.0f}A)", i_norm, QColor("#fb923c"), True, False),
                ("Low 3.50V" if en else "Cảnh báo 3.50V", [CELL_LOW_V for _ in self.records], QColor(THEME["amber"]), True, False),
                ("Cutoff 3.30V", [CELL_CUTOFF_V for _ in self.records], QColor(THEME["crimson"]), True, False),
            ],
            y_min=3.0,
            y_max=4.35,
            unit="V",
            callout=(min_v_i, min_v, f"MIN {min_v:.2f}V", sag_col),
            warn_bands=[(3.30, 3.50, QColor(245, 158, 11, 26)), (3.00, 3.30, QColor(225, 29, 72, 26))],
        )
        p.end()

    def _draw_panel(self, p, rect, title, series_list, y_min, y_max, unit, callout=None, warn_bands=None):
        draw_hud_panel(p, rect, QColor(22, 26, 44, 200), QColor(123, 241, 225, 82), cut=10.0)

        p.setPen(QColor(THEME["text_primary"]))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(QRectF(rect.left() + 14, rect.top() + 8, rect.width() * 0.52, 20), Qt.AlignmentFlag.AlignLeft, title)

        f_leg = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
        p.setFont(f_leg)
        fm = QFontMetrics(f_leg)
        lx = rect.right() - 14
        for name, _, col, _, _ in reversed(series_list):
            label = f"● {name}"
            tw = fm.horizontalAdvance(label) + 12
            lx -= tw
            if lx > rect.left() + rect.width() * 0.44:
                p.setPen(col)
                p.drawText(QRectF(lx, rect.top() + 8, tw, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)

        pad_l, pad_r, pad_t, pad_b = 52, (64 if unit=="V" else 18), 34, 22
        px0, py0 = rect.left() + pad_l, rect.top() + pad_t
        pw = max(20, rect.width() - pad_l - pad_r)
        ph = max(20, rect.height() - pad_t - pad_b)

        def val_to_y(val):
            return py0 + ph - (max(y_min, min(y_max, val)) - y_min) / max(0.01, (y_max - y_min)) * ph

        # Optional voltage danger bands
        if warn_bands:
            p.setPen(Qt.PenStyle.NoPen)
            for lo, hi, band_c in warn_bands:
                y_hi = val_to_y(hi)
                y_lo = val_to_y(lo)
                p.setBrush(band_c)
                p.drawRect(QRectF(px0, y_hi, pw, max(1.0, y_lo - y_hi)))

        # Horizontal & vertical dashed gridlines
        for g in range(5):
            frac = g / 4.0
            gy = py0 + ph - frac * ph
            val = y_min + frac * (y_max - y_min)
            p.setPen(QPen(QColor("#2e3352"), 1.0))
            p.drawLine(QPointF(px0, gy), QPointF(px0 + pw, gy))
            p.setPen(QColor(THEME["text_muted"]))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QRectF(rect.left() + 4, gy - 8, 44, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{val:.1f}{unit}")
            if unit == "V":
                amps = frac * max(30., 1.15*max(r["current_a"] for r in self.records))
                p.setPen(QColor("#fb923c"))
                p.drawText(QRectF(px0+pw+4,gy-8,57,16), Qt.AlignmentFlag.AlignVCenter, f"{amps:.1f} A")
        for vg in range(1, 4):
            vx = px0 + pw * (vg / 4.0)
            p.setPen(QPen(QColor("#272b45"), 1.0, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(vx, py0), QPointF(vx, py0 + ph))

        t0 = self.records[0]["time_s"]
        t1 = max(t0 + 0.1, self.records[-1]["time_s"])
        n_pts = len(self.records)
        step = max(1, n_pts // 1400)
        sample_idx = list(range(0, n_pts, step))
        if sample_idx[-1] != n_pts - 1:
            sample_idx.append(n_pts - 1)

        for _, vals, col, dashed, fill_area in series_list:
            path = QPainterPath()
            area = QPainterPath()
            pts = []
            for k_i, i in enumerate(sample_idx):
                x = px0 + ((self.records[i]["time_s"] - t0) / (t1 - t0)) * pw
                y = val_to_y(vals[i])
                pts.append(QPointF(x, y))
                if k_i == 0:
                    path.moveTo(x, y)
                    area.moveTo(x, py0 + ph)
                    area.lineTo(x, y)
                else:
                    path.lineTo(x, y)
                    area.lineTo(x, y)
            if fill_area and pts:
                area.lineTo(pts[-1].x(), py0 + ph)
                area.closeSubpath()
                grad = QLinearGradient(0, py0, 0, py0 + ph)
                grad.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), 68))
                grad.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 4))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(grad)
                p.drawPath(area)

            pen = QPen(col, 1.4 if dashed else 2.2)
            if dashed:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

        # Peak / Min Sag callout marker
        if callout is not None:
            idx_c, val_c, label_c, col_c = callout
            cx_pt = px0 + ((self.records[idx_c]["time_s"] - t0) / (t1 - t0)) * pw
            cy_pt = val_to_y(val_c)
            p.setBrush(col_c)
            p.setPen(QPen(QColor("#fdf6e3"), 1.3))
            p.drawEllipse(QPointF(cx_pt, cy_pt), 4.2, 4.2)
            tag_w = 88.0
            tx = max(px0 + 4, min(px0 + pw - tag_w - 4, cx_pt - tag_w * 0.5))
            ty = cy_pt - 22 if cy_pt > py0 + 24 else cy_pt + 8
            tag_r = QRectF(tx, ty, tag_w, 17)
            p.setBrush(QColor(24, 27, 46, 236))
            p.setPen(QPen(col_c, 1.1))
            p.drawRoundedRect(tag_r, 5.0, 5.0)
            p.setPen(col_c)
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            p.drawText(tag_r, Qt.AlignmentFlag.AlignCenter, label_c)

        p.setPen(QColor(THEME["text_muted"]))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(px0, rect.bottom() - 5), f"t={t0:.1f}s")
        p.drawText(QPointF(px0 + pw - 58, rect.bottom() - 5), f"t={t1:.1f}s")


# ---------------------------------------------------------------------------
# Lớp chuyển cảnh mờ dịu (an toàn cho QOpenGLWidget) & Nền mờ Hộp Đen
# ---------------------------------------------------------------------------
class _TransitionVeil(QWidget):
    """Lớp phủ mờ mượt mà chuyển cảnh giữa các màn hình mà không làm nháy OpenGL."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._alpha = 0.0
        self._anim = QPropertyAnimation(self, b"veilAlpha", self)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._mid_cb = None
        self._phase = "idle"
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()
        self._anim.finished.connect(self._on_finished)

    def get_veil_alpha(self) -> float:
        return self._alpha

    def set_veil_alpha(self, v: float):
        self._alpha = max(0.0, min(1.0, float(v)))
        self.update()

    veilAlpha = pyqtProperty(float, get_veil_alpha, set_veil_alpha)

    def transition(self, mid_cb, fade_in_ms: int = 210, fade_out_ms: int = 250):
        self._anim.stop()
        self._mid_cb = mid_cb
        self._fade_out_ms = fade_out_ms
        self._phase = "in"
        if self.parentWidget() is not None:
            self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self._anim.setDuration(fade_in_ms)
        self._anim.setStartValue(self._alpha)
        self._anim.setEndValue(0.86)
        self._anim.start()

    def _on_finished(self):
        if self._phase == "in":
            cb = self._mid_cb
            self._mid_cb = None
            if cb is not None:
                cb()
            self._phase = "out"
            self._anim.setDuration(getattr(self, "_fade_out_ms", 250))
            self._anim.setStartValue(0.86)
            self._anim.setEndValue(0.0)
            self._anim.start()
        else:
            self._phase = "idle"
            self.hide()

    def paintEvent(self, ev):
        if self._alpha > 0.004:
            p = QPainter(self)
            p.fillRect(self.rect(), QColor(21, 23, 40, int(self._alpha * 255)))
            p.end()


class _MissionDiagram(QWidget):
    """Plan view of the selected mission. Segments show order only."""
    def __init__(self):
        super().__init__()
        self.mission = None
        self.setMinimumHeight(58)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Expanding)

    def paintEvent(self, event):
        if not self.mission:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h = self.width(),self.height()
        p.fillRect(self.rect(),QColor("#091827"))
        p.setPen(QPen(QColor(106,185,202,35),1))
        for x in range(0,w,19):
            p.drawLine(x,0,x,h)
        for y in range(0,h,19):
            p.drawLine(0,y,w,y)
        pts = [self.mission["home"]]+[(t["x"],t["y"]) for t in self.mission["targets"]]
        xs,ys = zip(*pts)
        scale=min((w-32)/max(1,max(xs)-min(xs)),(h-28)/max(1,max(ys)-min(ys)))
        path=[QPointF(w/2+(x-(min(xs)+max(xs))/2)*scale,h/2+(y-(min(ys)+max(ys))/2)*scale) for x,y in pts]
        p.setPen(QPen(QColor("#74ddce"),1.6,Qt.PenStyle.DashLine))
        for a,b in zip(path,path[1:]):
            p.drawLine(a,b)
        p.setFont(QFont("Consolas",8,QFont.Weight.Bold))
        for i,pt in enumerate(path):
            p.setBrush(QColor("#ffc452" if not i else "#82f5e2"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(pt,9,9)
            p.setPen(QColor("#081a28"))
            p.drawText(QRectF(pt.x()-9,pt.y()-9,18,18),Qt.AlignmentFlag.AlignCenter,str(i) if i else "H")
        p.end()


class _ScenePreview(QWidget):
    """Aspect-fill the card without stretching the horizon or the drone."""
    def __init__(self, photo, focus=.58):
        super().__init__()
        self.photo = photo
        self.focus = focus
        self.setMinimumHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        if self.photo.isNull():
            return
        w,h = self.width(),self.height()
        scale = max(w/self.photo.width(), h/self.photo.height())
        sw,sh = w/scale,h/scale
        top = min(self.photo.height()-sh,max(0.,self.photo.height()*self.focus-sh*.5))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0,0,w,h),9,9)
        p.setClipPath(clip)
        p.drawPixmap(QRectF(0,0,w,h),self.photo,QRectF((self.photo.width()-sw)/2,top,sw,sh))
        p.end()


class _SelectableCard(QFrame):
    """Keyboard-accessible selection card supporting click + Tab focus + Enter/Space."""

    def __init__(self, on_activate, parent=None):
        super().__init__(parent)
        self._on_activate = on_activate
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self._on_activate()
            ev.accept()
            return
        super().mousePressEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._on_activate()
            ev.accept()
            return
        super().keyPressEvent(ev)


class _BlurredBackdropPage(QWidget):
    """Trang Hộp Đen với nền là cảnh 3D vừa chơi đã làm mờ dịu kèm lớp phủ kính tối."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._backdrop = QPixmap()
        self._brightness_pct = 100

    def set_backdrop(self, pixmap: QPixmap):
        self._backdrop = pixmap if (pixmap is not None and not pixmap.isNull()) else QPixmap()
        self.update()

    def set_brightness(self, pct: int):
        self._brightness_pct = max(70, min(130, int(pct)))
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        w, h = self.width(), self.height()
        if not self._backdrop.isNull():
            bw, bh = float(self._backdrop.width()), float(self._backdrop.height())
            if bw > 0 and bh > 0:
                scale = max(w / bw, h / bh)
                sw, sh = w / scale, h / scale
                sx, sy = (bw - sw) * 0.5, (bh - sh) * 0.5
                p.drawPixmap(QRectF(0, 0, w, h), self._backdrop, QRectF(sx, sy, sw, sh))
            p.fillRect(0, 0, w, h, QColor(5, 15, 30, 206))
        else:
            grad = QLinearGradient(0, 0, 0, h)
            grad.setColorAt(0.0, QColor("#2a213d"))
            grad.setColorAt(0.55, QColor("#1b1d34"))
            grad.setColorAt(1.0, QColor("#131526"))
            p.fillRect(0, 0, w, h, grad)
        diff = self._brightness_pct - 100
        if diff < -1:
            p.fillRect(0, 0, w, h, QColor(8, 10, 18, min(125, int(-diff * 3.0))))
        elif diff > 1:
            p.fillRect(0, 0, w, h, QColor(255, 250, 238, min(64, int(diff * 1.7))))
        p.end()


# ---------------------------------------------------------------------------
# Cửa sổ Chính 5 Bước: Nhiệm vụ -> Thời tiết -> Xưởng 3D -> Bay 3D -> Hộp đen
# (Giữ nguyên index stack: 0=Hangar, 1=Flight, 2=Blackbox, 3=Mission, 4=Weather)
# ---------------------------------------------------------------------------
class PyGCSMainWindow(QMainWindow):
    _VK_MAP = {
        0x20: Qt.Key.Key_Space,
        0x21: Qt.Key.Key_PageUp,
        0x22: Qt.Key.Key_PageDown,
        0x25: Qt.Key.Key_Left,
        0x26: Qt.Key.Key_Up,
        0x27: Qt.Key.Key_Right,
        0x28: Qt.Key.Key_Down,
        0x41: Qt.Key.Key_A,
        0x42: Qt.Key.Key_B,
        0x43: Qt.Key.Key_C,
        0x44: Qt.Key.Key_D,
        0x45: Qt.Key.Key_E,
        0x46: Qt.Key.Key_F,
        0x47: Qt.Key.Key_G,
        0x48: Qt.Key.Key_H,
        0x4C: Qt.Key.Key_L,
        0x4D: Qt.Key.Key_M,
        0x4E: Qt.Key.Key_N,
        0x50: Qt.Key.Key_P,
        0x51: Qt.Key.Key_Q,
        0x52: Qt.Key.Key_R,
        0x53: Qt.Key.Key_S,
        0x54: Qt.Key.Key_T,
        0x56: Qt.Key.Key_V,
        0x57: Qt.Key.Key_W,
    }
    _KEY_COMMANDS = {
        Qt.Key.Key_G: "AUTO",
        Qt.Key.Key_L: "LAND",
        Qt.Key.Key_Exclam: "INJECT_MOTOR_FAIL",
        Qt.Key.Key_T: "QUICK_TAKEOFF",
        Qt.Key.Key_F: "PAYLOAD_TRIGGER",
        Qt.Key.Key_Return: "PAYLOAD_TRIGGER",
        Qt.Key.Key_Enter: "PAYLOAD_TRIGGER",
        Qt.Key.Key_H: "RTL",
        Qt.Key.Key_C: "TOGGLE_HEADING_MODE",
        Qt.Key.Key_M: "TOGGLE_MANUAL_MODE",
    }
    _FLIGHT_KEYS = frozenset((
        Qt.Key.Key_W, Qt.Key.Key_S, Qt.Key.Key_A, Qt.Key.Key_D,
        Qt.Key.Key_Q, Qt.Key.Key_E,
        Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right,
        Qt.Key.Key_Space, Qt.Key.Key_Shift, Qt.Key.Key_Control,
        Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
    ))
    _TAKEOFF_TRIGGER_KEYS = frozenset((Qt.Key.Key_Space, Qt.Key.Key_PageUp, Qt.Key.Key_W, Qt.Key.Key_Up))

    def __init__(self):
        super().__init__()
        self.setWindowTitle("CODE UAV TO PASS — Xưởng Chế Tạo & Bay Drone (100% Python + OpenGL)")
        self.resize(1366, 780)
        self.setMinimumSize(960, 620)

        first_preset = next(iter(PRESET_BUILDS.keys()))
        self.build_names = dict(PRESET_BUILDS[first_preset])
        self.build_names["livery"] = "FPV Neon Volt"
        self.build_names["face_style"] = FACE_STYLES[0]
        self.mission_name = next(iter(MISSIONS.keys()))
        self.map_id = MISSIONS[self.mission_name].get("default_map", "canyon")
        self.weather_id = "clear"
        self._custom_build_open = False
        self.settings = load_settings()
        self.flight_blocks = ["TAKEOFF", "ALL_TARGETS", "RTL"]
        self.sim = UAVSimulator(self.build_names, self.mission_name)
        self.sim.set_map(self.map_id)
        self.sim.set_weather(self.weather_id)
        self.link = UAVLinkAdapter(self.sim)
        self.bb = BlackboxRecorder(sample_interval_s=0.05)
        self._accumulator = 0.
        self.log_dir = os.path.join(os.path.dirname(__file__),"blackbox_logs")
        self._saved_record = None
        self.testing = False
        self.sfx = SoundFX(volume_pct=int(self.settings.get("volume_pct", 80)))
        self.sfx.enabled = bool(self.settings.get("sound_enabled", True))
        self.rotor_sfx = RotorAudioEngine()
        self.rotor_sfx.set_volume(int(self.settings.get("volume_pct", 80)))
        self.rotor_sfx.enabled = bool(self.settings.get("sound_enabled", True)) and bool(self.settings.get("rotor_audio_enabled", True))
        self.gamepad = GamepadInput(mode=2)
        self.sitl = SITLBridge()
        load_saved_custom_missions()
        self.pressed_keys = set()
        self._dirty_build = False
        self._next_bb_refresh = 0.0
        self._last_sky_mode = self.settings.get("sky_mode", "auto")

        # Let the isolated HUD load Qt and fonts while the main UI is built.
        if sys.platform == "win32":
            self._prepare_flight_hud()
        if QApplication.platformName() != "offscreen":
            QTimer.singleShot(700, self._warm_audio)
        self._build_ui()
        self.hangar_gl.set_map(self.map_id)
        self.topbar.setVisible(False)
        self._apply_settings(self.settings, initial=True)
        self._sync_hangar()
        self._dirty_build = False
        self._refresh_mission_ui()
        self._refresh_mission_cards()
        self._refresh_map_cards()
        self._refresh_weather_cards()
        self._refresh_block_chain()

        # Vòng lặp 60 FPS
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.last_frame = time.perf_counter()
        self.next_panel_update = 0
        self.timer.timeout.connect(self._frame)
        self.timer.start(16)

        qApp = QApplication.instance()
        qApp.installEventFilter(self)

    def _no_focus(self, *widgets):
        for w in widgets:
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        vbox = QVBoxLayout(root)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        # ---- Top Navigation Bar (ẩn 100% trên màn hình chào!) ----
        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(46)
        self.topbar = topbar
        tb = QHBoxLayout(topbar)
        tb.setContentsMargins(10, 0, 10, 0)
        tb.setSpacing(4)

        btn_brand = QPushButton("CODE UAV TO PASS")
        btn_brand.setFlat(True)
        btn_brand.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_brand.setToolTip("Về Trang chủ 3D")
        btn_brand.setIcon(make_icon("drone", THEME["cyan"], 15))
        btn_brand.setIconSize(QSize(15, 15))
        btn_brand.setStyleSheet(
            f"QPushButton{{background:transparent;border:none;color:{THEME['text_primary']};"
            "font-size:13px;font-weight:700;letter-spacing:0.3px;padding:2px 4px;min-width:0px;}}"
            f"QPushButton:hover{{color:{THEME['cyan']};}}"
        )
        btn_brand.clicked.connect(self.open_title_screen)
        self._no_focus(btn_brand)
        tb.addWidget(btn_brand)
        tb.addStretch(1)

        nav_dock = QFrame()
        nav_dock.setObjectName("NavDock")
        nd_lay = QHBoxLayout(nav_dock)
        nd_lay.setContentsMargins(3, 3, 3, 3)
        nd_lay.setSpacing(2)
        self._step_nav_btns = {}
        self._step_nav_icons = {
            3: "sar",
            4: "compass",
            0: "hangar",
            1: "cockpit",
            2: "blackbox",
        }
        nav_specs = [
            (3, "1. Nhiệm vụ", "sar"),
            (4, "2. Thời tiết", "compass"),
            (0, "3. Xưởng 3D", "hangar"),
            (1, "4. Bay 3D", "cockpit"),
            (2, "5. Hộp đen", "blackbox"),
        ]
        for page_idx, text, icon_name in nav_specs:
            b = QPushButton(text)
            b.setObjectName("NavBtn")
            b.setStyleSheet("padding:4px 6px;font-size:11px;min-width:0px;")
            b.setIcon(make_icon(icon_name, THEME["cyan"] if page_idx == 0 else THEME["text_secondary"], 12))
            b.setIconSize(QSize(12, 12))
            b.setProperty("active", page_idx == 0)
            b.clicked.connect(lambda _=False, i=page_idx: self.switch_tab(i, animated=True))
            self._no_focus(b)
            nd_lay.addWidget(b)
            self._step_nav_btns[page_idx] = b
        # Giữ self.nav_btns theo thứ tự [0=Hangar, 1=Flight, 2=Blackbox] để tương thích
        self.nav_btns = [self._step_nav_btns[0], self._step_nav_btns[1], self._step_nav_btns[2]]
        tb.addWidget(nav_dock)

        tb.addStretch(1)
        util_specs = [
            ("btn_toggle_side", "Bảng", "panel", THEME["text_secondary"], "Ẩn/hiện bảng điều khiển [Tab]", self._toggle_side_panel, False),
            ("btn_settings", "Cài đặt", "gear", THEME["cyan"], "Cài đặt Bầu trời, Độ sáng, Âm thanh, Ngôn ngữ & Riêng tư", self._open_settings, True),
            ("btn_sfx", "Loa", "sound_on", THEME["emerald"], "Bật/Tắt âm thanh Kalimba", self._toggle_sfx, True),
            ("btn_pause", "Dừng", "pause", THEME["text_secondary"], "Tạm dừng / Tiếp tục [Esc]", self._toggle_pause, True),
            ("btn_reset_top", "Lại", "reset", THEME["amber"], "Bay lại từ đầu [R]", self._reset_flight, True),
        ]
        for attr, text, ic, col, tip, handler, visible in util_specs:
            btn = QPushButton(text)
            btn.setObjectName("UtilBtn")
            btn.setToolTip(tip)
            btn.setIcon(make_icon(ic, col, 12))
            btn.setIconSize(QSize(12, 12))
            btn.setVisible(visible)
            btn.clicked.connect(handler)
            self._no_focus(btn)
            setattr(self, attr, btn)
            tb.addWidget(btn)
        vbox.addWidget(topbar)

        self._corner_settings_btns = []
        self._step_bar_btns = []

        # ---- 6 Pages (index cố định: 0=Hangar, 1=Flight, 2=Blackbox, 3=Mission, 4=Weather, 5=Map) ----
        self.stack = QStackedWidget()
        self.stack.addWidget(self._create_hangar_page())
        self.stack.addWidget(self._create_flight_page())
        self.stack.addWidget(self._create_blackbox_page())
        self.stack.addWidget(self._create_mission_page())
        self.stack.addWidget(self._create_weather_page())
        self.stack.addWidget(self._create_map_page())
        vbox.addWidget(self.stack, 1)

        # Lớp phủ chuyển cảnh mượt trên centralWidget
        self._veil = _TransitionVeil(root)

    def _make_corner_settings_btn(self):
        b = QPushButton("Cài đặt")
        b.setObjectName("UtilBtn")
        b.setIcon(make_icon("gear", THEME["cyan"], 13))
        b.setIconSize(QSize(13, 13))
        b.setFixedHeight(32)
        b.setStyleSheet(
            "QPushButton{background:rgba(20,24,42,212);border:1px solid rgba(123,241,225,135);"
            "border-radius:9px;padding:4px 12px;color:#fdf6e3;font-size:12px;font-weight:700;}"
            "QPushButton:hover{border-color:#7bf1e1;background:#293052;}"
            "QPushButton:focus{border:2px solid #fbbf24;}"
        )
        b.clicked.connect(lambda: self._open_settings(flight_pause_mode=False))
        self._corner_settings_btns.append(b)
        return b

    def _make_step_bar(self, active_page: int):
        """Compact clickable Step 1–4 breadcrumb for Wizard pages (hidden on Title & Flight)."""
        bar = QWidget()
        bar.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 2)
        row.setSpacing(6)
        for idx_s, page_id in enumerate((3, 5, 4, 0)):
            if idx_s > 0:
                sep = QLabel("→")
                sep.setStyleSheet(f"color:{THEME['text_muted']};font-size:11px;font-weight:700;")
                row.addWidget(sep)
            btn = QPushButton(tr("vi", "step_nav", {}).get(page_id, ""))
            is_act = (page_id == active_page)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(26)
            if is_act:
                btn.setStyleSheet(
                    "QPushButton{background:rgba(123,241,225,36);border:1.5px solid #7bf1e1;"
                    "border-radius:7px;padding:2px 10px;color:#7bf1e1;font-size:11px;font-weight:800;}"
                    "QPushButton:focus{border:2px solid #fbbf24;}"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton{background:rgba(20,24,42,190);border:1px solid rgba(148,163,184,70);"
                    "border-radius:7px;padding:2px 10px;color:#cbd5e1;font-size:11px;font-weight:600;}"
                    "QPushButton:hover{border-color:#7bf1e1;color:#fdf6e3;}"
                    "QPushButton:focus{border:2px solid #fbbf24;}"
                )
            btn.clicked.connect(lambda _=False, pid=page_id: self.switch_tab(pid, animated=True))
            row.addWidget(btn)
            self._step_bar_btns.append((page_id, btn))
        row.addStretch(1)
        return bar

    # ---------------- BƯỚC 4 (Index 0): ĐỀ XUẤT & XƯỞNG 3D ----------------
    def _create_hangar_page(self):
        page = _BlurredBackdropPage()
        self.hangar_page = page
        hl = QHBoxLayout(page)
        hl.setContentsMargins(12, 12, 12, 12)
        hl.setSpacing(12)

        # Cột cấu hình bên trái độ đục cao (không lọt hạt mưa mờ phía sau chữ)
        left_shell = QFrame()
        left_shell.setObjectName("Panel")
        left_shell.setStyleSheet(
            "QFrame#Panel{background:rgba(18,22,38,242);border:1px solid rgba(123,241,225,105);border-radius:14px;}"
        )
        left_shell.setFixedWidth(422)
        shell_v = QVBoxLayout(left_shell)
        shell_v.setContentsMargins(12, 10, 12, 10)
        shell_v.setSpacing(8)

        # Header nhỏ trong xưởng (thay TopBar: quay lại Thời tiết & nút Cài đặt góc)
        h_top = QHBoxLayout()
        btn_back_w = QPushButton("← Thời tiết")
        btn_back_w.setObjectName("UtilBtn")
        btn_back_w.clicked.connect(lambda: self.switch_tab(4, animated=True))
        self.btn_hangar_back = btn_back_w
        h_step = QLabel("BƯỚC 4 / 6 • XƯỞNG 3D")
        h_step.setStyleSheet(f"color:{THEME['cyan']};font-size:10px;font-weight:700;letter-spacing:0.8px;")
        self.lbl_hangar_step = h_step
        btn_set_h = self._make_corner_settings_btn()
        btn_set_h.setFixedHeight(26)
        btn_set_h.setStyleSheet(
            "QPushButton{background:rgba(20,24,42,220);border:1px solid rgba(123,241,225,115);"
            "border-radius:7px;padding:2px 9px;color:#fdf6e3;font-size:11px;font-weight:700;}"
            "QPushButton:hover{border-color:#7bf1e1;}"
            "QPushButton:focus{border:2px solid #fbbf24;}"
        )
        h_top.addWidget(btn_back_w)
        h_top.addStretch(1)
        h_top.addWidget(h_step)
        h_top.addStretch(1)
        h_top.addWidget(btn_set_h)
        shell_v.addLayout(h_top)

        left_inner = QWidget()
        left_inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lv = QVBoxLayout(left_inner)
        lv.setContentsMargins(0, 0, 4, 0)
        lv.setSpacing(7)

        # Danh sách Drone ĐƯỢC LỌC theo đúng nhiệm vụ đã chọn (đã bỏ mục đề xuất trên cùng!)
        lbl_md = QLabel("Drone phù hợp với nhiệm vụ")
        lbl_md.setObjectName("SectionLbl")
        self.lbl_hangar_drones = lbl_md
        lv.addWidget(lbl_md)

        self._mission_drone_host = QWidget()
        self._mission_drone_host.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._mission_drone_box = QVBoxLayout(self._mission_drone_host)
        self._mission_drone_box.setContentsMargins(0, 0, 0, 0)
        self._mission_drone_box.setSpacing(6)
        lv.addWidget(self._mission_drone_host)

        # Nút Tự Build (mặc định thu gọn, bấm mới xổ chọn linh kiện!)
        self.btn_toggle_custom = QPushButton("Tự lắp ráp (Tự build linh kiện)  ▾")
        self.btn_toggle_custom.setCheckable(True)
        self.btn_toggle_custom.setChecked(False)
        self.btn_toggle_custom.setMinimumHeight(38)
        self.btn_toggle_custom.setStyleSheet(
            "QPushButton{background:rgba(30,36,60,220);border:1px solid rgba(123,241,225,130);"
            "border-radius:10px;padding:6px 12px;color:#7bf1e1;font-size:12px;font-weight:700;text-align:left;}"
            "QPushButton:checked{background:rgba(123,241,225,30);border:1.5px solid #7bf1e1;}"
            "QPushButton:hover{background:rgba(44,52,82,235);}"
            "QPushButton:focus{border:2px solid #fbbf24;}"
        )
        self.btn_toggle_custom.toggled.connect(self._toggle_custom_build_panel)
        lv.addWidget(self.btn_toggle_custom)

        self.custom_build_panel = QWidget()
        self.custom_build_panel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        cv = QVBoxLayout(self.custom_build_panel)
        cv.setContentsMargins(0, 2, 0, 0)
        cv.setSpacing(5)

        self.cmb_mission = QComboBox()
        self.cmb_mission.addItems(list(MISSIONS.keys()))
        self.cmb_mission.currentTextChanged.connect(self._on_mission_changed)
        self.cmb_mission.setVisible(False)
        cv.addWidget(self.cmb_mission)

        lbl_p = QLabel("Linh kiện, Màu sơn & Biểu cảm")
        lbl_p.setObjectName("SectionLbl")
        self.lbl_parts_hdr = lbl_p
        cv.addWidget(lbl_p)

        self.combos = {}
        self._part_labels = {}
        specs = [
            ("frame", "Khung máy bay", list(FRAMES.keys())),
            ("motor", "Động cơ + ESC", list(MOTORS.keys())),
            ("prop", "Cánh quạt", list(PROPS.keys())),
            ("battery", "Pin LiPo", list(BATTERIES.keys())),
            ("payload", "Tải nhiệm vụ", list(PAYLOADS.keys())),
        ]
        init_lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        for key, label, items in specs:
            row = QHBoxLayout()
            l_w = QLabel(label)
            l_w.setFixedWidth(100)
            l_w.setStyleSheet(f"color:{THEME['text_secondary']};font-weight:600;font-size:12px;")
            self._part_labels[key] = l_w
            cb = QComboBox()
            for item_k in items:
                cb.addItem(part_display(init_lang, item_k), item_k)
            self._set_combo_by_data(cb, self.build_names[key])
            cb.currentIndexChanged.connect(lambda _idx, c=cb, k=key: self._on_part_changed(k, c.currentData()))
            row.addWidget(l_w)
            row.addWidget(cb, 1)
            cv.addLayout(row)
            self.combos[key] = cb

        self.livery_picker = LiveryPickerWidget(self.build_names.get("livery", "FPV Neon Volt"))
        self.livery_picker.liveryChanged.connect(self._on_livery_changed)
        cv.addWidget(self.livery_picker)

        self.face_picker = FacePickerWidget(self.build_names.get("face_style", FACE_STYLES[0]))
        self.face_picker.faceChanged.connect(self._on_face_changed)
        cv.addWidget(self.face_picker)

        self.chk_spin = QCheckBox("Chạy thử quay cánh quạt trên bàn xoay 3D")
        self.chk_spin.setChecked(True)
        self.chk_spin.toggled.connect(lambda c: self.hangar_gl.set_spin_test(c))
        cv.addWidget(self.chk_spin)

        lbl_check_hdr = QLabel("Kiểm định & Hiệu suất Pin")
        lbl_check_hdr.setObjectName("SectionLbl")
        self.lbl_check_hdr = lbl_check_hdr
        cv.addWidget(lbl_check_hdr)

        self.lbl_checks = QLabel()
        self.lbl_checks.setWordWrap(True)
        self.lbl_checks.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self.lbl_checks.setStyleSheet(
            f"background:{THEME['bg_well']};border:1px solid {THEME['border_subtle']};"
            "padding:6px 8px;border-radius:9px;font-size:11px;line-height:122%;"
        )
        self.bat_curve = BatteryCurveWidget()
        self.custom_build_panel.setVisible(False)
        lv.addWidget(self.custom_build_panel)
        self.component_list = QLabel()
        self.component_list.setWordWrap(True)
        self.component_list.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Minimum)
        self.component_list.setStyleSheet("background:#0a1929;border-radius:10px;padding:12px;font-size:12px;color:#dfedf9;")
        lv.addWidget(self.component_list)
        # Keep engineering validation checks & battery curve visible outside Custom Build so left panel has zero dead space
        lv.addWidget(self.lbl_checks)
        lv.addWidget(self.bat_curve)
        lv.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(left_inner)
        shell_v.addWidget(scroll, 1)

        self.btn_deploy = QPushButton("Bắt đầu bay 3D")
        self.btn_deploy.setObjectName("PrimaryCTA")
        self.btn_deploy.setIcon(make_icon("takeoff", "#0f172a", 15))
        self.btn_deploy.setIconSize(QSize(15, 15))
        self.btn_deploy.clicked.connect(self._deploy_to_flight)
        parts_row = QHBoxLayout()
        parts_row.setSpacing(6)
        parts = QPushButton("Tách tầng 3D")
        parts.setCheckable(True)
        parts.toggled.connect(lambda on: setattr(self.hangar_gl, "exploded", on))
        self.btn_exploded = parts
        btn_vec = QPushButton("Vector && CoG")
        btn_vec.setCheckable(True)
        btn_vec.setChecked(False)
        btn_vec.toggled.connect(lambda on: (setattr(self.hangar_gl, "show_vectors", bool(on)), self.hangar_gl.gl.update()))
        self.chk_vectors = btn_vec
        parts_row.addWidget(parts, 1)
        parts_row.addWidget(btn_vec, 1)
        shell_v.addLayout(parts_row)
        hangar_tools = QHBoxLayout()
        hangar_tools.setSpacing(6)
        learn = QPushButton("Cấu tạo UAV")
        learn.clicked.connect(lambda: self.open_lab(2))
        self.btn_anatomy = learn
        btn_cmp = QPushButton("So sánh UAV")
        btn_cmp.clicked.connect(lambda: self._open_compare(0))
        self.btn_compare_uav = btn_cmp
        hangar_tools.addWidget(learn, 1)
        hangar_tools.addWidget(btn_cmp, 1)
        shell_v.addLayout(hangar_tools)
        dep_row = QHBoxLayout()
        dep_row.setSpacing(6)
        btn_range = QPushButton("Bay thử nghiệm")
        btn_range.setObjectName("CmdBtn")
        btn_range.setIcon(make_icon("compass", THEME["cyan"], 14))
        btn_range.clicked.connect(self._enter_test_range)
        self.btn_test_range = btn_range
        dep_row.addWidget(btn_range, 1)
        dep_row.addWidget(self.btn_deploy, 1)
        shell_v.addLayout(dep_row)
        hl.addWidget(left_shell)

        # Hangar 3D bên phải
        right_frame = QFrame()
        right_frame.setObjectName("Panel")
        rv = QVBoxLayout(right_frame)
        rv.setContentsMargins(4, 4, 4, 4)
        self.hangar_gl = HangarGLWidget()
        rv.addWidget(self.hangar_gl)
        hl.addWidget(right_frame, 1)
        return page

    # ---------------- TAB 2: BUỒNG LÁI BAY 3D ----------------
    def _create_flight_page(self):
        page = QWidget()
        hl = QHBoxLayout(page)
        hl.setContentsMargins(8, 8, 8, 8)
        hl.setSpacing(8)

        # Khung cảnh bay 3D chính
        gl_wrap = QFrame()
        gl_wrap.setObjectName("Panel")
        gl_box = QVBoxLayout(gl_wrap)
        gl_box.setContentsMargins(2, 2, 2, 2)
        self.flight_gl = FlightGLWidget()
        self.flight_gl.sticksChanged.connect(self._on_virtual_sticks)
        self.flight_gl.yawSteered.connect(self._on_mouse_steer_yaw)
        self.flight_gl.retryRequested.connect(self._reset_flight)
        self.flight_gl.resumeRequested.connect(lambda: self._open_settings(flight_pause_mode=True))
        self.flight_gl.blackboxRequested.connect(lambda: self.switch_tab(2, animated=True))
        self.flight_gl.commandRequested.connect(self._send_simple_cmd)
        self.flight_gl.titleStartRequested.connect(self._on_title_start)
        self.flight_gl.studioRequested.connect(self._on_studio_action)
        self.flight_gl.titleHangarRequested.connect(self._on_title_hangar)
        self.flight_gl.settingsRequested.connect(lambda: self._open_settings(flight_pause_mode=(not self.flight_gl.show_title_screen)))
        self.flight_gl.soundToggleRequested.connect(self._toggle_sfx)
        gl_box.addWidget(self.flight_gl)
        hl.addWidget(gl_wrap, 1)

        # Bảng điều khiển phụ bên phải gọn 2 tab (Mục tiêu | Lệnh & Scratch) + nút thu gọn!
        side = QFrame()
        side.setObjectName("Panel")
        side.setFixedWidth(298)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 8, 10, 8)
        sv.setSpacing(6)

        side_hdr = QHBoxLayout()
        side_hdr.setSpacing(6)
        lbl_obj = QLabel("Nhiệm vụ & Mục tiêu")
        lbl_obj.setObjectName("SectionLbl")
        self.lbl_flight_obj = lbl_obj
        btn_collapse = QPushButton("Thu bảng ▸")
        btn_collapse.setObjectName("UtilBtn")
        btn_collapse.setFixedHeight(24)
        btn_collapse.clicked.connect(self._toggle_side_panel)
        self._no_focus(btn_collapse)
        self.btn_side_collapse = btn_collapse
        side_hdr.addWidget(lbl_obj, 1)
        side_hdr.addWidget(btn_collapse)
        sv.addLayout(side_hdr)

        tab_row = QHBoxLayout()
        tab_row.setSpacing(5)
        self.btn_side_tab_obj = QPushButton("Mục tiêu")
        self.btn_side_tab_cmd = QPushButton("Lệnh && Scratch")
        for ti_b, tb in enumerate((self.btn_side_tab_obj, self.btn_side_tab_cmd)):
            tb.setCheckable(True)
            tb.setChecked(ti_b == 0)
            tb.setMinimumHeight(28)
            tb.setStyleSheet(
                "QPushButton{background:#1b2038;border:1px solid rgba(123,241,225,70);border-radius:7px;"
                "color:#cbd5e1;font-size:11px;font-weight:700;padding:3px 6px;}"
                "QPushButton:checked{background:rgba(123,241,225,34);border:1px solid #7bf1e1;color:#7bf1e1;}"
            )
            tb.clicked.connect(lambda _=False, idx_t=ti_b: self._switch_side_tab(idx_t))
            self._no_focus(tb)
            tab_row.addWidget(tb, 1)
        sv.addLayout(tab_row)

        self.side_stack = QStackedWidget()
        pg_obj = QWidget()
        ov = QVBoxLayout(pg_obj)
        ov.setContentsMargins(0, 2, 0, 0)
        ov.setSpacing(6)

        self.lbl_mission_brief = QLabel()
        self.lbl_mission_brief.setWordWrap(True)
        self.lbl_mission_brief.setMinimumHeight(56)
        self.lbl_mission_brief.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self.lbl_mission_brief.setStyleSheet(
            f"color:{THEME['text_secondary']};font-size:12px;background:{THEME['bg_well']};"
            f"border:1px solid {THEME['border_subtle']};padding:8px;border-radius:9px;"
        )
        ov.addWidget(self.lbl_mission_brief)

        self.target_progress = TargetProgressWidget()
        ov.addWidget(self.target_progress)

        self.technical=QCheckBox("Kỹ thuật · đường chân trời và liên kết")
        self.technical.setChecked(True)
        self.technical.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        ov.addWidget(self.technical)
        live=QPushButton("Đồ thị trực tiếp  ↗")
        live.clicked.connect(self.open_monitor)
        live.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_live_monitor = live
        ov.addWidget(live)
        self.flight_data=FlightReadout()
        self.flight_data.setStyleSheet("background:#0d2533;color:#baf7ed;padding:8px;font: 12px Consolas;border-radius:6px")
        ov.addWidget(self.flight_data)
        lbl_log = QLabel("Nhật ký chuyến bay")
        lbl_log.setObjectName("SectionLbl")
        self.lbl_flight_log = lbl_log
        ov.addWidget(lbl_log)

        self.lbl_events = QLabel()
        self.lbl_events.setWordWrap(True)
        self.lbl_events.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.lbl_events.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.lbl_events.setStyleSheet(
            f"font-family:Consolas;font-size:12px;color:{THEME['cyan']};background:{THEME['bg_well']};"
            f"border:1px solid {THEME['border_subtle']};padding:7px;border-radius:8px;"
        )
        ov.addWidget(self.lbl_events, 1)

        pg_cmd = QWidget()
        cv_s = QVBoxLayout(pg_cmd)
        cv_s.setContentsMargins(0, 2, 0, 0)
        cv_s.setSpacing(6)

        lbl_cmd = QLabel("Bảng lệnh nhanh")
        lbl_cmd.setObjectName("SectionLbl")
        self.lbl_flight_cmds = lbl_cmd
        cv_s.addWidget(lbl_cmd)

        cmd_grid_wrap = QWidget()
        cmd_grid = QGridLayout(cmd_grid_wrap)
        cmd_grid.setContentsMargins(0, 0, 0, 0)
        cmd_grid.setSpacing(5)
        grid_cmds = [
            ("cmd_takeoff", "[T] Cất cánh", "QUICK_TAKEOFF", "PrimaryCTA", "takeoff"),
            ("cmd_payload", "[F] Thực thi tải", "PAYLOAD_TRIGGER", "WarnBtn", "payload"),
            ("cmd_auto", "[G] Bay AUTO", "AUTO", "CmdBtn", "auto"),
            ("cmd_rtl", "[H] Về nhà RTL", "RTL", "CmdBtn", "rtl"),
            ("cmd_land", "[L] Hạ cánh", "LAND", "CmdBtn", "land"),
            ("cmd_hdg", "[C] Mũi FPV/MAP", "TOGGLE_HEADING_MODE", "CmdBtn", "compass"),
            ("cmd_manual", "[M] GPS / Tự do", "TOGGLE_MANUAL_MODE", "CmdBtn", "gps"),
            ("cmd_fail", "[!] Thử lỗi Motor", "INJECT_MOTOR_FAIL", "DangerBtn", "alert"),
        ]
        self._cmd_btns = {}
        for idx_c, (tr_k, label, cmd, obj_name, ic_name) in enumerate(grid_cmds):
            btn = QPushButton(label)
            btn.setObjectName(obj_name)
            ic_col = "#0f172a" if obj_name == "PrimaryCTA" else ("#fde68a" if obj_name == "WarnBtn" else ("#fecaca" if obj_name == "DangerBtn" else THEME["cyan"]))
            btn.setIcon(make_icon(ic_name, ic_col, 13))
            btn.setIconSize(QSize(13, 13))
            btn.clicked.connect(lambda _=False, c=cmd: self._send_simple_cmd(c))
            self._no_focus(btn)
            cmd_grid.addWidget(btn, idx_c // 2, idx_c % 2)
            self._cmd_btns[tr_k] = btn
        cv_s.addWidget(cmd_grid_wrap)

        lbl_blk = QLabel("Lập trình Khối Bay (Scratch)")
        lbl_blk.setObjectName("SectionLbl")
        self.lbl_flight_blocks = lbl_blk
        cv_s.addWidget(lbl_blk)

        blk_palette = QGridLayout()
        blk_palette.setSpacing(4)
        blk_specs = [
            ("blk_takeoff", "+ Cất cánh", "TAKEOFF", "#7bf1e1", 0, 0),
            ("blk_next", "+ Điểm kế", "GOTO_NEXT", "#38bdf8", 0, 1),
            ("blk_all", "+ Tất cả", "ALL_TARGETS", "#60a5fa", 0, 2),
            ("blk_payload", "+ Hành động", "PAYLOAD", "#fbbf24", 1, 0),
            ("blk_orbit", "+ Bay vòng", "ORBIT", "#c084fc", 1, 1),
            ("blk_rtl", "+ Về tổ", "RTL", "#34d399", 1, 2),
        ]
        self._blk_btns = {}
        for tr_k, b_lbl, b_code, b_col, r, c in blk_specs:
            bb_btn = QPushButton(b_lbl)
            bb_btn.setObjectName("UtilBtn")
            bb_btn.setStyleSheet(
                f"QPushButton{{background:{THEME['bg_elevated']};border:1px solid {THEME['border_subtle']};"
                f"border-left:3px solid {b_col};border-radius:7px;padding:4px 4px;min-width:0px;"
                f"font-size:11px;font-weight:600;color:{THEME['text_primary']};}}"
                f"QPushButton:hover{{border-color:{b_col};background:#32375a;}}"
            )
            bb_btn.clicked.connect(lambda _=False, c=b_code: self._add_flight_block(c))
            self._no_focus(bb_btn)
            blk_palette.addWidget(bb_btn, r, c)
            self._blk_btns[tr_k] = bb_btn
        cv_s.addLayout(blk_palette)

        self.lbl_block_chain = QLabel()
        self.lbl_block_chain.setWordWrap(True)
        self.lbl_block_chain.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self.lbl_block_chain.setStyleSheet(
            f"color:{THEME['cyan']};font-size:11px;font-weight:600;background:{THEME['bg_well']};"
            f"border:1px solid {THEME['border_subtle']};padding:6px 7px;border-radius:8px;"
        )
        cv_s.addWidget(self.lbl_block_chain)

        blk_ctrl = QHBoxLayout()
        blk_ctrl.setSpacing(5)
        btn_run_blk = QPushButton("▶ Chạy Khối")
        btn_run_blk.setObjectName("CmdBtn")
        btn_run_blk.setIcon(make_icon("play", THEME["cyan"], 12))
        btn_run_blk.clicked.connect(self._run_flight_blocks)
        self.btn_run_blk = btn_run_blk
        btn_undo_blk = QPushButton("↩ Lùi")
        btn_undo_blk.setObjectName("UtilBtn")
        btn_undo_blk.clicked.connect(self._pop_flight_block)
        self.btn_undo_blk = btn_undo_blk
        btn_clr_blk = QPushButton("Xóa")
        btn_clr_blk.setObjectName("UtilBtn")
        btn_clr_blk.clicked.connect(self._clear_flight_blocks)
        self.btn_clr_blk = btn_clr_blk
        self._no_focus(btn_run_blk, btn_undo_blk, btn_clr_blk)
        blk_ctrl.addWidget(btn_run_blk, 2)
        blk_ctrl.addWidget(btn_undo_blk, 1)
        blk_ctrl.addWidget(btn_clr_blk, 1)
        cv_s.addLayout(blk_ctrl)
        lab_row = QHBoxLayout()
        lab_row.setSpacing(5)
        lab = QPushButton("Python / PID [F7]")
        lab.clicked.connect(lambda: self.open_lab(0))
        self.btn_lab = lab
        btn_map2d = QPushButton("Bản đồ 2D")
        btn_map2d.setObjectName("CmdBtn")
        btn_map2d.clicked.connect(self._open_map_planner)
        self.btn_map2d = btn_map2d
        self._no_focus(lab, btn_map2d)
        lab_row.addWidget(lab, 1)
        lab_row.addWidget(btn_map2d, 1)
        cv_s.addLayout(lab_row)

        self.lbl_keys_help = QLabel(
            "<b>Phím tắt:</b> WASD/↑↓←→ (Ngang) • Space/Shift (Cao) • Q/E (Xoay) • <b>N</b> (Trời) • F (Tải) • 1-5 (Cam) • <b>Tab</b> (Ẩn bảng) • F7 Python/PID • F8 Tự động • F9 Cửa sổ nhẹ"
        )
        self.lbl_keys_help.setWordWrap(True)
        self.lbl_keys_help.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self.lbl_keys_help.setStyleSheet(
            f"color:{THEME['text_secondary']};font-size:11px;background:{THEME['bg_well']};"
            f"border:1px solid {THEME['border_subtle']};padding:7px;border-radius:8px;"
        )
        cv_s.addWidget(self.lbl_keys_help)
        cv_s.addStretch(1)

        self.side_stack.addWidget(pg_obj)
        self.side_stack.addWidget(pg_cmd)
        sv.addWidget(self.side_stack, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(314)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(side)
        self.flight_side_scroll = scroll
        hl.addWidget(scroll)
        return page

    # ---------------- TAB 3 (Index 2): BLACKBOX PHỦ MỜ TRÊN CẢNH 3D ----------------
    def _create_blackbox_page(self):
        page = _BlurredBackdropPage()
        self.bb_page = page
        vl = QVBoxLayout(page)
        vl.setContentsMargins(14, 12, 14, 12)
        vl.setSpacing(10)

        # Thanh tiêu đề kính mờ + Verdict badge + ngữ cảnh Phi công / Nhiệm vụ / Bầu trời / Thời tiết
        top = QFrame()
        top.setStyleSheet(
            "QFrame{background:rgba(20, 24, 42, 206);border:1px solid rgba(123, 241, 225, 110);border-radius:12px;}"
            "QLabel{background:transparent;border:none;}"
        )
        tl = QHBoxLayout(top)
        tl.setContentsMargins(14, 9, 14, 9)
        tl.setSpacing(8)

        bb_ic = QLabel()
        bb_ic.setPixmap(make_icon("blackbox", THEME["cyan"], 20).pixmap(20, 20))
        tl.addWidget(bb_ic)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        bb_title = QLabel("Hộp đen & Phân tích chuyến bay")
        bb_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bb_title.setStyleSheet(f"color:{THEME['text_primary']};font-size:15px;font-weight:700;")
        self.lbl_bb_title = bb_title
        self.lbl_bb_context = QLabel("Phi công • Nhiệm vụ • Hoàng hôn • Thời tiết đẹp")
        self.lbl_bb_context.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_bb_context.setStyleSheet(f"color:{THEME['cyan']};font-size:11px;font-weight:600;")
        title_col.addWidget(bb_title)
        title_col.addWidget(self.lbl_bb_context)
        tl.addLayout(title_col, 1)

        self.lbl_bb_verdict = QLabel("Sẵn sàng")
        self._set_verdict_badge("Sẵn sàng", THEME["text_secondary"], "#272b45", THEME["border_mid"])
        tl.addWidget(self.lbl_bb_verdict)

        btn_ref = QPushButton("Làm mới")
        btn_ref.setIcon(make_icon("refresh", THEME["cyan"], 13))
        btn_ref.clicked.connect(lambda _=False: self._refresh_blackbox(True))
        self.btn_bb_refresh = btn_ref
        btn_csv = QPushButton("Xuất CSV")
        btn_csv.setObjectName("PrimaryCTA")
        btn_csv.setIcon(make_icon("export", "#0f172a", 13))
        btn_csv.clicked.connect(self._export_blackbox)
        self.btn_bb_csv = btn_csv
        btn_set_bb = self._make_corner_settings_btn()
        tl.addWidget(btn_ref)
        tl.addWidget(btn_csv)
        pid_detail=QPushButton("PID từng đoạn")
        pid_detail.clicked.connect(self._show_segments)
        self.btn_bb_pid = pid_detail
        tl.addWidget(pid_detail)
        tl.addWidget(btn_set_bb)
        vl.addWidget(top)

        # 6 Thẻ KPI kính mờ
        kpi_wrap = QWidget()
        kpi_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        grid = QGridLayout(kpi_wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        self.bb_cards = {}
        self._bb_kpi_titles = {}
        card_specs = [
            ("duration", "kpi_duration", "Thời gian bay", THEME["cyan"], "clock"),
            ("distance", "kpi_distance", "Quãng đường", THEME["text_primary"], "auto"),
            ("wh_km", "kpi_wh_km", "Hiệu suất năng lượng", THEME["amber"], "bolt"),
            ("min_v", "kpi_min_v", "Áp thấp nhất", THEME["emerald"], "battery"),
            ("peak_i", "kpi_peak_i", "Dòng xả đỉnh", "#ea580c", "alert"),
            ("alt_err", "kpi_alt_err", "Sai lệch Z max", THEME["violet"], "altitude"),
        ]
        for idx, (key, tr_k, title, col, ic_name) in enumerate(card_specs):
            card, val_lbl, title_lbl = self._make_kpi_card(title, col, ic_name)
            grid.addWidget(card, idx // 3, idx % 3)
            self.bb_cards[key] = val_lbl
            self._bb_kpi_titles[tr_k] = title_lbl
        vl.addWidget(kpi_wrap)

        # Thanh khuyến nghị kỹ thuật
        self.lbl_bb_advice = QLabel("Khuyến nghị: Chưa có dữ liệu bay.")
        self.lbl_bb_advice.setWordWrap(True)
        self.lbl_bb_advice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self.lbl_bb_advice.setStyleSheet(
            "background:rgba(20, 24, 42, 206);border:1px solid rgba(123, 241, 225, 86);"
            f"border-left:3px solid {THEME['cyan']};border-radius:10px;padding:9px 14px;"
            f"color:{THEME['text_secondary']};font-size:12px;"
        )
        vl.addWidget(self.lbl_bb_advice)

        chart_bar = QHBoxLayout()
        chart_bar.setSpacing(6)
        self._bb_mode_btns = {}
        for cm_k, cm_lbl in (("alt_bat", "Độ cao && Pin"), ("attitude", "Tư thế && Vz"), ("motors", "Lực Motor")):
            cb = QPushButton(cm_lbl)
            cb.setCheckable(True)
            cb.setChecked(cm_k == "alt_bat")
            cb.setFixedHeight(28)
            cb.setStyleSheet(
                "QPushButton{background:#1b2038;border:1px solid rgba(123,241,225,70);border-radius:7px;"
                "color:#cbd5e1;font-size:11px;font-weight:700;padding:3px 10px;}"
                "QPushButton:checked{background:rgba(123,241,225,34);border:1px solid #7bf1e1;color:#7bf1e1;}"
                "QPushButton:focus{border:2px solid #fbbf24;}"
            )
            cb.clicked.connect(lambda _=False, mk=cm_k: self._set_bb_chart_mode(mk))
            chart_bar.addWidget(cb)
            self._bb_mode_btns[cm_k] = cb
        chart_bar.addStretch(1)
        self._bb_tool_btns = {}
        for tb_key, tb_lbl, tb_fn in (
            ("bb_replay", "Phát lại", self._open_replay),
            ("bb_compare", "So sánh", lambda: self._open_compare(1)),
            ("pdf", "PDF", self._export_pdf_report),
            ("md", "MD", self._export_md_report),
        ):
            tb = QPushButton(tb_lbl)
            tb.setFixedHeight(28)
            tb.setStyleSheet(
                "QPushButton{background:#1b2038;border:1px solid rgba(123,241,225,70);border-radius:7px;"
                "color:#e2e8f0;font-size:11px;font-weight:700;padding:2px 7px;}"
                "QPushButton:hover{border-color:#7bf1e1;color:#7bf1e1;}"
                "QPushButton:focus{border:2px solid #fbbf24;}"
            )
            tb.clicked.connect(tb_fn)
            chart_bar.addWidget(tb)
            self._bb_tool_btns[tb_key] = tb
        lbl_hist = QLabel("Log:")
        lbl_hist.setStyleSheet(f"color:{THEME['text_secondary']};font-size:11px;font-weight:700;")
        chart_bar.addWidget(lbl_hist)
        self.cmb_bb_history = QComboBox()
        self.cmb_bb_history.setMinimumWidth(110)
        self.cmb_bb_history.setMaximumWidth(210)
        self.cmb_bb_history.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.cmb_bb_history.currentIndexChanged.connect(self._on_bb_history_changed)
        chart_bar.addWidget(self.cmb_bb_history, 1)
        vl.addLayout(chart_bar)

        self.bb_chart = BlackboxChartWidget()
        vl.addWidget(self.bb_chart, 1)

        # 3 nút điều hướng rõ ràng cuối Hộp đen: Bay lại • Đổi cấu hình • Về trang chủ
        foot = QHBoxLayout()
        foot.setSpacing(10)
        btn_home = QPushButton("Về trang chủ")
        btn_home.setIcon(make_icon("back", THEME["text_secondary"], 13))
        btn_home.clicked.connect(self.open_title_screen)
        self.btn_bb_home = btn_home
        btn_cfg = QPushButton("Đổi cấu hình (Xưởng 3D)")
        btn_cfg.setIcon(make_icon("hangar", THEME["cyan"], 13))
        btn_cfg.clicked.connect(lambda: self.switch_tab(0, animated=True))
        self.btn_bb_cfg = btn_cfg
        btn_fly_again = QPushButton("Bay lại")
        btn_fly_again.setObjectName("PrimaryCTA")
        btn_fly_again.setMinimumWidth(160)
        btn_fly_again.setIcon(make_icon("takeoff", "#0f172a", 14))
        btn_fly_again.clicked.connect(self._deploy_to_flight)
        self.btn_bb_fly_again = btn_fly_again
        foot.addWidget(btn_home)
        foot.addStretch(1)
        foot.addWidget(btn_cfg)
        foot.addWidget(btn_fly_again)
        vl.addLayout(foot)
        return page

    # ---------------- BƯỚC 1 (Index 3): CHỌN NHIỆM VỤ (kính mờ đồng nhất Hộp đen) ----------------
    def _create_mission_page(self):
        page = _BlurredBackdropPage()
        self.mission_page = page
        vl = QVBoxLayout(page)
        vl.setContentsMargins(28, 22, 28, 20)
        vl.setSpacing(14)

        hdr = QHBoxLayout()
        hcol = QVBoxLayout()
        hcol.setSpacing(4)
        self.lbl_wiz_m_tag = QLabel("CHIẾN DỊCH  •  BƯỚC 1 / 6")
        self.lbl_wiz_m_tag.setStyleSheet(f"color:{THEME['amber']};font-size:11px;font-weight:700;letter-spacing:1.2px;")
        self.lbl_wiz_m_title = QLabel("Chọn nhiệm vụ bay")
        self.lbl_wiz_m_title.setWordWrap(True)
        self.lbl_wiz_m_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_wiz_m_title.setStyleSheet(f"color:{THEME['text_primary']};font-size:26px;font-weight:800;")
        self.lbl_wiz_m_sub = QLabel("Bắt đầu từ Đua Drone tốc độ hoặc chọn các nhiệm vụ kỹ thuật. Sau đó chọn Map, Thời tiết & Drone.")
        self.lbl_wiz_m_sub.setWordWrap(True)
        self.lbl_wiz_m_sub.setStyleSheet(f"color:{THEME['text_secondary']};font-size:13px;")
        hcol.addWidget(self.lbl_wiz_m_tag)
        hcol.addWidget(self.lbl_wiz_m_title)
        hcol.addWidget(self.lbl_wiz_m_sub)
        hdr.addLayout(hcol, 1)
        hdr.addWidget(self._make_corner_settings_btn(), 0, Qt.AlignmentFlag.AlignTop)
        vl.addLayout(hdr)
        vl.addWidget(self._make_step_bar(3))

        body_row = QHBoxLayout()
        body_row.setSpacing(14)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;} QScrollArea > QWidget > QWidget{background:transparent;}")
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 4, 0)
        grid.setSpacing(12)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        self._mission_cards = {}
        self._mission_sel_badges = {}
        self._mission_card_labels = {}
        icon_map = {"sar": "sar", "medical": "medical", "fire": "fire", "race": "gate", "vtol_patrol": "wing"}
        for idx, (mname, mdata) in enumerate(sorted(MISSIONS.items())):
            card = _SelectableCard(lambda n=mname: self._select_mission_card(n))
            card.setMaximumHeight(440)
            card.setMinimumHeight(158)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(13, 12, 13, 12)
            cl.setSpacing(6)

            top_r = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(make_icon(icon_map.get(mdata["id"], "sar"), THEME["cyan"], 22).pixmap(22, 22))
            ic.setFixedWidth(26)
            top_r.addWidget(ic)
            lbl_n = QLabel(mname)
            lbl_n.setWordWrap(True)
            lbl_n.setStyleSheet(f"color:{THEME['text_primary']};font-size:14px;font-weight:700;")
            top_r.addWidget(lbl_n, 1)
            sel_b = QLabel("Đã chọn")
            sel_b.setStyleSheet(
                f"color:#0f172a;background:{THEME['cyan']};border-radius:6px;"
                "padding:2px 8px;font-size:10px;font-weight:700;"
            )
            sel_b.setVisible(mname == self.mission_name)
            top_r.addWidget(sel_b, 0, Qt.AlignmentFlag.AlignTop)
            cl.addLayout(top_r)
            prev_dir = os.path.join(os.path.dirname(__file__), "previews")
            photo = QPixmap(os.path.join(prev_dir, mdata["id"] + ".jpg"))
            if photo.isNull():
                photo = QPixmap(os.path.join(prev_dir, mdata.get("default_map", "urban_grid") + ".jpg"))
            cl.addWidget(_ScenePreview(photo, .61), 1)

            meta = (
                f"Tải: {payload_type_display('vi', mdata['required_payload'])}"
                f"  •  {len(mdata['targets'])} mục tiêu  •  {int(mdata['time_limit_s'])}s"
                f"  •  Gió {math.hypot(*mdata['default_wind']):.1f} m/s"
            )
            lbl_meta = QLabel(meta)
            lbl_meta.setWordWrap(True)
            lbl_meta.setStyleSheet(f"color:{THEME['amber']};font-size:12px;font-weight:600;")
            cl.addWidget(lbl_meta)

            lbl_brief = QLabel(mdata["brief"])
            lbl_brief.setWordWrap(True)
            lbl_brief.setStyleSheet(f"color:{THEME['text_secondary']};font-size:12px;")
            cl.addWidget(lbl_brief)

            grid.addWidget(card, idx // 3, idx % 3)
            self._mission_cards[mname] = card
            self._mission_sel_badges[mname] = sel_b
            self._mission_card_labels[mname] = (lbl_n, lbl_meta, lbl_brief)

        scroll.setWidget(grid_host)
        body_row.addWidget(scroll, 1)

        # Panel riêng bên phải: Sơ đồ Thứ tự mục tiêu (không bao giờ đè lên thẻ nhiệm vụ tùy chỉnh)
        tip_card = QFrame()
        tip_card.setMinimumWidth(260)
        tip_card.setMaximumWidth(320)
        tip_card.setStyleSheet(
            f"QFrame{{background:rgba(20, 24, 42, 165);border:1px dashed {THEME['border_mid']};border-radius:12px;}}"
            "QLabel{background:transparent;border:none;}"
        )
        tl_c = QVBoxLayout(tip_card)
        tl_c.setContentsMargins(13, 12, 13, 12)
        tl_c.setSpacing(8)
        th = QHBoxLayout()
        tic = QLabel()
        tic.setPixmap(make_icon("info", THEME["cyan"], 18).pixmap(18, 18))
        tic.setFixedWidth(22)
        th.addWidget(tic)
        tt = QLabel("Thứ tự mục tiêu")
        tt.setStyleSheet(f"color:{THEME['cyan']};font-size:14px;font-weight:700;")
        self.lbl_wiz_m_route_title = tt
        th.addWidget(tt, 1)
        tl_c.addLayout(th)
        self.route_diagram = _MissionDiagram()
        self.route_diagram.mission = MISSIONS[self.mission_name]
        tl_c.addWidget(self.route_diagram, 1)
        td = QLabel("H là điểm xuất phát. Các số cho biết thứ tự mục tiêu, đường nối chỉ mang tính minh họa.")
        td.setWordWrap(True)
        td.setStyleSheet(f"color:{THEME['text_secondary']};font-size:12px;")
        self.lbl_wiz_m_route_desc = td
        tl_c.addWidget(td)
        body_row.addWidget(tip_card, 0)

        vl.addLayout(body_row, 1)

        foot = QHBoxLayout()
        btn_home = QPushButton("← Trang chủ")
        btn_home.clicked.connect(self.open_title_screen)
        self.btn_m_home = btn_home
        btn_builder = QPushButton("Tạo nhiệm vụ riêng")
        btn_builder.clicked.connect(self._open_mission_builder)
        self.btn_m_builder = btn_builder
        btn_next = QPushButton("Tiếp theo: Chọn Địa hình →")
        btn_next.setObjectName("PrimaryCTA")
        btn_next.setMinimumWidth(220)
        btn_next.clicked.connect(lambda: self.switch_tab(5, animated=True))
        self.btn_m_next = btn_next
        foot.addWidget(btn_home)
        foot.addWidget(btn_builder)
        foot.addStretch(1)
        foot.addWidget(btn_next)
        vl.addLayout(foot)
        return page

    # ---------------- BƯỚC 2 (Index 5): CHỌN ĐỊA HÌNH / MAP ----------------
    def _create_map_page(self):
        page = _BlurredBackdropPage()
        self.map_page = page
        vl = QVBoxLayout(page)
        vl.setContentsMargins(28, 22, 28, 20)
        vl.setSpacing(14)

        hdr = QHBoxLayout()
        hcol = QVBoxLayout()
        hcol.setSpacing(4)
        lbl_tag = QLabel("CHIẾN DỊCH  •  BƯỚC 2 / 6")
        lbl_tag.setStyleSheet(f"color:{THEME['amber']};font-size:11px;font-weight:700;letter-spacing:1.2px;")
        self.lbl_wiz_map_tag = lbl_tag
        lbl_t = QLabel("Chọn bản đồ & địa hình")
        lbl_t.setWordWrap(True)
        lbl_t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lbl_t.setStyleSheet(f"color:{THEME['text_primary']};font-size:26px;font-weight:800;")
        self.lbl_wiz_map_title = lbl_t
        lbl_s = QLabel("Mỗi bản đồ có địa hình, cây cối và công trình riêng; đường đua chỉ bật ở nhiệm vụ Đua Drone.")
        lbl_s.setWordWrap(True)
        lbl_s.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lbl_s.setStyleSheet(f"color:{THEME['text_secondary']};font-size:13px;")
        self.lbl_wiz_map_sub = lbl_s
        hcol.addWidget(lbl_tag)
        hcol.addWidget(lbl_t)
        hcol.addWidget(lbl_s)
        hdr.addLayout(hcol, 1)
        hdr.addWidget(self._make_corner_settings_btn(), 0, Qt.AlignmentFlag.AlignTop)
        vl.addLayout(hdr)
        vl.addWidget(self._make_step_bar(5))

        grid = QGridLayout()
        grid.setSpacing(12)
        self._map_cards = {}
        self._map_sel_badges = {}
        self._map_card_labels = {}
        for idx, (mid, mp) in enumerate(MAPS.items()):
            card = _SelectableCard(lambda k=mid: self._select_map_card(k))
            card.setMaximumHeight(440)
            card.setMinimumHeight(175)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 12)
            cl.setSpacing(5)

            photo = QPixmap(os.path.join(os.path.dirname(__file__),"previews",mid+".jpg"))
            if photo.isNull():
                photo = make_map_thumbnail(mid,420,98)
            cl.addWidget(_ScenePreview(photo,.52),1)

            top_r = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(make_icon(mp["icon"], mp["accent"], 20).pixmap(20, 20))
            ic.setFixedWidth(24)
            top_r.addWidget(ic)
            lbl_n = QLabel(mp["label"])
            lbl_n.setWordWrap(True)
            lbl_n.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lbl_n.setStyleSheet(f"color:{THEME['text_primary']};font-size:15px;font-weight:700;")
            top_r.addWidget(lbl_n, 1)
            cl.addLayout(top_r)

            pill_r = QHBoxLayout()
            pill_r.setSpacing(6)
            badge = QLabel(mp["badge"])
            badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            badge.setStyleSheet(
                f"color:{mp['accent']};background:rgba(20,24,42,200);border:1px solid {mp['accent']};"
                "border-radius:6px;padding:1px 7px;font-size:10px;font-weight:700;"
            )
            pill_r.addWidget(badge)
            sel_b = QLabel("Đã chọn")
            sel_b.setStyleSheet(
                f"color:#0f172a;background:{mp['accent']};border-radius:6px;"
                "padding:1px 6px;font-size:10px;font-weight:800;"
            )
            sel_b.setVisible(mid == self.map_id)
            pill_r.addWidget(sel_b)
            pill_r.addStretch(1)
            cl.addLayout(pill_r)

            feat_parts = [f"Cây: {'Dày' if mp['tree_density'] >= 0.5 else 'Thưa'}", f"Đá tảng: {mp['boulder_count']}"]
            if mp.get("river"):
                feat_parts.append("Suối xanh")
            if mp.get("lava"):
                feat_parts.append("Khe dung nham")
            if mp.get("turbine_count", 0) > 0:
                feat_parts.append(f"Tuabin: {mp['turbine_count']}")
            if mp.get("lighthouse"):
                feat_parts.append("Hải đăng")
            meta = "  •  ".join(feat_parts)
            lbl_st = QLabel(meta)
            lbl_st.setWordWrap(True)
            lbl_st.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lbl_st.setStyleSheet(f"color:{mp['accent']};font-family:Consolas;font-size:11px;font-weight:700;")
            cl.addWidget(lbl_st)

            lbl_d = QLabel(mp["desc"])
            lbl_d.setWordWrap(True)
            lbl_d.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lbl_d.setStyleSheet(f"color:{THEME['text_secondary']};font-size:12px;")
            cl.addWidget(lbl_d)

            grid.addWidget(card, idx // 3, idx % 3)
            self._map_cards[mid] = card
            self._map_sel_badges[mid] = sel_b
            self._map_card_labels[mid] = (lbl_n, badge, lbl_d)
        vl.addLayout(grid, 1)

        foot = QHBoxLayout()
        btn_prev = QPushButton("← Nhiệm vụ")
        btn_prev.clicked.connect(lambda: self.switch_tab(3, animated=True))
        self.btn_map_back = btn_prev
        btn_next = QPushButton("Tiếp theo: Thời tiết →")
        btn_next.setObjectName("PrimaryCTA")
        btn_next.setMinimumWidth(210)
        btn_next.clicked.connect(lambda: self.switch_tab(4, animated=True))
        self.btn_map_next = btn_next
        foot.addWidget(btn_prev)
        foot.addStretch(1)
        foot.addWidget(btn_next)
        vl.addLayout(foot)
        return page

    # ---------------- BƯỚC 3 (Index 4): CHỌN THỜI TIẾT ----------------
    def _create_weather_page(self):
        page = _BlurredBackdropPage()
        self.weather_page = page
        vl = QVBoxLayout(page)
        vl.setContentsMargins(28, 22, 28, 20)
        vl.setSpacing(14)

        hdr = QHBoxLayout()
        hcol = QVBoxLayout()
        hcol.setSpacing(4)
        lbl_tag = QLabel("CHIẾN DỊCH  •  BƯỚC 3 / 6")
        lbl_tag.setStyleSheet(f"color:{THEME['amber']};font-size:11px;font-weight:700;letter-spacing:1.2px;")
        self.lbl_wiz_w_tag = lbl_tag
        lbl_t = QLabel("Chọn thời tiết & thử thách vật lý")
        lbl_t.setWordWrap(True)
        lbl_t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lbl_t.setStyleSheet(f"color:{THEME['text_primary']};font-size:26px;font-weight:800;")
        self.lbl_wiz_w_title = lbl_t
        self.lbl_sky_note = QLabel()
        self.lbl_sky_note.setWordWrap(True)
        self.lbl_sky_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_sky_note.setStyleSheet(f"color:{THEME['text_secondary']};font-size:12px;")
        hcol.addWidget(lbl_tag)
        hcol.addWidget(lbl_t)
        hcol.addWidget(self.lbl_sky_note)
        hdr.addLayout(hcol, 1)

        btn_sky_cfg = self._make_corner_settings_btn()
        hdr.addWidget(btn_sky_cfg, 0, Qt.AlignmentFlag.AlignTop)
        vl.addLayout(hdr)
        vl.addWidget(self._make_step_bar(4))

        grid = QGridLayout()
        grid.setSpacing(16)
        self._weather_cards = {}
        self._weather_card_labels = {}
        for idx, (wid, wp) in enumerate(WEATHER_PRESETS.items()):
            card = _SelectableCard(lambda k=wid: self._select_weather_card(k))
            card.setMaximumHeight(440)
            card.setMinimumHeight(190)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 14)
            cl.setSpacing(8)

            photo = QPixmap(os.path.join(os.path.dirname(__file__),"previews","weather_"+wid+".jpg"))
            if photo.isNull():
                photo = make_weather_thumbnail(wid,420,78)
            cl.addWidget(_ScenePreview(photo,.51),1)

            top_r = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(make_icon(wp["icon"], wp["accent"], 24).pixmap(24, 24))
            ic.setFixedWidth(28)
            top_r.addWidget(ic)
            lbl_n = QLabel(wp["label"])
            lbl_n.setStyleSheet(f"color:{THEME['text_primary']};font-size:16px;font-weight:700;")
            top_r.addWidget(lbl_n, 1)
            badge = QLabel(wp["badge"])
            badge.setStyleSheet(
                f"color:{wp['accent']};background:rgba(20,24,42,200);border:1px solid {wp['accent']};"
                "border-radius:6px;padding:3px 9px;font-size:11px;font-weight:700;"
            )
            top_r.addWidget(badge)
            cl.addLayout(top_r)

            stats_txt = (
                f"Gió ×{wp['wind_mult']:.1f}  •  Giật {wp['gust_mps']:.1f} m/s  •  "
                f"Ép xuống {wp['downdraft_mps']:.2f} m/s  •  Pin ×{wp['power_mult']:.2f}  •  "
                f"TWR nên ≥ {wp['min_twr_rec']:.1f}x"
            )
            lbl_st = QLabel(stats_txt)
            lbl_st.setWordWrap(True)
            lbl_st.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lbl_st.setStyleSheet(f"color:{wp['accent']};font-family:Consolas;font-size:11px;font-weight:700;")
            cl.addWidget(lbl_st)

            lbl_d = QLabel(wp["desc"])
            lbl_d.setWordWrap(True)
            lbl_d.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lbl_d.setStyleSheet(f"color:{THEME['text_secondary']};font-size:12px;")
            cl.addWidget(lbl_d)

            grid.addWidget(card, idx // 2, idx % 2)
            self._weather_cards[wid] = card
            self._weather_card_labels[wid] = (lbl_n, badge, lbl_d)
        vl.addLayout(grid,1)

        foot = QHBoxLayout()
        btn_prev = QPushButton("← Địa hình / Map")
        btn_prev.clicked.connect(lambda: self.switch_tab(5, animated=True))
        self.btn_weather_back = btn_prev
        btn_next = QPushButton("Tiếp theo: Xưởng 3D →")
        btn_next.setObjectName("PrimaryCTA")
        btn_next.setMinimumWidth(220)
        btn_next.clicked.connect(lambda: self.switch_tab(0, animated=True))
        self.btn_weather_next = btn_next
        foot.addWidget(btn_prev)
        foot.addStretch(1)
        foot.addWidget(btn_next)
        vl.addLayout(foot)
        return page

    # ---------------- LOGIC ĐIỀU PHỐI, CHUYỂN CẢNH & CÀI ĐẶT ----------------
    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if hasattr(self, "_veil") and self.centralWidget() is not None:
            self._veil.setGeometry(self.centralWidget().rect())

    def _fade_to(self, fn):
        if hasattr(self, "_veil") and self.timer.isActive() and self.isVisible():
            self._veil.transition(fn, fade_in_ms=200, fade_out_ms=260)
        else:
            fn()

    def _resolve_sky_from_mode(self, mode: str, reroll: bool = False) -> int:
        if mode == "auto":
            return resolve_auto_sky_idx()
        if mode == "random":
            return random.choice((0, 1, 2)) if reroll else self.flight_gl.env_idx
        return {"sunset": 0, "day": 1, "night": 2}.get(mode, 0)

    def _apply_settings(self, new_settings: dict, initial: bool = False):
        prev_sky_mode = getattr(self, "_last_sky_mode", "auto")
        self.settings = dict(DEFAULT_SETTINGS)
        self.settings.update(new_settings or {})
        sky_mode = self.settings["sky_mode"]
        reroll = initial or (sky_mode == "random" and prev_sky_mode != "random")
        sky_idx = self._resolve_sky_from_mode(sky_mode, reroll=reroll)
        self._last_sky_mode = sky_mode

        self.flight_gl.cycle_env(sky_idx)
        self.hangar_gl.set_env(sky_idx)

        bright = int(self.settings["brightness_pct"])
        self.flight_gl.set_brightness(bright)
        self.hangar_gl.set_brightness(bright)
        for pg in ("bb_page", "mission_page", "map_page", "weather_page", "hangar_page"):
            if hasattr(self, pg):
                getattr(self, pg).set_brightness(bright)

        lang = self.settings["language"]
        self.flight_gl.set_language(lang)
        self.hangar_gl.set_language(lang)
        self._apply_topbar_lang(lang)

        self.sfx.enabled = bool(self.settings["sound_enabled"])
        self.sfx.set_volume(int(self.settings["volume_pct"]))
        if hasattr(self, "rotor_sfx"):
            self.rotor_sfx.enabled = self.sfx.enabled and bool(self.settings.get("rotor_audio_enabled", True))
            self.rotor_sfx.set_volume(int(self.settings["volume_pct"]))
        if hasattr(self.sim, "sensors"):
            self.sim.sensors.noise_enabled = bool(self.settings.get("sensor_noise_enabled", True))
        self.sim.closed_loop_sensors = bool(self.settings.get("closed_loop_sensors", False))
        if hasattr(self, "sitl"):
            if bool(self.settings.get("sitl_enabled", False)):
                self.sitl.start()
            else:
                self.sitl.stop()
        self.flight_gl.sound_enabled = self.sfx.enabled
        self.btn_sfx.setText(tr(lang, "btn_sfx_on" if self.sfx.enabled else "btn_sfx_off"))
        self.btn_sfx.setIcon(make_icon("sound_on" if self.sfx.enabled else "sound_off",
                                       THEME["emerald_hi"] if self.sfx.enabled else THEME["text_muted"], 12))

        self._refresh_sky_note()
        self._refresh_bb_context()

    def _switch_side_tab(self, idx_t: int):
        if hasattr(self, "side_stack"):
            self.side_stack.setCurrentIndex(int(idx_t))
            self.btn_side_tab_obj.setChecked(idx_t == 0)
            self.btn_side_tab_cmd.setChecked(idx_t == 1)

    def _apply_topbar_lang(self, lang: str):
        labels = tr(lang, "step_nav", {})
        for idx_p, btn in self._step_nav_btns.items():
            if idx_p in labels:
                btn.setText(labels[idx_p])
        for pid, btn in getattr(self, "_step_bar_btns", []):
            if pid in labels:
                btn.setText(labels[pid])
        set_txt = tr(lang, "btn_settings", "Cài đặt")
        self.btn_settings.setText(set_txt)
        for cb in getattr(self, "_corner_settings_btns", []):
            cb.setText(set_txt)
        self.btn_pause.setText(tr(lang, "btn_pause", "Dừng"))
        self.btn_reset_top.setText(tr(lang, "btn_reset", "Lại"))
        # Apply full VI/EN strings across Wizard Steps 1-3, Hangar, Flight panel, and Blackbox
        for attr, key in (
            ("lbl_wiz_m_tag", "wiz_m_tag"), ("lbl_wiz_m_title", "wiz_m_title"), ("lbl_wiz_m_sub", "wiz_m_sub"),
            ("lbl_wiz_m_route_title", "wiz_m_route_title"), ("lbl_wiz_m_route_desc", "wiz_m_route_desc"),
            ("btn_m_home", "wiz_m_back"), ("btn_m_builder", "wiz_builder"), ("btn_m_next", "wiz_m_next"),
            ("lbl_wiz_map_tag", "wiz_map_tag"), ("lbl_wiz_map_title", "wiz_map_title"), ("lbl_wiz_map_sub", "wiz_map_sub"),
            ("btn_map_back", "wiz_map_back"), ("btn_map_next", "wiz_map_next"),
            ("lbl_wiz_w_tag", "wiz_w_tag"), ("lbl_wiz_w_title", "wiz_w_title"),
            ("btn_weather_back", "wiz_w_back"), ("btn_weather_next", "wiz_w_next"),
            ("lbl_hangar_step", "hangar_step"), ("btn_hangar_back", "hangar_back"),
            ("lbl_hangar_drones", "hangar_drones_lbl"), ("lbl_parts_hdr", "lbl_parts_hdr"),
            ("chk_spin", "chk_spin"), ("lbl_check_hdr", "lbl_check_hdr"),
            ("btn_exploded", "btn_exploded"), ("chk_vectors", "btn_vectors"),
            ("btn_anatomy", "btn_anatomy"), ("btn_compare_uav", "hangar_compare"),
            ("btn_test_range", "btn_test_range"),
            ("lbl_flight_obj", "flight_obj_title"), ("btn_side_tab_obj", "flight_tab_obj"),
            ("btn_side_tab_cmd", "flight_tab_cmd"), ("lbl_flight_cmds", "flight_cmds_lbl"),
            ("lbl_flight_blocks", "flight_blocks_lbl"), ("lbl_flight_log", "flight_log_lbl"),
            ("technical", "chk_technical"), ("btn_live_monitor", "btn_live_monitor"),
            ("btn_run_blk", "btn_run_blk"), ("btn_undo_blk", "btn_undo_blk"), ("btn_clr_blk", "btn_clr_blk"),
            ("btn_lab", "btn_lab"), ("btn_map2d", "btn_map2d"), ("lbl_keys_help", "keys_help"),
            ("lbl_bb_title", "bb_header_title"), ("btn_bb_refresh", "btn_refresh"),
            ("btn_bb_csv", "bb_export"), ("btn_bb_pid", "btn_pid_steps"),
            ("btn_bb_home", "bb_btn_home"), ("btn_bb_cfg", "bb_btn_cfg"), ("btn_bb_fly_again", "bb_btn_fly_again"),
        ):
            if hasattr(self, attr):
                getattr(self, attr).setText(tr(lang, key))
        for k, lbl_w in getattr(self, "_part_labels", {}).items():
            lbl_w.setText(tr(lang, f"part_{k}", lbl_w.text()))
        for k, btn in getattr(self, "_cmd_btns", {}).items():
            btn.setText(tr(lang, k, btn.text()))
        for k, btn in getattr(self, "_blk_btns", {}).items():
            btn.setText(tr(lang, k, btn.text()))
        for k, lbl_w in getattr(self, "_bb_kpi_titles", {}).items():
            lbl_w.setText(tr(lang, k, lbl_w.text()))
        for mk, tr_k in (("alt_bat", "bb_tab_alt"), ("attitude", "bb_tab_att"), ("motors", "bb_tab_mot")):
            if mk in getattr(self, "_bb_mode_btns", {}):
                self._bb_mode_btns[mk].setText(tr(lang, tr_k))
        for tk in ("bb_replay", "bb_compare"):
            if tk in getattr(self, "_bb_tool_btns", {}):
                self._bb_tool_btns[tk].setText(tr(lang, tk))
        for w_name in ("livery_picker", "face_picker", "bat_curve", "bb_chart", "target_progress", "live_monitor"):
            if hasattr(self, w_name):
                getattr(self, w_name).set_language(lang)
        for cb in getattr(self, "combos", {}).values():
            cb.blockSignals(True)
            for idx_i in range(cb.count()):
                raw_k = cb.itemData(idx_i)
                if raw_k is not None:
                    cb.setItemText(idx_i, part_display(lang, raw_k))
            cb.blockSignals(False)
        for mname, (ln, lm, lb) in getattr(self, "_mission_card_labels", {}).items():
            mdata = MISSIONS.get(mname)
            if not mdata:
                continue
            disp_title, disp_brief = mission_display(lang, mname, mdata["brief"])
            ln.setText(disp_title)
            lb.setText(disp_brief)
            if lang == "en":
                lm.setText(
                    f"Payload: {payload_type_display(lang, mdata['required_payload'])}"
                    f"  •  {len(mdata['targets'])} targets  •  {int(mdata['time_limit_s'])}s"
                    f"  •  Wind {math.hypot(*mdata['default_wind']):.1f} m/s"
                )
            else:
                lm.setText(
                    f"Tải: {payload_type_display(lang, mdata['required_payload'])}"
                    f"  •  {len(mdata['targets'])} mục tiêu  •  {int(mdata['time_limit_s'])}s"
                    f"  •  Gió {math.hypot(*mdata['default_wind']):.1f} m/s"
                )
        if hasattr(self, "btn_toggle_custom"):
            self.btn_toggle_custom.setText(tr(lang, "hangar_custom_open" if self._custom_build_open else "hangar_custom_closed"))
        if hasattr(self, "btn_deploy"):
            self.btn_deploy.setText(tr(lang, "hangar_deploy" if self.btn_deploy.isEnabled() else "hangar_deploy_fail"))
        if hasattr(self, "btn_side_collapse"):
            self.btn_side_collapse.setText(f"{tr(lang, 'btn_panel_hide')} ▸")
        for sb in getattr(self, "_mission_sel_badges", {}).values():
            sb.setText(tr(lang, "selected"))
        for mid, (ln, lb, ld) in getattr(self, "_map_card_labels", {}).items():
            mp = MAPS[mid]
            nm, bd, ds = map_text(lang, mid, (mp["label"], mp["badge"], mp["desc"]))
            ln.setText(nm); lb.setText(bd); ld.setText(ds)
        for mid, sb in getattr(self, "_map_sel_badges", {}).items():
            sb.setText(tr(lang, "selected"))
        for wid, (ln, lb, ld) in getattr(self, "_weather_card_labels", {}).items():
            wp = WEATHER_PRESETS[wid]
            nm, bd, ds = weather_text(lang, wid, (wp["label"], wp["badge"], wp["desc"]))
            ln.setText(nm); lb.setText(bd); ld.setText(ds)
        if hasattr(self, "btn_toggle_side"):
            vis = self.flight_side_scroll.isVisible()
            en = (lang == "en")
            self.btn_toggle_side.setText(("Panel" if vis else "Show") if en else ("Bảng" if vis else "Hiện bảng"))
        if hasattr(self, "lbl_mission_brief"):
            self._refresh_mission_ui()
        if hasattr(self, "lbl_block_chain"):
            self._refresh_block_chain()
        if hasattr(self, "component_list"):
            self._sync_hangar()
        if hasattr(self, "lbl_bb_advice"):
            self._refresh_blackbox(refresh_list=False)

    @staticmethod
    def _set_combo_by_data(cb, key):
        idx = cb.findData(key)
        if idx >= 0:
            cb.setCurrentIndex(idx)
        else:
            cb.setCurrentText(str(key))

    def _open_settings(self, flight_pause_mode: bool = False):
        was_playing = False
        summary = ""
        if flight_pause_mode and self.stack.currentIndex() == 1 and not self.flight_gl.show_title_screen:
            if self.sim.mission_state == "PLAYING":
                self.sim.toggle_pause()
                was_playing = True
            self._release_controls()
            lang_s = self.settings.get("language", "vi")
            mp_s = MAPS.get(self.map_id, MAPS["pine_valley"])
            m_lbl = map_text(lang_s, self.map_id, (mp_s["label"], mp_s["badge"], mp_s["desc"]))[0]
            wp_s = WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])
            w_lbl = wp_s.get("label_en", wp_s["label"]) if lang_s == "en" else wp_s["label"]
            mn_disp = mission_display(lang_s, self.mission_name)[0]
            if lang_s == "en":
                summary = (
                    f"Mission: {mn_disp}\n"
                    f"Map: {m_lbl}  •  Weather: {w_lbl}  •  "
                    f"Hull: {getattr(self.sim, 'hull_hp', 100.0):.0f}%  •  Battery: {self.sim.soc_pct:.0f}%"
                )
            else:
                summary = (
                    f"Nhiệm vụ: {mn_disp}\n"
                    f"Địa hình: {m_lbl}  •  Thời tiết: {w_lbl}  •  "
                    f"Vỏ UAV: {getattr(self.sim, 'hull_hp', 100.0):.0f}%  •  Pin: {self.sim.soc_pct:.0f}%"
                )
        dlg = SettingsDialog(
            self.settings, parent=self,
            flight_pause_mode=flight_pause_mode,
            flight_summary=summary,
        )
        dlg.settingsChanged.connect(self._apply_settings)
        dlg.fullscreenRequested.connect(self._toggle_fullscreen)
        dlg.testSoundRequested.connect(lambda: self.sfx.play("BLOOM"))
        dlg.clearDataRequested.connect(self._clear_local_data)
        action_taken = {"stop": False, "restart": False, "home": False}
        if flight_pause_mode:
            dlg.resumeRequested.connect(lambda: None)
            dlg.stopToBlackboxRequested.connect(lambda: action_taken.__setitem__("stop", True))
            dlg.restartRequested.connect(lambda: action_taken.__setitem__("restart", True))
            dlg.homeRequested.connect(lambda: action_taken.__setitem__("home", True))
        dlg.exec()
        if action_taken["stop"]:
            self.switch_tab(2, animated=True)
        elif action_taken["restart"]:
            self._reset_flight()
        elif action_taken["home"]:
            self.open_title_screen()
        elif was_playing and self.sim.mission_state == "PAUSED":
            self.sim.toggle_pause()

    def _on_mouse_steer_yaw(self, delta_deg: float):
        if self.stack.currentIndex() == 1 and not self.flight_gl.show_title_screen:
            self.link.send_command("STEER_YAW", delta_deg=delta_deg)

    def _toggle_custom_build_panel(self, checked: bool):
        self._custom_build_open = bool(checked)
        self.custom_build_panel.setVisible(self._custom_build_open)
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        self.btn_toggle_custom.setText(
            tr(lang, "hangar_custom_open" if self._custom_build_open else "hangar_custom_closed")
        )

    def _select_map_card(self, map_id: str):
        if map_id not in MAPS:
            return
        self.map_id = map_id
        self.sim.set_map(map_id)
        self.hangar_gl.set_map(map_id)
        self._dirty_build = True
        self._refresh_map_cards()
        self._refresh_mission_ui()
        self._refresh_bb_context()
        self.sfx.play("CLICK")

    def _refresh_map_cards(self):
        if not hasattr(self, "_map_cards"):
            return
        for mid, card in self._map_cards.items():
            mp = MAPS[mid]
            act = (mid == self.map_id)
            bg = "rgba(38, 44, 72, 232)" if act else "rgba(25, 28, 48, 212)"
            bd = f"2px solid {mp['accent']}" if act else f"1px solid {THEME['border_subtle']}"
            card.setStyleSheet(
                f"QFrame{{background:{bg};border:{bd};border-radius:14px;}}"
                f"QFrame:hover{{border:1px solid {mp['accent']};}}"
                f"QFrame:focus{{border:2px solid #fbbf24;}}"
                "QLabel{background:transparent;border:none;}"
            )
            if mid in self._map_sel_badges:
                self._map_sel_badges[mid].setVisible(act)

    def _clear_local_data(self):
        out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blackbox_logs")
        if os.path.isdir(out_dir):
            for fn in os.listdir(out_dir):
                if fn.endswith((".csv", ".json", ".pdf", ".md")):
                    try:
                        os.remove(os.path.join(out_dir, fn))
                    except Exception:
                        pass
        self.bb.reset()
        self._refresh_blackbox()

    def _refresh_sky_note(self):
        if not hasattr(self, "lbl_sky_note"):
            return
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        env_item = ENV_PRESETS[self.flight_gl.env_idx % len(ENV_PRESETS)]
        env_lbl = {"sunset": "Sunset", "day": "Dawn", "night": "Firefly Night"}.get(env_item["id"], env_item["label"]) if lang == "en" else env_item["label"]
        sm = self.settings.get("sky_mode", "auto")
        m_key = "sky_auto" if sm == "auto" else ("sky_random" if sm == "random" else "sky_manual")
        self.lbl_sky_note.setText(tr(lang, "sky_note_fmt").format(env=env_lbl, mode=tr(lang, m_key)))

    def _refresh_bb_context(self):
        if not hasattr(self, "lbl_bb_context"):
            return
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        env_item = ENV_PRESETS[self.flight_gl.env_idx % len(ENV_PRESETS)]
        env_lbl = env_item.get("label_en", env_item["label"]) if lang == "en" else env_item["label"]
        wp = WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])
        w_lbl = wp.get("label_en", wp["label"]) if lang == "en" else wp["label"]
        mp = MAPS.get(self.map_id, MAPS["pine_valley"])
        m_lbl, _, _ = map_text(lang, self.map_id, (mp["label"], mp["badge"], mp["desc"]))
        pilot = self.settings.get("pilot_name", "CODE UAV TO PASS Pilot" if lang == "en" else "Phi công UAV")
        mn_disp = mission_display(lang, self.mission_name)[0]
        self.lbl_bb_context.setText(f"{pilot}  •  {mn_disp}  •  {m_lbl}  •  {env_lbl}  •  {w_lbl}")

    def _select_mission_card(self, m_name: str):
        if not self._archive():
            return
        self.mission_name = m_name
        self.map_id = MISSIONS[m_name].get("default_map", "pine_valley")
        self.hangar_gl.set_map(self.map_id)
        # Auto-sync build to the first matching mission drone when payload mismatches!
        req_p = MISSIONS[m_name].get("required_payload")
        cur_p_type = PAYLOADS.get(self.build_names.get("payload", ""), {}).get("type")
        if cur_p_type != req_p:
            choices = MISSION_DRONE_CHOICES.get(m_name, [])
            if choices:
                _, _, liv, bdict = choices[0]
                self.build_names = dict(bdict)
                self.build_names["livery"] = liv
                self.build_names.setdefault("face_style", FACE_STYLES[0])
                for k in ("frame", "motor", "prop", "battery", "payload"):
                    if k in self.combos:
                        self.combos[k].blockSignals(True)
                        self._set_combo_by_data(self.combos[k], self.build_names[k])
                        self.combos[k].blockSignals(False)
                self.livery_picker.set_livery(liv)
        self.cmb_mission.blockSignals(True)
        self.cmb_mission.setCurrentText(m_name)
        self.cmb_mission.blockSignals(False)
        self._dirty_build = True
        self._refresh_mission_cards()
        self._refresh_map_cards()
        self._sync_hangar()
        self._reset_flight()
        self.sfx.play("CLICK")

    def _refresh_mission_cards(self):
        if not hasattr(self, "_mission_cards"):
            return
        self.route_diagram.mission = MISSIONS[self.mission_name]
        self.route_diagram.update()
        for name, card in self._mission_cards.items():
            act = (name == self.mission_name)
            bg = "rgba(21, 61, 72, 232)" if act else "rgba(16, 30, 47, 238)"
            bd = f"2px solid {THEME['cyan']}" if act else f"1px solid {THEME['border_subtle']}"
            card.setStyleSheet(
                f"QFrame{{background:{bg};border:{bd};border-radius:12px;}}"
                f"QFrame:hover{{border:1px solid {THEME['cyan']};}}"
                f"QFrame:focus{{border:2px solid #fbbf24;}}"
                "QLabel{background:transparent;border:none;}"
            )
            if hasattr(self, "_mission_sel_badges") and name in self._mission_sel_badges:
                self._mission_sel_badges[name].setVisible(act)

    def _select_weather_card(self, wid: str):
        self.weather_id = wid if wid in WEATHER_PRESETS else "clear"
        self.sim.set_weather(self.weather_id)
        self.flight_gl.set_weather(self.weather_id)
        self.hangar_gl.set_weather(self.weather_id)
        self._dirty_build = True
        self._refresh_weather_cards()
        self._sync_hangar()
        self._refresh_bb_context()
        self.sfx.play("CLICK")

    def _refresh_weather_cards(self):
        if not hasattr(self, "_weather_cards"):
            return
        for wid, card in self._weather_cards.items():
            wp = WEATHER_PRESETS[wid]
            act = (wid == self.weather_id)
            bg = "rgba(38, 44, 72, 232)" if act else "rgba(25, 28, 48, 212)"
            bd = f"2px solid {wp['accent']}" if act else f"1px solid {THEME['border_subtle']}"
            card.setStyleSheet(
                f"QFrame{{background:{bg};border:{bd};border-radius:14px;}}"
                f"QFrame:hover{{border:1px solid {wp['accent']};}}"
                f"QFrame:focus{{border:2px solid #fbbf24;}}"
                "QLabel{background:transparent;border:none;}"
            )

    def _release_controls(self):
        self.pressed_keys.clear()
        self.flight_gl.release_sticks()
        self.link.send_command("SET_BOOST", active=False)

    def _cycle_env(self):
        env = self.flight_gl.cycle_env()
        self.hangar_gl.set_env(self.flight_gl.env_idx)
        self.settings["sky_mode"] = env["id"]
        self._last_sky_mode = env["id"]
        save_settings(self.settings)
        self._refresh_sky_note()
        self._refresh_bb_context()
        if self.stack.currentIndex() == 1:
            lang_e = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
            lbl_map = (
                {"sunset": "Sunset", "day": "Dawn", "night": "Firefly Night (Night Ops)"}
                if lang_e == "en" else
                {"sunset": "Hoàng hôn Đảo Mây", "day": "Bình minh Mộng Mơ", "night": "Đêm Đom Đóm (Night Ops)"}
            )
            self.flight_gl.show_toast(
                f"{'Sky' if lang_e == 'en' else 'Bầu trời'}: {lbl_map.get(env['id'], env.get('label_en', env['label']) if lang_e == 'en' else env['label'])}",
                1.8,
            )
            self.flight_gl.setFocus()

    def _prepare_flight_hud(self):
        from gl_renderer_3d import _hud_pool
        from hud_process import worker
        pending = getattr(self, "_hud_preparing", None)
        if worker.process is None and (pending is None or pending.done()):
            self._hud_preparing = _hud_pool.submit(worker.prepare)

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized()
        else:
            self._prepare_flight_hud()
            self.showFullScreen()

    def _toggle_side_panel(self):
        vis = self.flight_side_scroll.isHidden()
        self.flight_side_scroll.setVisible(vis)
        en = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
        self.btn_toggle_side.setText(("Panel" if vis else "Show") if en else ("Bảng" if vis else "Hiện bảng"))
        self.flight_gl.setFocus()

    def _warm_audio(self):
        if hasattr(self, "rotor_sfx") and self.timer.isActive() and self.isVisible():
            self.rotor_sfx.warm_up()

    def _capture_bb_backdrop(self):
        cur = self.stack.currentIndex()
        cached = getattr(self, "_cached_backdrop", None)
        if cur not in (0, 1) and cached is not None and not cached.isNull():
            return
        pm = QPixmap()
        if cur == 1:
            pm = self.flight_gl.grab_blurred_backdrop()
        elif cur == 0:
            pm = self.hangar_gl.grab_blurred_backdrop()
        if pm.isNull():
            pm = self.flight_gl.grab_blurred_backdrop()
        if pm.isNull():
            pm = self.hangar_gl.grab_blurred_backdrop()
        if not pm.isNull():
            self._cached_backdrop = pm
        for pg in ("bb_page", "mission_page", "map_page", "weather_page", "hangar_page"):
            if hasattr(self, pg):
                getattr(self, pg).set_backdrop(pm)

    def switch_tab(self, idx, animated: bool = False):
        if idx in (0, 2, 3, 4, 5):
            self._capture_bb_backdrop()

        def _do():
            if idx == 1 and self._dirty_build and self.btn_deploy.isEnabled():
                if self._reset_flight() is False:
                    return
                self._dirty_build = False
            elif idx == 1 or self.stack.currentIndex() == 1:
                self.sitl.flush(self.sim)
            if self.stack.currentIndex() == 1 and idx != 1:
                self._release_controls()
            # Ẩn TopBar 100% ở MỌI màn hình theo yêu cầu!
            self.topbar.setVisible(False)
            self.stack.setCurrentIndex(idx)
            self.btn_toggle_side.setVisible(False)
            for page_i, b in self._step_nav_btns.items():
                active = (page_i == idx)
                b.setProperty("active", active)
                b.setIcon(make_icon(self._step_nav_icons[page_i], THEME["cyan"] if active else THEME["text_secondary"], 12))
                b.style().unpolish(b)
                b.style().polish(b)
            if idx == 1:
                self.flight_gl.setFocus()
            elif idx == 2:
                self._refresh_blackbox()
            elif idx == 3:
                self._refresh_mission_cards()
            elif idx == 4:
                self._refresh_weather_cards()
                self._refresh_sky_note()
            elif idx == 5:
                self._refresh_map_cards()
            elif idx == 0:
                self._rebuild_mission_drone_buttons()

        if animated:
            self._fade_to(_do)
        else:
            _do()

    def _apply_preset(self, preset_name):
        b = PRESET_BUILDS[preset_name]
        for k, val in b.items():
            self.build_names[k] = val
            if k in self.combos:
                self.combos[k].blockSignals(True)
                self._set_combo_by_data(self.combos[k], val)
                self.combos[k].blockSignals(False)

        livery_map = {
            "Mẫu 1: Trinh sát SAR (Quad)": "Stealth Carbon",
            "Mẫu 2: Tiếp tế Y tế (Hexa Dự phòng)": "SAR Rescue",
            "Mẫu 3: Chữa cháy Đa điểm (Octo)": "Crimson Fire",
            "Mẫu 4: Drone Đua FPV 5\" (Tốc độ)": "FPV Neon Volt",
            "Mẫu 5: UAV Cánh bằng VTOL (Tuần tra xa)": "Arctic Ops",
        }
        chosen_liv = livery_map.get(preset_name, "Stealth Carbon")
        self.build_names["livery"] = chosen_liv
        self.livery_picker.set_livery(chosen_liv)

        mission_map = {
            "Mẫu 1: Trinh sát SAR (Quad)": "Nhiệm vụ 1: Trinh sát & Cứu nạn (SAR)",
            "Mẫu 2: Tiếp tế Y tế (Hexa Dự phòng)": "Nhiệm vụ 2: Tiếp tế Y tế vượt đồi & gió",
            "Mẫu 3: Chữa cháy Đa điểm (Octo)": "Nhiệm vụ 3: Chữa cháy Rừng Đa điểm",
            "Mẫu 4: Drone Đua FPV 5\" (Tốc độ)": "Nhiệm vụ 4: Đua Drone FPV — Vượt Cổng Tốc Độ",
            "Mẫu 5: UAV Cánh bằng VTOL (Tuần tra xa)": "Nhiệm vụ 5: Tuần tra VTOL & Quay Phim 4K",
        }
        target_m = mission_map.get(preset_name, list(MISSIONS.keys())[0])
        self.cmb_mission.blockSignals(True)
        self.cmb_mission.setCurrentText(target_m)
        self.cmb_mission.blockSignals(False)
        self.mission_name = target_m
        self.map_id = MISSIONS[target_m].get("default_map", "pine_valley")
        self.hangar_gl.set_map(self.map_id)
        self._dirty_build = True
        self._refresh_mission_cards()
        self._refresh_map_cards()
        self._sync_hangar()

    def _on_livery_changed(self, livery_name):
        self.build_names["livery"] = livery_name
        self._dirty_build = True
        self._sync_hangar()

    def _on_face_changed(self, face_name):
        self.build_names["face_style"] = face_name
        self.link.send_command("SET_FACE_STYLE", face_style=face_name)
        self._dirty_build = True
        self._sync_hangar()

    def _on_part_changed(self, key, val):
        if not val:
            return
        self.build_names[key] = val
        self._dirty_build = True
        self._sync_hangar()

    def _on_mission_changed(self, m_name):
        if not self._archive():
            blocked = self.cmb_mission.blockSignals(True)
            self.cmb_mission.setCurrentText(self.mission_name)
            self.cmb_mission.blockSignals(blocked)
            return
        self.mission_name = m_name
        self._dirty_build = True
        self._refresh_mission_cards()
        self._sync_hangar()
        self._reset_flight()

    def _sync_hangar(self):
        sz = validate_uav_build(
            self.build_names["frame"],
            self.build_names["motor"],
            self.build_names["prop"],
            self.build_names["battery"],
            self.build_names["payload"],
        )
        f_spec = FRAMES[self.build_names["frame"]]
        m_cfg = {
            "frame_id": f_spec["id"],
            "nickname": f_spec.get("nickname", ""),
            "category": f_spec.get("category", "UAV"),
            "frame_style": f_spec.get("style", "multirotor"),
            "max_speed_mps": f_spec.get("max_speed_mps", 16.0),
            "livery": self.build_names.get("livery", "Stealth Carbon"),
            "face_style": self.build_names.get("face_style", FACE_STYLES[0]),
            "num_motors": f_spec["num_motors"],
            "max_prop_in": f_spec["max_prop_in"],
            "motor_id": MOTORS[self.build_names["motor"]]["id"],
            "prop_diam_in": PROPS[self.build_names["prop"]]["diameter_in"],
            "battery_id": BATTERIES[self.build_names["battery"]]["id"],
            "battery_cells": BATTERIES[self.build_names["battery"]]["cells"],
            "payload_type": PAYLOADS[self.build_names["payload"]]["type"],
            "can_fly": sz["can_fly"],
            "twr": sz["twr"],
            "twr_degraded": sz["twr_degraded"],
            "hover_throttle_pct": sz.get("hover_throttle_pct", 44.0),
            "disk_loading_g_dm2": sz.get("disk_loading_g_dm2", 30.0),
            "total_mass_kg": sz["total_mass_kg"],
            "flight_time_min": sz["flight_time_min"],
            "mission_name": self.mission_name,
        }
        self.hangar_gl.set_model_config(m_cfg)

        req_p = MISSIONS[self.mission_name]["required_payload"]
        cur_p = m_cfg["payload_type"]
        payload_match = (req_p == cur_p)

        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        rows = "".join(
            f"<tr><td width='86' style='color:#8db5ca'>{tr(lang, f'part_{key}', label)}</td><td>{html.escape(part_display(lang, self.build_names[key]))}</td></tr>"
            for label, key in (("Khung", "frame"), ("Động cơ", "motor"), ("Cánh quạt", "prop"), ("Pin", "battery"), ("Tải", "payload")))
        self.component_list.setText(f"<b style='color:#7bf1e1'>{tr(lang, 'components_hdr', 'LINH KIỆN ĐANG LẮP')}</b><table cellspacing='5'>{rows}</table>")

        lines = []
        for title, st, desc in sz["checks"]:
            icon = "PASS" if st == "PASS" else ("WARN" if st == "WARN" else "FAIL")
            c_hex = "#34d399" if st == "PASS" else ("#fbbf24" if st == "WARN" else "#f97066")
            d_title, d_desc = check_display(lang, title, desc)
            lines.append(f"<span style='color:{c_hex};font-weight:700;'>[{icon}]</span> <b>{html.escape(d_title)}:</b> {html.escape(d_desc)}")
        if not payload_match:
            if lang == "en":
                lines.append(f"<span style='color:#fbbf24;font-weight:700;'>[Payload mismatch]</span> Mission requires '{html.escape(payload_type_display(lang, req_p))}'.")
            else:
                lines.append(f"<span style='color:#fbbf24;font-weight:700;'>[Lệch tải]</span> Nhiệm vụ yêu cầu tải loại '{html.escape(req_p)}'.")
        wp_cur = WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])
        if sz["twr"] < wp_cur["min_twr_rec"]:
            wp_lbl = wp_cur.get("label_en", wp_cur["label"]) if lang == "en" else wp_cur["label"]
            if lang == "en":
                lines.append(
                    f"<span style='color:{wp_cur['accent']};font-weight:700;'>[Weather: {html.escape(wp_lbl)}]</span> "
                    f"Recommended TWR ≥ {wp_cur['min_twr_rec']:.1f}x (current {sz['twr']:.2f}x)."
                )
            else:
                lines.append(
                    f"<span style='color:{wp_cur['accent']};font-weight:700;'>[Thời tiết: {html.escape(wp_lbl)}]</span> "
                    f"Khuyến nghị TWR ≥ {wp_cur['min_twr_rec']:.1f}x (hiện {sz['twr']:.2f}x)."
                )
        self.lbl_checks.setText("<br>".join(lines))

        pts = compute_battery_weight_curve(
            self.build_names["frame"],
            self.build_names["motor"],
            self.build_names["prop"],
            self.build_names["payload"],
            cells=BATTERIES[self.build_names["battery"]]["cells"],
        )
        self.bat_curve.set_data(pts, BATTERIES[self.build_names["battery"]]["mass_kg"], sz["flight_time_min"])

        self.btn_deploy.setEnabled(sz["can_fly"])
        self.btn_deploy.setText(tr(lang, "hangar_deploy" if sz["can_fly"] else "hangar_deploy_fail"))
        self._rebuild_mission_drone_buttons()

    def _rebuild_mission_drone_buttons(self):
        if not hasattr(self, "_mission_drone_box"):
            return
        while self._mission_drone_box.count():
            item = self._mission_drone_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        lang_d = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        choices = MISSION_DRONE_CHOICES.get(self.mission_name, [])
        for label, ic_name, livery, bdict in choices:
            sz_c = validate_uav_build(bdict["frame"], bdict["motor"], bdict["prop"], bdict["battery"], bdict["payload"])
            is_cur = (
                self.build_names.get("frame") == bdict["frame"]
                and self.build_names.get("motor") == bdict["motor"]
                and self.build_names.get("battery") == bdict["battery"]
                and self.build_names.get("payload") == bdict["payload"]
            )
            min_u = "m" if lang_d == "en" else "p"
            btn = QPushButton(f"{part_display(lang_d, label)}  •  TWR {sz_c['twr']:.1f}x  •  ~{sz_c['flight_time_min']:.0f}{min_u}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(38)
            btn.setIcon(make_icon(ic_name, THEME["amber"] if is_cur else THEME["cyan"], 14))
            btn.setIconSize(QSize(14, 14))
            if is_cur:
                btn.setStyleSheet(
                    "QPushButton{background:rgba(251,191,36,36);border:1.5px solid #fbbf24;"
                    "border-radius:10px;padding:7px 11px;color:#fef08a;font-size:12px;font-weight:700;text-align:left;}"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton{background:rgba(28,33,54,220);border:1px solid rgba(123,241,225,85);"
                    "border-radius:10px;padding:7px 11px;color:#fdf6e3;font-size:12px;font-weight:600;text-align:left;}"
                    "QPushButton:hover{border-color:#fbbf24;background:rgba(46,52,82,235);}"
                )
            btn.clicked.connect(lambda _=False, b=bdict, liv=livery: self._pick_mission_drone(b, liv))
            self._mission_drone_box.addWidget(btn)

    def _pick_mission_drone(self, bdict: dict, livery: str):
        self.build_names = dict(bdict)
        self.build_names["livery"] = livery
        self.build_names.setdefault("face_style", FACE_STYLES[0])
        for k in ("frame", "motor", "prop", "battery", "payload"):
            if k in self.combos:
                self.combos[k].blockSignals(True)
                self._set_combo_by_data(self.combos[k], self.build_names[k])
                self.combos[k].blockSignals(False)
        self.livery_picker.set_livery(livery)
        self._dirty_build = True
        self._sync_hangar()
        self.sfx.play("CLICK")

    def _on_studio_action(self, action: str):
        if action == "design":
            self.flight_gl.show_title_screen = False
            self.switch_tab(0, animated=True)
        elif action == "python":
            self.open_lab(0)
        elif action == "analysis":
            self.flight_gl.show_title_screen = False
            self.switch_tab(2, animated=True)

    def _active_bb_data(self):
        hist = self.cmb_bb_history.currentData() if hasattr(self, "cmb_bb_history") else None
        if hist:
            try:
                recs,ctx=load_log(hist)
            except (OSError,ValueError,TypeError,KeyError) as err:
                self.lbl_bb_advice.setText(f"Lỗi nhật ký • {err}")
                return [],{},os.path.basename(hist)
            return recs, ctx, os.path.basename(hist)
        ctx = getattr(self.bb, "context", None) or {
            "build": dict(self.build_names),
            "mission": self.mission_name,
            "map": self.map_id,
            "weather": self.weather_id,
            "cells": self.sim.battery["cells"],
            "testing": self.testing,
        }
        return list(self.bb.records), ctx, "Chuyến bay hiện tại"

    def _show_segments(self):
        from flight_review import Steps
        rows,_,_=self._active_bb_data()
        dlg=Steps(self,rows)
        dlg.exec()
        dlg.deleteLater()

    def _open_replay(self):
        from replay_panel import FlightReplayDialog
        from flight_review import Playback,recorded_world
        recs,ctx,lbl=self._active_bb_data()
        if not recs:
            QMessageBox.information(self,"Phát lại","Không có dữ liệu hợp lệ.")
            return
        def snapshot(_):
            dlg._timer.stop()
            try:
                view=Playback(dlg,recs,ctx,dlg.idx)
                view.exec()
                view.deleteLater()
            except (ValueError,TypeError,KeyError) as exc:
                QMessageBox.warning(dlg,"Thiếu cấu hình bản ghi",str(exc))
        world=recorded_world(ctx)
        dlg=FlightReplayDialog(recs,title_label=lbl,parent=self,
            on_sync_3d=snapshot if ctx.get("build") and world else None,
            world=world,language=self.settings.get("language","vi"))
        dlg.exec()
        dlg.deleteLater()

    def _open_compare(self, tab: int = 0):
        from compare_dialog import CompareDialog
        def _apply_b(new_b):
            self.build_names.update(new_b)
            for k in ("frame", "motor", "prop", "battery", "payload"):
                if k in self.combos and k in self.build_names:
                    self.combos[k].blockSignals(True)
                    self._set_combo_by_data(self.combos[k], self.build_names[k])
                    self.combos[k].blockSignals(False)
            self._dirty_build = True
            self._sync_hangar()
        dlg = CompareDialog(
            self.build_names, self.log_dir, parent=self,
            on_apply_build=_apply_b, initial_tab=tab,
            language=self.settings.get("language", "vi"),
        )
        dlg.exec()
        dlg.deleteLater()

    def _open_mission_builder(self):
        from mission_builder import MissionBuilderDialog
        def _launch(mname, map_id):
            self.mission_name = mname
            self.map_id = map_id
            self.testing = False
            self._deploy_to_flight()
        dlg = MissionBuilderDialog(parent=self, on_launch=_launch, language=self.settings.get("language", "vi"))
        dlg.exec()
        dlg.deleteLater()

    def _export_pdf_report(self):
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        en = (lang == "en")
        if not self.settings.get("save_local_logs",True):
            QMessageBox.warning(self, "Privacy" if en else "Quyền riêng tư",
                                "Local flight logging is disabled in Settings." if en else "Đã tắt lưu nhật ký cục bộ.")
            return
        try:
            from report_exporter import export_pdf_report
            recs, ctx, _lbl = self._active_bb_data()
            if not recs:
                QMessageBox.information(self, "Export PDF" if en else "Xuất PDF",
                                        "No flight data available." if en else "Chưa có dữ liệu chuyến bay.")
                return
            os.makedirs(self.log_dir, exist_ok=True)
            stamp = str(time.time_ns())
            out_p = os.path.join(self.log_dir, f"report_{stamp}.pdf")
            metrics = self.bb.analyze_flight(self.sim) if not self.cmb_bb_history.currentData() else analyze_records(recs, ctx)
            export_pdf_report(out_p, recs, metrics, ctx,
                              pilot_name=self.settings.get("pilot_name", "CODE UAV TO PASS Pilot" if en else "Phi công UAV"),
                              language=lang)
            QMessageBox.information(self, "Export PDF Report" if en else "Xuất báo cáo PDF",
                                    f"Saved experimental PDF report to:\n{out_p}" if en else f"Đã lưu báo cáo thực nghiệm PDF tại:\n{out_p}")
        except (OSError,ValueError,TypeError,ImportError) as err:
            QMessageBox.warning(self, "Report Export Error" if en else "Lỗi xuất báo cáo", str(err))

    def _export_md_report(self):
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        en = (lang == "en")
        if not self.settings.get("save_local_logs",True):
            QMessageBox.warning(self, "Privacy" if en else "Quyền riêng tư",
                                "Local flight logging is disabled in Settings." if en else "Đã tắt lưu nhật ký cục bộ.")
            return
        try:
            from report_exporter import export_markdown_report
            recs, ctx, _lbl = self._active_bb_data()
            if not recs:
                QMessageBox.information(self, "Export MD" if en else "Xuất MD",
                                        "No flight data available." if en else "Chưa có dữ liệu chuyến bay.")
                return
            os.makedirs(self.log_dir, exist_ok=True)
            stamp = str(time.time_ns())
            out_p = os.path.join(self.log_dir, f"report_{stamp}.md")
            metrics = self.bb.analyze_flight(self.sim) if not self.cmb_bb_history.currentData() else analyze_records(recs, ctx)
            export_markdown_report(out_p, recs, metrics, ctx,
                                   pilot_name=self.settings.get("pilot_name", "CODE UAV TO PASS Pilot" if en else "Phi công UAV"),
                                   language=lang)
            QMessageBox.information(self, "Export Markdown Report" if en else "Xuất báo cáo Markdown",
                                    f"Saved Markdown report to:\n{out_p}" if en else f"Đã lưu báo cáo Markdown tại:\n{out_p}")
        except (OSError,ValueError,TypeError,ImportError) as err:
            QMessageBox.warning(self, "Report Export Error" if en else "Lỗi xuất báo cáo", str(err))

    def _open_map_planner(self):
        from range_map import MapPlannerDialog
        was_active = self.timer.isActive()
        self.timer.stop()
        self._schedule_presentation(False)
        self._release_controls()
        try:
            dlg = MapPlannerDialog(self)
            dlg.exec()
            dlg.deleteLater()
        finally:
            self.last_frame = time.perf_counter()
            if was_active:
                self.timer.start(16)

    def _enter_test_range(self):
        """Enter flat calm UAV Test Range preserving the user's assembled UAV configuration."""
        def _go():
            if not self._archive(): return
            self.testing = True
            self.flight_gl.show_title_screen = False
            self.topbar.setVisible(False)
            self.flight_side_scroll.setVisible(True)
            en_tr = (self.settings.get("language", "vi") == "en")
            self.btn_toggle_side.setText("Panel" if en_tr else "Bảng")
            self._dirty_build = False
            self._reset_flight()
            self.switch_tab(1, animated=False)
        self._fade_to(_go)

    def _deploy_to_flight(self):
        self._prepare_flight_hud()
        def _go():
            if not self._archive(): return
            self.testing = False
            self.flight_gl.show_title_screen = False
            self.topbar.setVisible(False)
            self.flight_side_scroll.setVisible(True)
            en_dp = (self.settings.get("language", "vi") == "en")
            self.btn_toggle_side.setText("Panel" if en_dp else "Bảng")
            self._dirty_build = False
            self._reset_flight()
            self.switch_tab(1, animated=False)
        self._fade_to(_go)

    def _archive(self):
        if not self.bb.records or self._saved_record is self.bb.records[-1] or not self.settings.get("save_local_logs",True):
            return True
        try:
            self.bb.export_csv(self.log_dir)
            self._saved_record = self.bb.records[-1]
            return True
        except (OSError,ValueError,TypeError) as exc:
            QMessageBox.warning(self,"Không thể lưu chuyến bay",str(exc))
            return False

    def closeEvent(self,event):
        if not self._archive():
            event.ignore()
            return
        if hasattr(self, "rotor_sfx"):
            self.rotor_sfx.close()
        if hasattr(self, "sitl"):
            self.sitl.stop()
        self.timer.stop()
        self._schedule_hud_worker(False)
        if hasattr(self, "hangar_gl") and hasattr(self.hangar_gl, "cleanup_gl"):
            self.hangar_gl.cleanup_gl()
        if hasattr(self, "flight_gl") and hasattr(self.flight_gl, "cleanup_gl"):
            self.flight_gl.cleanup_gl()
        # The HUD executor is shared by all windows and joined at Python exit.
        QApplication.instance().removeEventFilter(self)
        super().closeEvent(event)

    def _reset_flight(self):
        if not self._archive():
            return False
        self.wall_s=self.lost_s=0.
        self._rtf=1.
        self._pad_engaged=False
        if hasattr(self,"sitl"):
            self.sitl.flush(self.sim)
        self._accumulator=0.
        self.sim.reset(self.build_names, self.mission_name)
        self.sim.set_map(self.map_id)
        if self.testing:
            self.sim.enter_range()
            self.flight_gl.set_weather("clear")
        else:
            self.sim.set_weather(self.weather_id)
            self.flight_gl.set_weather(self.weather_id)
        self.link.send_command("SET_FACE_STYLE", face_style=self.build_names.get("face_style", FACE_STYLES[0]))
        self.bb.reset()
        self._saved_record = None
        self.cmb_bb_history.setCurrentIndex(0)
        self.next_panel_update = 0
        self._release_controls()
        lang_r = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        en_r = (lang_r == "en")
        self._refresh_mission_ui()
        self._refresh_bb_context()
        self.btn_pause.setText(tr(lang_r, "btn_pause", "Dừng"))
        self.btn_pause.setIcon(make_icon("pause", THEME["text_secondary"], 12))
        if self.testing:
            self.flight_gl.show_toast(
                "UAV Test Range (10 m grid, calm wind) • Keeping your build • Press [T] to take off!"
                if en_r else
                "Bãi thử nghiệm UAV (lưới 10 m, không gió) • Giữ nguyên cấu hình đã lắp • [T] cất cánh!",
                3.0,
            )
        else:
            wp_cur = WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])
            wp_lbl = wp_cur.get("label_en", wp_cur["label"]) if en_r else wp_cur["label"]
            mp_cur = MAPS.get(self.map_id, MAPS["pine_valley"])
            m_lbl = map_text(lang_r, self.map_id, (mp_cur["label"], mp_cur["badge"], mp_cur["desc"]))[0]
            self.flight_gl.show_toast(
                f"{m_lbl} • {wp_lbl} • Drag mouse to steer yaw • [T] to take off!"
                if en_r else
                f"{m_lbl} • {wp_lbl} • Kéo chuột xoay mũi • [T] cất cánh!",
                2.8,
            )

    def _refresh_mission_ui(self):
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        if self.testing:
            if lang == "en":
                self.lbl_mission_brief.setText(
                    f"<b style='color:{THEME['cyan']};'>UAV Test Range (Sandbox)</b><br>"
                    "10 m coordinate grid • Calm wind • Unlimited time • Use 2D Map or Python Lab to experiment."
                )
            else:
                self.lbl_mission_brief.setText(
                    f"<b style='color:{THEME['cyan']};'>Bãi thử nghiệm UAV (Tự do)</b><br>"
                    "Lưới tọa độ 10 m • Không gió • Không giới hạn thời gian • Dùng Bản đồ 2D hoặc Python Lab để thử nghiệm."
                )
            return
        m = resolve_mission_for_map(self.mission_name, self.map_id)
        m_title, m_brief = mission_display(lang, self.mission_name, m["brief"])
        self.lbl_mission_brief.setText(f"<b style='color:{THEME['cyan']};'>{html.escape(m_title)}</b><br>{html.escape(m_brief)}")

    def open_title_screen(self):
        self._prepare_flight_hud()
        def _go():
            self.flight_gl.show_title_screen = True
            self.topbar.setVisible(False)
            self.flight_side_scroll.setVisible(False)
            self.stack.setCurrentIndex(1)
            self.btn_toggle_side.setVisible(False)
            self.flight_gl.update()
        self._fade_to(_go)

    def _on_title_start(self):
        # Bay thử nghiệm: giữ nguyên cấu hình UAV người dùng đã lắp, vào Bãi thử 10 m không tính điểm!
        self._enter_test_range()

    def _on_title_hangar(self, show_guide: bool = True):
        # Chiến Dịch: Hiện bảng Hướng dẫn -> ấn Đã hiểu -> mở Bước 1 full kính mờ!
        self._capture_bb_backdrop()
        def _go():
            self.flight_gl.show_title_screen = False
            self.topbar.setVisible(False)
            self.switch_tab(3, animated=False)
            if show_guide and self.timer.isActive():
                GuideDialog(parent=self, language=self.settings.get("language", "vi")).exec()
        self._fade_to(_go)

    _BLOCK_LABELS = {
        "TAKEOFF": "Cất cánh",
        "GOTO_NEXT": "Điểm kế",
        "ALL_TARGETS": "Tất cả",
        "PAYLOAD": "Hành động",
        "ORBIT": "Bay vòng",
        "RTL": "Về tổ",
    }

    _BLOCK_LABELS_EN = {
        "TAKEOFF": "Takeoff",
        "GOTO_NEXT": "Next Tgt",
        "ALL_TARGETS": "All Tgts",
        "PAYLOAD": "Payload",
        "ORBIT": "Orbit",
        "RTL": "Home RTL",
    }

    def _refresh_block_chain(self):
        en = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
        if not self.flight_blocks:
            self.lbl_block_chain.setText(
                "No blocks queued — click + buttons above to build a flight sequence."
                if en else
                "Chưa có khối bay — nhấn nút + ở trên để xếp chuỗi."
            )
        else:
            lbls = self._BLOCK_LABELS_EN if en else self._BLOCK_LABELS
            chain = " → ".join(lbls.get(b, str(b)) for b in self.flight_blocks)
            self.lbl_block_chain.setText(chain)

    def _add_flight_block(self, code):
        en = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
        if len(self.flight_blocks) < 8:
            self.flight_blocks.append(code)
            self._refresh_block_chain()
        else:
            self.flight_gl.show_toast("Maximum 8 flight blocks per chain!" if en else "Tối đa 8 khối bay trong một chuỗi!", 1.8)
        self.sfx.play("CLICK")

    def _pop_flight_block(self):
        if self.flight_blocks:
            self.flight_blocks.pop()
            self._refresh_block_chain()
        self.sfx.play("CLICK")

    def _clear_flight_blocks(self):
        self.flight_blocks.clear()
        self._refresh_block_chain()
        self.sfx.play("CLICK")

    def run_program(self,blocks):
        # Validate on an isolated simulator before replacing any live data.
        candidate=UAVSimulator(self.build_names,self.mission_name)
        candidate.set_map(self.map_id)
        if self.testing:
            candidate.enter_range()
        else:
            candidate.set_weather(self.weather_id)
        ok,msg=candidate.compile_and_run_blocks(blocks)
        if not ok:
            return False,msg
        if self._reset_flight() is False:
            return False,"Chưa lưu được chuyến cũ."
        self._dirty_build=False
        self.flight_gl.show_title_screen=False
        self.flight_side_scroll.setVisible(True)
        self.flight_blocks=list(blocks)
        self._refresh_block_chain()
        self.switch_tab(1)
        return self.link.send_command("RUN_BLOCKS",blocks=list(blocks))

    def _run_flight_blocks(self):
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        en = (lang == "en")
        if not self.flight_blocks:
            self.flight_gl.show_toast("Add at least 1 flight block before running!" if en else "Hãy thêm ít nhất 1 khối bay trước khi chạy!", 2.0)
            return
        if self.sim.mode == "CRASHED" or self.sim.mission_state in ("VICTORY", "FAILED"):
            if self._reset_flight() is False: return
        ok, msg = self.link.send_command("RUN_BLOCKS", blocks=list(self.flight_blocks))
        dmsg = log_display(lang, str(msg))
        self.flight_gl.show_toast(dmsg if ok else (f"Cannot run blocks: {dmsg}" if en else f"Không thể chạy khối: {dmsg}"), 2.6)
        self.flight_gl.setFocus()

    def _toggle_sfx(self):
        self.sfx.enabled = not self.sfx.enabled
        self.settings["sound_enabled"] = self.sfx.enabled
        save_settings(self.settings)
        self.flight_gl.sound_enabled = self.sfx.enabled
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        self.btn_sfx.setText(tr(lang, "btn_sfx_on" if self.sfx.enabled else "btn_sfx_off"))
        self.btn_sfx.setIcon(make_icon("sound_on" if self.sfx.enabled else "sound_off",
                                       THEME["emerald_hi"] if self.sfx.enabled else THEME["text_muted"], 12))
        self.flight_gl.hud.update()

    def _toggle_pause(self):
        self._release_controls()
        self.sim.set_sticks(0,0,0,0)
        self.sitl.flush(self.sim)
        state = self.sim.toggle_pause()
        is_paused = (state == "PAUSED")
        en = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
        self.btn_pause.setText(("Resume" if is_paused else "Pause") if en else ("Tiếp" if is_paused else "Dừng"))
        self.btn_pause.setIcon(make_icon("play" if is_paused else "pause",
                                         THEME["cyan"] if is_paused else THEME["text_secondary"], 12))

    def _send_simple_cmd(self, cmd):
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        en = (lang == "en")
        if cmd == "AUTO":
            if self.sim.mode == "CRASHED" or self.sim.mission_state in ("VICTORY", "FAILED"):
                if self._reset_flight() is False: return
            if not self.sim.waypoints:
                self.sim.load_default_mission_waypoints()
            ok, msg = self.link.send_command("AUTO")
            if not ok:
                self.flight_gl.show_toast(log_display(lang, str(msg)), 2.5)
        elif cmd == "TOGGLE_MANUAL_MODE":
            nxt = "STABILIZE" if self.sim.manual_flight_mode == "POS_HOLD" else "POS_HOLD"
            self.link.send_command("SET_MANUAL_MODE", mode=nxt)
            self.flight_gl.show_toast(f"{'Manual mode' if en else 'Chế độ lái tay'}: {nxt}", 1.8)
        elif cmd == "QUICK_TAKEOFF":
            if self.sim.mode == "CRASHED" or self.sim.mission_state in ("VICTORY", "FAILED"):
                if self._reset_flight() is False: return
            ok, msg = self.link.send_command("QUICK_TAKEOFF")
            if not ok:
                self.flight_gl.show_toast(log_display(lang, str(msg)), 2.5)
        elif cmd == "PAYLOAD_TRIGGER":
            ok, msg = self.link.send_command("PAYLOAD_TRIGGER")
            self.flight_gl.show_toast(log_display(lang, str(msg)), 2.0)
        elif cmd == "INJECT_MOTOR_FAIL":
            if not self.sim.inject_motor_failure():
                self.flight_gl.show_toast(
                    "Motor failure can only be injected while airborne!" if en else "Chỉ hỏng motor khi UAV đang bay trên không!",
                    2.0,
                )
        else:
            self.link.send_command(cmd)
        self.flight_gl.setFocus()

    def _on_virtual_sticks(self, pitch, roll, thr, yaw):
        en = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
        if abs(pitch) > 0.1 or abs(roll) > 0.1 or abs(thr) > 0.1 or abs(yaw) > 0.1:
            if not self.sim.armed and self.sim.mission_state == "READY" and thr > 0.25:
                self._send_simple_cmd("QUICK_TAKEOFF")
            elif self.sim.mode in ("AUTO", "LOITER", "RTL_CLIMB", "RTL_CRUISE", "RTL_DESCEND", "LAND"):
                ok, _ = self.link.send_command("MANUAL_TAKEOVER")
                if ok:
                    self.flight_gl.show_toast(
                        "Pilot takeover -> Manual flight (POS_HOLD)" if en else "Phi công tiếp quản -> Tự lái tay (POS_HOLD)",
                        2.0,
                    )
        self.link.send_command("SET_STICKS", pitch=pitch, roll=roll, thr=thr, yaw=yaw)

    def _make_kpi_card(self, title, col, ic_name):
        card = QFrame()
        card.setObjectName("KpiCard")
        card.setStyleSheet(
            f"QFrame#KpiCard {{ background:rgba(22, 26, 44, 200); border:1px solid rgba(123, 241, 225, 82); "
            f"border-top: 2px solid {col}; border-radius:11px; }}"
            "QLabel{background:transparent;border:none;}"
        )
        cv = QVBoxLayout(card)
        cv.setContentsMargins(10, 7, 10, 7)
        cv.setSpacing(3)
        hdr = QHBoxLayout()
        hdr.setSpacing(5)
        ic_lbl = QLabel()
        ic_lbl.setPixmap(make_icon(ic_name, col, 13).pixmap(13, 13))
        ic_lbl.setFixedWidth(15)
        hdr.addWidget(ic_lbl)
        l_t = QLabel(title)
        l_t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        l_t.setStyleSheet(f"color:{THEME['text_muted']};font-size:10px;font-weight:700;letter-spacing:0.5px;")
        hdr.addWidget(l_t, 1)
        cv.addLayout(hdr)
        l_v = QLabel("--")
        l_v.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        l_v.setStyleSheet(f"color:{col};font-family:Consolas;font-size:15px;font-weight:700;")
        cv.addWidget(l_v)
        return card, l_v, l_t

    def _set_verdict_badge(self, text, fg, bg, border=None):
        self.lbl_bb_verdict.setText(text)
        self.lbl_bb_verdict.setStyleSheet(
            f"background:{bg};border:1px solid {border or fg};border-radius:4px;"
            f"padding:3px 9px;color:{fg};font-family:Consolas;font-size:11px;font-weight:700;"
        )

    def _set_bb_chart_mode(self, mode: str):
        self.bb_chart.set_chart_mode(mode)
        for mk, btn in self._bb_mode_btns.items():
            btn.setChecked(mk == mode)

    def _populate_bb_history(self):
        if not hasattr(self, "cmb_bb_history"):
            return
        cur_data = self.cmb_bb_history.currentData()
        self.cmb_bb_history.blockSignals(True)
        self.cmb_bb_history.clear()
        lang = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        self.cmb_bb_history.addItem(tr(lang, "bb_live_item", "Chuyến hiện tại (Live)"), None)
        for path, label in list_saved_logs(self.log_dir)[:25]:
            self.cmb_bb_history.addItem(label, path)
        if cur_data:
            idx = self.cmb_bb_history.findData(cur_data)
            if idx<0:
                self.cmb_bb_history.addItem("Đã chọn • "+os.path.basename(cur_data),cur_data)
                idx=self.cmb_bb_history.count()-1
            if idx >= 0:
                self.cmb_bb_history.setCurrentIndex(idx)
        self.cmb_bb_history.blockSignals(False)

    def _on_bb_history_changed(self):
        path = self.cmb_bb_history.currentData()
        if not path:
            self._refresh_blackbox(refresh_list=False)
            return
        lang_h = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        en_h = (lang_h == "en")
        self.lbl_bb_context.setText("REPLAY   /   "+os.path.basename(path))
        for field in self.bb_cards.values():
            field.setText("—")
        self.bb_chart.set_data([],4)
        self.lbl_bb_advice.setText("Not enough samples" if en_h else "Chưa đủ mẫu")
        try:
            recs, ctx = load_log(path)
        except Exception as exc:
            self.lbl_bb_advice.setText(f"{'Unable to read history file' if en_h else 'Không thể đọc file lịch sử'}: {exc}")
            return
        cells = int(ctx.get("cells", self.sim.battery["cells"]))
        if len(recs) >= 2:
            dur = recs[-1]["time_s"]
            dist = recs[-1].get("distance_m", 0.0) / 1000.0
            en = recs[-1].get("energy_wh", 0.0)
            metrics=analyze_records(recs,ctx)
            min_v = min(r["voltage_v"] / max(1, cells) for r in recs)
            peak_i = max(r["current_a"] for r in recs)
            max_e = max(abs(r["target_alt_m"] - r["alt_m"]) for r in recs)
            self.bb_cards["duration"].setText(f"{dur:.1f}s / {len(recs)} {'pts' if en_h else 'mẫu'}")
            self.bb_cards["distance"].setText(f"{dist:.3f} km")
            self.bb_cards["wh_km"].setText(energy_label(metrics))
            self.bb_cards["min_v"].setText(f"{min_v:.2f} V/cell")
            self.bb_cards["peak_i"].setText(f"{peak_i:.1f} A")
            self.bb_cards["alt_err"].setText(f"{max_e:.1f} m")
            self._set_verdict_badge("History" if en_h else "Lịch sử", "#bae6fd", "rgba(56,189,248,36)", "#38bdf8")
            frm_d = part_display(lang_h, ctx.get("build", {}).get("frame", ""))
            map_d = ("Test Range" if en_h else "Bãi thử") if ctx.get("testing") else map_text(lang_h, ctx.get("map", ""), (ctx.get("map", ""), "", ""))[0]
            self.lbl_bb_advice.setText(
                f"{'Viewing log' if en_h else 'Đang xem lịch sử'}: {os.path.basename(path)}  •  "
                f"{frm_d}  •  {map_d}  •  {'Weather' if en_h else 'Thời tiết'}: {ctx.get('weather', '')}"
            )
        self.bb_chart.set_data(recs, cells)

    def _refresh_blackbox(self, refresh_list=True):
        lang_b = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
        en_b = (lang_b == "en")
        if refresh_list:
            self._populate_bb_history()
        if hasattr(self, "cmb_bb_history") and self.cmb_bb_history.currentData():
            if refresh_list:
                self._on_bb_history_changed()
            return
        self._refresh_bb_context()
        if len(self.bb.records) < 2:
            self._set_verdict_badge("Ready" if en_b else "Sẵn sàng", THEME["text_secondary"], "#272b45", THEME["border_mid"])
            self.bb_cards["duration"].setText(f"0.0s / {len(self.bb.records)} {'pts' if en_b else 'mẫu'}")
            self.bb_cards["distance"].setText("0.0 km")
            self.bb_cards["wh_km"].setText("—")
            v_init = self.sim.voltage_per_cell
            self.bb_cards["min_v"].setText(f"{v_init:.2f} V/cell")
            self.bb_cards["min_v"].setStyleSheet(f"color:{THEME['emerald']};font-family:Consolas;font-size:15px;font-weight:700;")
            self.bb_cards["peak_i"].setText("0.0 A")
            self.bb_cards["alt_err"].setText("0.0 m")
            self.lbl_bb_advice.setText(
                "Tip: Not enough flight data yet — switch to 3D Flight and press [T] to fly manually or [G] for AUTO."
                if en_b else
                "Khuyến nghị: Chưa đủ dữ liệu bay — hãy sang Buồng lái 3D nhấn [T] để tự bay hoặc [G] để bay AUTO."
            )
            self.bb_chart.set_data(self.bb.records, self.sim.battery["cells"])
            return

        metrics = self.bb.analyze_flight(self.sim)
        self.bb_cards["duration"].setText(f"{metrics['duration_s']}s / {len(self.bb.records)} {'pts' if en_b else 'mẫu'}")
        self.bb_cards["distance"].setText(f"{metrics['distance_km']} km")
        self.bb_cards["wh_km"].setText(energy_label(metrics))
        min_v = metrics["min_v_cell"]
        self.bb_cards["min_v"].setText(f"{min_v:.2f} V/cell")
        self.bb_cards["min_v"].setStyleSheet(
            f"color:{THEME['crimson'] if min_v < CELL_LOW_V else THEME['emerald']};font-family:Consolas;font-size:15px;font-weight:700;"
        )
        self.bb_cards["peak_i"].setText(f"{metrics['peak_current_a']:.1f} A")
        self.bb_cards["alt_err"].setText(f"{metrics['max_alt_err_m']:.1f} m")

        raw_advice = metrics.get("advice") or ["Đang ghi dữ liệu chuyến bay..."]
        advice_list = [log_display(lang_b, a) for a in raw_advice]
        advice_joined = " • ".join(advice_list)
        raw_joined = " • ".join(raw_advice)
        if min_v < CELL_CUTOFF_V or self.sim.mode == "CRASHED":
            self._set_verdict_badge("Alert" if en_b else "Cảnh báo", "#fecaca", "rgba(249,112,102,42)", "#f97066")
        elif min_v < CELL_LOW_V or "Overshoot" in raw_joined or "giảm" in raw_joined.lower():
            self._set_verdict_badge("Notice" if en_b else "Lưu ý", "#fde68a", "rgba(251,191,36,42)", "#fbbf24")
        else:
            self._set_verdict_badge("Recorded" if en_b else "Đã ghi", "#7bf1e1", "rgba(123,241,225,36)", "#7bf1e1")

        self.lbl_bb_advice.setText(advice_joined)
        self.bb_chart.set_data(self.bb.records, self.sim.battery["cells"])

    def _export_blackbox(self):
        en = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
        if not self.settings.get("save_local_logs", True):
            QMessageBox.information(
                self, "Privacy" if en else "Quyền riêng tư",
                "Local flight logging is turned OFF in Settings → Account & Privacy."
                if en else
                "Tùy chọn lưu nhật ký bay cục bộ đang TẮT trong Cài đặt → Tài khoản & Riêng tư.",
            )
            return
        rows,ctx,label=self._active_bb_data()
        if not rows:
            QMessageBox.information(self, "Blackbox" if en else "Nhật ký", "No valid flight records." if en else "Không có bản ghi hợp lệ.")
            return
        try:
            path=save_log(self.log_dir,rows,ctx)
        except (OSError,ValueError,TypeError) as exc:
            QMessageBox.warning(self, "CSV Export Error" if en else "Lỗi xuất CSV", str(exc))
            return
        QMessageBox.information(self, "CSV Exported" if en else "Đã xuất CSV", label+"\n"+path)

    # ---------------- BÀN PHÍM LÁI TRỰC TIẾP & VÒNG LẶP 60Hz ----------------
    def _resolve_key(self, ev):
        vk = ev.nativeVirtualKey() if hasattr(ev, "nativeVirtualKey") else 0
        return self._VK_MAP.get(vk, ev.key())

    def eventFilter(self, obj, ev):
        if QApplication.activeModalWidget() is not None:
            return super().eventFilter(obj, ev)
        if obj is self and ev.type() == QEvent.Type.WindowDeactivate:
            self._schedule_presentation(False)
            self._release_controls()

        ev_type = ev.type()
        if ev_type in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and ev.isAutoRepeat():
            if (self.stack.currentIndex() == 1 and not self.flight_gl.show_title_screen
                    and self._resolve_key(ev) in self._FLIGHT_KEYS):
                return True
            return super().eventFilter(obj, ev)

        is_press = ev_type == QEvent.Type.KeyPress
        is_release = ev_type == QEvent.Type.KeyRelease
        if not (is_press or is_release):
            return super().eventFilter(obj, ev)

        k = self._resolve_key(ev)
        if is_press:
            ctrl = ev.modifiers() == Qt.KeyboardModifier.ControlModifier
            in_active_flight = (self.stack.currentIndex() == 1 and not self.flight_gl.show_title_screen and self.sim.armed)
            actions = ({Qt.Key.Key_S:"save", Qt.Key.Key_O:"open"} if (ctrl and not in_active_flight) else
                       {Qt.Key.Key_F1:"guide", Qt.Key.Key_F2:"devices"})
            if ev.key() in actions:
                from studio_tools import command
                command(self,actions[ev.key()])
                return True
        if is_press and k == Qt.Key.Key_F11:
            self._toggle_fullscreen()
            return True
        if is_press and k == Qt.Key.Key_N:
            self._cycle_env()
            return True
        if self.stack.currentIndex() != 1:
            return super().eventFilter(obj, ev)
        if self.flight_gl.show_title_screen and is_press:
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self._on_title_start()
                return True
            if k == Qt.Key.Key_Escape:
                self._on_title_hangar()
                return True
            return super().eventFilter(obj, ev)
        if is_release:
            self.pressed_keys.discard(k)
            return super().eventFilter(obj, ev)

        self.pressed_keys.add(k)
        if k == Qt.Key.Key_F7:
            self.open_lab()
            return True
        if k == Qt.Key.Key_F9:
            if ev.isAutoRepeat():
                return True
            en_k = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
            saved = getattr(self, "_performance_geometry", None)
            if saved is not None:
                self.restoreGeometry(saved)
                self._performance_geometry = None
                self.flight_gl.show_toast("Window restored" if en_k else "Đã khôi phục cửa sổ", 2)
            else:
                self._performance_geometry = self.saveGeometry()
                area = self.screen().availableGeometry()
                self.showNormal()
                self.resize(min(1050,area.width()),min(680,area.height()-40))
                self.move(area.center()-self.rect().center())
                self.flight_gl.gl.fast = True
                self.flight_gl.show_toast("FPS Priority • Press F9 to restore" if en_k else "Ưu tiên FPS • F9 để khôi phục", 2)
            return True
        if k == Qt.Key.Key_F8:
            en_k = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
            gl = self.flight_gl.gl
            gl.fast = not gl.fast
            if en_k:
                msg_lod = ("3D 100% • Auto LOD" if self.isFullScreen() else "3D Auto • HUD 100%") if gl.fast else "3D 100% • Full Detail"
            else:
                msg_lod = ("3D 100% • Chi tiết tự động" if self.isFullScreen() else "3D tự động • HUD 100%") if gl.fast else "3D 100% • Chi tiết đầy đủ"
            self.flight_gl.show_toast(msg_lod, 2)
            return True
        if k == Qt.Key.Key_Tab:
            self._toggle_side_panel()
            return True
        if k in self._KEY_COMMANDS:
            self._send_simple_cmd(self._KEY_COMMANDS[k])
            return True
        if k in (Qt.Key.Key_Escape, Qt.Key.Key_P):
            self._open_settings(flight_pause_mode=True)
            return True
        if k == Qt.Key.Key_R:
            self._reset_flight()
            return True
        if k == Qt.Key.Key_V:
            self.flight_gl.cycle_camera()
            return True
        if Qt.Key.Key_1 <= k <= Qt.Key.Key_5:
            self.flight_gl.cycle_camera(k - Qt.Key.Key_1)
            return True
        if k in self._FLIGHT_KEYS:
            # Nếu đang đứng trên mặt đất mà nhấn Space/W/↑ -> tự cất cánh lái tay ngay!
            if not self.sim.armed and self.sim.mission_state == "READY":
                if k in self._TAKEOFF_TRIGGER_KEYS:
                    self._send_simple_cmd("QUICK_TAKEOFF")
                else:
                    en_k = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
                    self.flight_gl.show_toast(
                        "Press [T] or [Space]/[W] to take off first!" if en_k else "Nhấn [T] hoặc [Space]/[W] để cất cánh trước khi lái!",
                        2.0,
                    )
            elif self.sim.mode in ("AUTO", "LOITER", "RTL_CLIMB", "RTL_CRUISE", "RTL_DESCEND", "LAND"):
                ok, _ = self.link.send_command("MANUAL_TAKEOVER")
                if ok:
                    en_k = (self.settings.get("language", "vi") == "en") if hasattr(self, "settings") else False
                    self.flight_gl.show_toast(
                        "Pilot takeover -> Manual flight (POS_HOLD)" if en_k else "Phi công tiếp quản -> Chế độ Tự lái tay (POS_HOLD)",
                        2.0,
                    )
            return True
        return super().eventFilter(obj, ev)

    def _apply_keyboard_sticks(self):
        if self.flight_gl._stick_drag is not None:
            return True
        pk = self.pressed_keys
        pitch = (1.0 if (Qt.Key.Key_Up in pk or Qt.Key.Key_W in pk) else 0.0) - (1.0 if (Qt.Key.Key_Down in pk or Qt.Key.Key_S in pk) else 0.0)
        roll = (1.0 if (Qt.Key.Key_Right in pk or Qt.Key.Key_D in pk) else 0.0) - (1.0 if (Qt.Key.Key_Left in pk or Qt.Key.Key_A in pk) else 0.0)
        thr = (1.0 if (Qt.Key.Key_Space in pk or Qt.Key.Key_PageUp in pk) else 0.0) - (
            1.0 if (Qt.Key.Key_Shift in pk or Qt.Key.Key_Control in pk or Qt.Key.Key_PageDown in pk) else 0.0
        )
        yaw = (1.0 if Qt.Key.Key_E in pk else 0.0) - (1.0 if Qt.Key.Key_Q in pk else 0.0)
        local=bool(pitch or roll or thr or yaw)
        if not local and self.sitl.enabled and self.sitl.sticks_until:
            return False
        self.link.send_command("SET_STICKS", pitch=pitch, roll=roll, thr=thr, yaw=yaw)
        return local

    def open_monitor(self):
        from telemetry_view import Monitor
        if not hasattr(self,"live_monitor"):
            self.live_monitor=Monitor(self)
        self.live_monitor.show()
        self.live_monitor.raise_()

    def open_lab(self,tab=0):
        from flight_lab import Lab
        active = self.timer.isActive()
        self.timer.stop()
        self._schedule_presentation(False)
        self._release_controls()
        try:
            dialog=Lab(self,tab)
            dialog.exec()
            dialog.deleteLater()
        finally:
            self.sitl.flush(self.sim)
            self.last_frame=time.perf_counter()
            if active:
                self.timer.start(16)

    def _schedule_presentation(self, active):
        # MMCSS registration is local to this GUI thread. Never change the
        # machine power plan, processor affinity or other processes' priority.
        if sys.platform != "win32" or active == getattr(self, "_presentation_active", False):
            return
        self._presentation_active = active
        if not active:
            handle = getattr(self, "_presentation_handle", None)
            if handle and self._avrt.AvRevertMmThreadCharacteristics(handle):
                self._presentation_handle = None
            return
        if getattr(self, "_presentation_handle", None):
            return
        import ctypes as ct
        try:
            lib = ct.WinDLL("avrt.dll", winmode=0x800)
            register = lib.AvSetMmThreadCharacteristicsW
            register.argtypes = [ct.c_wchar_p, ct.POINTER(ct.c_ulong)]
            register.restype = ct.c_void_p
            lib.AvRevertMmThreadCharacteristics.argtypes = [ct.c_void_p]
            lib.AvRevertMmThreadCharacteristics.restype = ct.c_int
            self._avrt = lib
            self._presentation_handle = register("Games", ct.byref(ct.c_ulong()))

        except (AttributeError, OSError):
            # Multimedia scheduling is optional. Keep Qt's existing priority.
            self._presentation_handle = None

    def _schedule_hud_worker(self, active):
        self._schedule_presentation(active and self.sim.mission_state == "PLAYING"
                                    and self.isActiveWindow() and not self.isMinimized())

    def _frame(self):
        # At native F11 resolution 16 ms overloaded the compositor in soak tests.
        # Physics retains its separate 10 ms accumulator.
        flight = self.stack.currentIndex()==1 and not self.flight_gl.show_title_screen
        interval = 20 if flight and self.isFullScreen() else 16
        self._schedule_hud_worker(flight and self.isFullScreen())
        previous_interval = self.timer.interval()
        if previous_interval!=interval:
            self.timer.setInterval(interval)
        now = time.perf_counter()
        # Giới hạn thời gian bù nếu cửa sổ bị hệ điều hành chặn.
        elapsed=max(0.,now-self.last_frame)
        self.tick_late_ms=max(0.,elapsed*1000-previous_interval)
        dt = min(.10, max(.001,elapsed))
        if flight and self.sim.mission_state=="PLAYING":
            self.wall_s=getattr(self,"wall_s",0.)+elapsed
            self.lost_s=getattr(self,"lost_s",0.)+max(0.,elapsed-dt)
            self._rtf=getattr(self,"_rtf",1.)*.9+.1*min(1.,dt/max(elapsed,.001))
        self.last_frame = now
        self._tick_begin=now
        self._on_tick(dt,present=True)
        self._tick_end=time.perf_counter()

    def _on_tick(self, dt=.016, present=False):
        cur_tab = self.stack.currentIndex()
        if cur_tab == 0:
            self.hangar_gl.tick(dt)
            return

        if cur_tab == 1:
            process_controls(self)
            if hasattr(self, "rotor_sfx"):
                self.rotor_sfx.update(
                    self.sim.throttle,
                    self.sim.frame["num_motors"],
                    math.hypot(self.sim.wind_vx, self.sim.wind_vy),
                    self.sim.armed and self.sim.mission_state == "PLAYING",
                    dt=dt,
                )

        if present: after_input=time.perf_counter()
        if cur_tab == 1 and not self.flight_gl.show_title_screen:
            self._accumulator += dt
            steps = min(10, int((self._accumulator + 1e-10) / 0.01))
            self._accumulator = max(0.0, min(0.099, self._accumulator - steps * 0.01))
            for _ in range(steps):
                self.sim.step(dt=.01)
                self.bb.record_if_due(self.sim)
        if cur_tab == 2:
            now=time.perf_counter()
            if now >= self._next_bb_refresh:
                self._next_bb_refresh = now + 0.5
                self._refresh_blackbox()
            return
        if present: after_sim=time.perf_counter()
        events = self.link.consume_gameplay_events()
        for ev in events:
            self.sfx.play(ev["kind"])
        self.flight_gl.handle_gameplay_events(events)

        tel = self.link.read_telemetry()
        if present:
            self.frame_stages=((after_input-self._tick_begin)*1000,(after_sim-after_input)*1000,
                               (time.perf_counter()-after_sim)*1000,
                               (self._tick_begin-getattr(self,"_tick_end",self._tick_begin))*1000)
        tel["TECHNICAL"]=self.technical.isChecked()
        # Fullscreen: composite live values with the existing HUD texture.
        # Repainting a QLabel here forces another top-level Qt composition.
        inline=(self.isFullScreen() and self.flight_gl.height()>=700
                and self.flight_gl.width()>=850 and not self.flight_gl.show_title_screen)
        if self.flight_data.isHidden()!=inline:
            self.flight_data.setVisible(not inline)
        if inline:
            if (not hasattr(self,"_readout_time") or self._readout_time>self.sim.sim_time
                    or self.sim.sim_time-self._readout_time>=.15
                    or self._readout_mode!=(self.sim.mode,tel["TECHNICAL"],self.sim.mission_state)):
                self._readout_time=self.sim.sim_time
                self._readout_mode=(self.sim.mode,tel["TECHNICAL"],self.sim.mission_state)
                self._readout_lines=tuple(flight_readout(self).splitlines())
            tel["READOUT"]=self._readout_lines
        self.flight_gl.set_telemetry(tel, dt=dt, present=present)

        if self.flight_gl.show_title_screen or not self.flight_side_scroll.isVisible():
            return
        if self.sim.sim_time >= self.next_panel_update or self.sim.mission_state != "PLAYING":
            # Keep mission events immediate. Avoid queuing an expensive Qt
            # window update after a late swap on a busy frame.
            # A maximum 100 ms deferral applies only to the side readout.
            playing=self.sim.mission_state=="PLAYING"
            lang_ev = self.settings.get("language", "vi") if hasattr(self, "settings") else "vi"
            if present and playing and self.sim.sim_time<self.next_panel_update+.10:
                busy=time.perf_counter()-self._tick_begin>.011
                if busy and (not tel["EVENTS"] or self.lbl_events.text().endswith(log_display(lang_ev, tel["EVENTS"][-1]))):
                    return
            self.next_panel_update = self.sim.sim_time + .30
            ms = tel["MISSION_STATUS"]
            if not inline:
                self.flight_data.setText(flight_readout(self))
            self.target_progress.set_targets(tel["WORLD_3D"]["targets"], ms["target_progress"])
            events_text="\n".join(log_display(lang_ev, ev_line) for ev_line in tel["EVENTS"][-7:])
            if self.lbl_events.text()!=events_text:
                self.lbl_events.setText(events_text)


def main():
    fmt = QSurfaceFormat()
    fmt.setSamples(0)
    fmt.setSwapInterval(0)
    fmt.setDepthBufferSize(24)
    QSurfaceFormat.setDefaultFormat(fmt)

    app = QApplication(sys.argv)
    from PyQt6.QtCore import QThread
    QThread.currentThread().setPriority(QThread.Priority.HighPriority)
    app.setStyleSheet(APP_QSS)
    win = PyGCSMainWindow()
    win.open_title_screen()
    win.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
