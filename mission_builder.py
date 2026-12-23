# -*- coding: utf-8 -*-
"""
mission_builder.py — Custom Mission Builder with interactive 2D meter-scale canvas.
Persists missions in custom_missions.json and registers them into catalog.MISSIONS at runtime.
"""

import json
import math
import os
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from catalog import MAPS, MISSIONS, WORLD_HEIGHT_M, WORLD_WIDTH_M, register_custom_mission
from trees import LIGHTHOUSE_POS, SOLAR_ARRAYS, TURBINE_PTS, URBAN_BUILDINGS, VOLCANO_SPECS
from ui_theme import THEME

CUSTOM_MISSIONS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "custom_missions.json")

_VALID_ACTIONS = frozenset(("QUÉT CAMERA", "QUAY 4K", "THẢ HÀNG", "PHUN NƯỚC", "VƯỢT CỔNG", "BAY QUA"))
_VALID_PAYLOADS = frozenset(("camera", "cargo", "sprayer", "fpv_cam", "cinema_cam"))


def _finite(val, lo=None, hi=None):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    if lo is not None and f < lo:
        return None
    if hi is not None and f > hi:
        return None
    return f


def validate_mission_spec(spec) -> dict | None:
    """Validate and sanitize a custom mission dictionary; return clean dict or None if malformed."""
    if not isinstance(spec, dict):
        return None
    home = spec.get("home")
    if not isinstance(home, (list, tuple)) or len(home) != 2:
        return None
    hx, hy = _finite(home[0], 20.0, WORLD_WIDTH_M - 20.0), _finite(home[1], 20.0, WORLD_HEIGHT_M - 20.0)
    if hx is None or hy is None:
        return None

    gf = spec.get("geofence", (25.0, 25.0, 575.0, 425.0))
    if not isinstance(gf, (list, tuple)) or len(gf) != 4:
        return None
    gf_vals = [_finite(v, 0.0, WORLD_WIDTH_M if i % 2 == 0 else WORLD_HEIGHT_M) for i, v in enumerate(gf)]
    if any(v is None for v in gf_vals) or gf_vals[0] >= gf_vals[2] - 20.0 or gf_vals[1] >= gf_vals[3] - 20.0:
        return None

    default_map = spec.get("default_map", "urban_grid")
    if not isinstance(default_map, str) or default_map not in MAPS:
        return None
    req_payload = spec.get("required_payload", "camera")
    if not isinstance(req_payload, str) or req_payload not in _VALID_PAYLOADS:
        return None

    t_lim = _finite(spec.get("time_limit_s", 240.0), 30.0, 3600.0)
    rtl_alt = _finite(spec.get("default_rtl_alt", 45.0), 10.0, 100.0)
    if t_lim is None or rtl_alt is None:
        return None

    wind = spec.get("default_wind", (2.0, -1.0))
    if not isinstance(wind, (list, tuple)) or len(wind) != 2:
        return None
    wx, wy = _finite(wind[0], -25.0, 25.0), _finite(wind[1], -25.0, 25.0)
    if wx is None or wy is None:
        return None

    raw_targets = spec.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets:
        return None
    clean_targets = []
    for idx, t in enumerate(raw_targets):
        if not isinstance(t, dict):
            return None
        tname = t.get("name")
        if not isinstance(tname, str) or not tname.strip():
            return None
        tx = _finite(t.get("x"), 0.0, WORLD_WIDTH_M)
        ty = _finite(t.get("y"), 0.0, WORLD_HEIGHT_M)
        talt = _finite(t.get("alt"), 5.0, 100.0)
        act = t.get("action")
        if tx is None or ty is None or talt is None or act not in _VALID_ACTIONS:
            return None
        clean_targets.append({"name": tname.strip(), "x": tx, "y": ty, "alt": talt, "action": act})

    raw_nfz = spec.get("nfz_zones", [])
    if not isinstance(raw_nfz, list):
        return None
    clean_nfz = []
    for z in raw_nfz:
        if not isinstance(z, dict):
            return None
        zx = _finite(z.get("x"), 0.0, WORLD_WIDTH_M)
        zy = _finite(z.get("y"), 0.0, WORLD_HEIGHT_M)
        zr = _finite(z.get("r"), 1.0, 200.0)
        if zx is None or zy is None or zr is None:
            return None
        zname = str(z.get("name", "NFZ")).strip() or "NFZ"
        clean_nfz.append({"name": zname, "x": zx, "y": zy, "r": zr})

    raw_hills = spec.get("hills", [])
    if not isinstance(raw_hills, list):
        return None
    clean_hills = []
    for h in raw_hills:
        if not isinstance(h, dict):
            return None
        h_x = _finite(h.get("x"), 0.0, WORLD_WIDTH_M)
        h_y = _finite(h.get("y"), 0.0, WORLD_HEIGHT_M)
        h_r = _finite(h.get("r"), 1.0, 150.0)
        h_h = _finite(h.get("h"), 1.0, 120.0)
        if h_x is None or h_y is None or h_r is None or h_h is None:
            return None
        hname = str(h.get("name", "Hill")).strip() or "Hill"
        clean_hills.append({"name": hname, "x": h_x, "y": h_y, "r": h_r, "h": h_h})

    return {
        "id": str(spec.get("id") or f"custom_{len(clean_targets)}"),
        "default_map": default_map,
        "required_payload": req_payload,
        "home": [hx, hy],
        "geofence": gf_vals,
        "default_rtl_alt": rtl_alt,
        "time_limit_s": t_lim,
        "default_wind": [wx, wy],
        "nfz_zones": clean_nfz,
        "hills": clean_hills,
        "targets": clean_targets,
        "brief": str(spec.get("brief", "")).strip() or f"Custom mission ({len(clean_targets)} targets).",
    }


def _reject_nan(val):
    raise ValueError(f"Non-finite JSON constant: {val}")


def load_saved_custom_missions(path: str = CUSTOM_MISSIONS_PATH) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f, parse_constant=_reject_nan)
        if not isinstance(raw, dict):
            return {}
        valid = {}
        for name, spec in raw.items():
            if not isinstance(name, str) or not name.strip():
                continue
            clean = validate_mission_spec(spec)
            if clean is None:
                continue
            register_custom_mission(name.strip(), clean)
            valid[name.strip()] = clean
        return valid
    except Exception:
        return {}


def save_custom_missions(data: dict, path: str = CUSTOM_MISSIONS_PATH):
    from PyQt6.QtCore import QSaveFile, QIODevice
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    f = QSaveFile(path)
    if f.open(QIODevice.OpenModeFlag.WriteOnly) and f.write(raw) == len(raw):
        f.commit()


class _BuilderCanvas(QWidget):
    clicked = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 360)
        self.map_id = "canyon"
        self.home = [65.0, 375.0]
        self.targets = []
        self.nfz_zones = []
        self.hills = []

    def set_map(self, map_id: str):
        if map_id in MAPS:
            self.map_id = map_id
            self.update()

    def _rect(self) -> QRectF:
        pad = 20.0
        aw, ah = max(80.0, self.width() - pad * 2), max(60.0, self.height() - pad * 2)
        asp = WORLD_WIDTH_M / WORLD_HEIGHT_M
        w, h = (ah * asp, ah) if aw / ah > asp else (aw, aw / asp)
        return QRectF((self.width() - w) * 0.5, (self.height() - h) * 0.5, w, h)

    def _to_s(self, x, y, r):
        return QPointF(r.left() + x / WORLD_WIDTH_M * r.width(), r.top() + y / WORLD_HEIGHT_M * r.height())

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            r = self._rect()
            if r.contains(ev.position()):
                wx = max(35.0, min(WORLD_WIDTH_M - 35.0, (ev.position().x() - r.left()) / r.width() * WORLD_WIDTH_M))
                wy = max(35.0, min(WORLD_HEIGHT_M - 35.0, (ev.position().y() - r.top()) / r.height() * WORLD_HEIGHT_M))
                self.clicked.emit(round(wx, 1), round(wy, 1))

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0d1322"))
        r = self._rect()
        p.fillRect(r, QColor("#131d31"))
        p.setPen(QPen(QColor(80, 140, 170, 50), 1.0))
        for gx in range(0, 601, 100):
            p.drawLine(self._to_s(gx, 0, r), self._to_s(gx, 450, r))
        for gy in range(0, 451, 90):
            p.drawLine(self._to_s(0, gy, r), self._to_s(600, gy, r))
        sx, sy = r.width() / WORLD_WIDTH_M, r.height() / WORLD_HEIGHT_M

        # Draw biome water, landmarks, skyscrapers, solar arrays, volcanoes & turbines so authors avoid placing targets inside them
        mp_cfg = MAPS.get(self.map_id, {})
        if mp_cfg.get("lake"):
            lx, ly, lr = mp_cfg["lake"]
            p.setBrush(QColor(14, 116, 144, 70))
            p.setPen(QPen(QColor("#38bdf8"), 1.0))
            p.drawEllipse(self._to_s(lx, ly, r), lr * sx, lr * sy)
        if mp_cfg.get("river"):
            p.setPen(QPen(QColor(56, 189, 248, 120), max(3.0, 14.0 * sx)))
            prev_rp = None
            for ry_w in range(0, int(WORLD_HEIGHT_M) + 1, 15):
                rx_w = 250.0 + 62.0 * math.sin(ry_w * 0.014)
                cur_rp = self._to_s(rx_w, ry_w, r)
                if prev_rp is not None:
                    p.drawLine(prev_rp, cur_rp)
                prev_rp = cur_rp
        if mp_cfg.get("urban"):
            p.setBrush(QColor(71, 85, 105, 150))
            p.setPen(QPen(QColor("#94a3b8"), 1.0))
            for bx, by, hw, hd, _bh, _ in URBAN_BUILDINGS:
                p.drawRect(QRectF(self._to_s(bx - hw, by - hd, r), self._to_s(bx + hw, by + hd, r)))
        if mp_cfg.get("solar"):
            p.setBrush(QColor(30, 64, 175, 140))
            p.setPen(QPen(QColor("#60a5fa"), 0.8))
            for spx, spy, sw, sd in SOLAR_ARRAYS:
                p.drawRect(QRectF(self._to_s(spx - sw * 0.5, spy - sd * 0.5, r), self._to_s(spx + sw * 0.5, spy + sd * 0.5, r)))
        if mp_cfg.get("lava"):
            p.setBrush(QColor(185, 28, 28, 85))
            p.setPen(QPen(QColor("#fb923c"), 1.1))
            for vx, vy, _vh, vr in VOLCANO_SPECS:
                p.drawEllipse(self._to_s(vx, vy, r), vr * sx, vr * sy)
        for wx, wy in TURBINE_PTS[:int(mp_cfg.get("turbine_count", 0))]:
            tp = self._to_s(wx, wy, r)
            p.setBrush(QColor("#e2e8f0"))
            p.setPen(QPen(QColor("#38bdf8"), 1.0))
            p.drawEllipse(tp, 4.0, 4.0)
        if mp_cfg.get("lighthouse"):
            lp = self._to_s(LIGHTHOUSE_POS[0], LIGHTHOUSE_POS[1], r)
            p.setBrush(QColor("#f97066"))
            p.setPen(QPen(QColor("#fef08a"), 1.2))
            p.drawEllipse(lp, 5.0, 5.0)

        for h in self.hills:
            cp = self._to_s(h["x"], h["y"], r)
            p.setBrush(QColor(150, 130, 105, 85))
            p.setPen(QPen(QColor("#d6d3d1"), 1.0))
            p.drawEllipse(cp, h["r"] * sx, h["r"] * sy)
        for z in self.nfz_zones:
            cp = self._to_s(z["x"], z["y"], r)
            p.setBrush(QColor(225, 29, 72, 55))
            p.setPen(QPen(QColor("#f97066"), 1.4))
            p.drawEllipse(cp, z["r"] * sx, z["r"] * sy)
        for i, t in enumerate(self.targets):
            cp = self._to_s(t["x"], t["y"], r)
            p.setBrush(QColor("#fbbf24"))
            p.setPen(QPen(QColor("#0f172a"), 1.0))
            p.drawEllipse(cp, 6, 6)
            p.setPen(QColor("#fef08a"))
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            short_a = {"QUÉT CAMERA": "QUÉT", "QUAY 4K": "4K", "THẢ HÀNG": "HÀNG", "PHUN NƯỚC": "PHUN", "VƯỢT CỔNG": "CỔNG"}.get(t["action"], t["action"][:6])
            p.drawText(QRectF(cp.x() - 40, cp.y() + 8, 80, 14), Qt.AlignmentFlag.AlignCenter, f"T{i+1} {short_a}")
        hp = self._to_s(self.home[0], self.home[1], r)
        p.setBrush(QColor("#0f766e"))
        p.setPen(QPen(QColor("#7bf1e1"), 1.5))
        p.drawRect(QRectF(hp.x() - 6, hp.y() - 6, 12, 12))
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(hp.x() - 6, hp.y() - 6, 12, 12), Qt.AlignmentFlag.AlignCenter, "H")


class MissionBuilderDialog(QDialog):
    """GUI dialog to author, persist, delete, and fly custom missions."""

    def __init__(self, parent=None, on_launch=None, language: str = "vi"):
        super().__init__(parent)
        self.on_launch = on_launch
        self.lang = "en" if language == "en" else "vi"
        en = (self.lang == "en")
        self.saved = load_saved_custom_missions()
        self.setWindowTitle("CODE UAV TO PASS  /  Custom Mission Builder" if en else "CODE UAV TO PASS  /  Trình tạo nhiệm vụ tùy chỉnh")
        self.resize(900, 560)
        self.setStyleSheet(
            f"QDialog{{background:{THEME['bg_deep']};color:{THEME['text_primary']};}}"
            f"QListWidget{{background:{THEME['bg_well']};border:1px solid {THEME['border_subtle']};"
            f"border-radius:8px;padding:4px;color:{THEME['text_primary']};}}"
            f"QListWidget::item:selected{{background:{THEME['bg_elevated']};color:{THEME['cyan']};}}"
        )

        outer = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>Design New Mission</b>" if en else "<b>Thiết kế nhiệm vụ mới</b>"))
        form = QFormLayout()
        self.ed_name = QLineEdit("Custom Mission 1" if en else "Nhiệm vụ tùy chỉnh 1")
        form.addRow("Mission name:" if en else "Tên nhiệm vụ:", self.ed_name)

        self.cmb_map = QComboBox()
        from i18n import map_text
        for mid, mc in MAPS.items():
            mlbl, _, _ = map_text(self.lang, mid, (mc["label"], mc["badge"], mc["desc"]))
            self.cmb_map.addItem(mlbl, mid)
        form.addRow("Map / Biome:" if en else "Bản đồ:", self.cmb_map)

        self.cmb_tool = QComboBox()
        tools = (
            ("Add Target (CAMERA SCAN)", "target_scan"),
            ("Add Target (4K CINEMA)", "target_4k"),
            ("Add Target (CARGO DROP)", "target_cargo"),
            ("Add Target (FIRE SPRAY)", "target_fire"),
            ("Add Race Gate (GATE PASS)", "target_gate"),
            ("Add No-Fly Zone (NFZ)", "nfz"),
            ("Add Hill / Obstacle", "hill"),
            ("Set Home Takeoff Pad", "home"),
        ) if en else (
            ("Thêm Mục tiêu (QUÉT CAMERA)", "target_scan"),
            ("Thêm Mục tiêu (QUAY 4K)", "target_4k"),
            ("Thêm Mục tiêu (THẢ HÀNG)", "target_cargo"),
            ("Thêm Mục tiêu (PHUN NƯỚC)", "target_fire"),
            ("Thêm Cổng Đua (VƯỢT CỔNG)", "target_gate"),
            ("Thêm Vùng cấm NFZ", "nfz"),
            ("Thêm Đồi / Chướng ngại", "hill"),
            ("Đặt bãi cất cánh Home", "home"),
        )
        for lbl, code in tools:
            self.cmb_tool.addItem(lbl, code)
        form.addRow("Click tool:" if en else "Công cụ click:", self.cmb_tool)

        self.spin_alt = QDoubleSpinBox()
        self.spin_alt.setRange(8.0, 90.0)
        self.spin_alt.setValue(30.0)
        form.addRow("Altitude / Height (m):" if en else "Độ cao / Chiều cao (m):", self.spin_alt)

        self.spin_time = QDoubleSpinBox()
        self.spin_time.setRange(60.0, 900.0)
        self.spin_time.setValue(240.0)
        form.addRow("Time limit (s):" if en else "Giới hạn thời gian (s):", self.spin_time)

        self.spin_wind = QDoubleSpinBox()
        self.spin_wind.setRange(0.0, 12.0)
        self.spin_wind.setValue(2.5)
        form.addRow("Base wind (m/s):" if en else "Gió nền (m/s):", self.spin_wind)
        left.addLayout(form)

        left.addWidget(QLabel("Saved missions:" if en else "Nhiệm vụ đã lưu:"))
        self.lst_saved = QListWidget()
        self.lst_saved.addItems(list(self.saved.keys()))
        self.lst_saved.currentTextChanged.connect(self._load_selected)
        left.addWidget(self.lst_saved, 1)

        btn_row = QHBoxLayout()
        for lbl, fn in (
            ("Clear objects" if en else "Xóa vật thể", self._clear_canvas),
            ("Delete saved" if en else "Xóa đã lưu", self._delete_saved),
        ):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            btn_row.addWidget(b)
        left.addLayout(btn_row)
        outer.addLayout(left, 0)

        right = QVBoxLayout()
        right.addWidget(QLabel(
            "Click on the 600×450 m map to place targets, NFZs & hills:" if en
            else "Click trực tiếp trên bản đồ mét (600×450 m) để bố trí mục tiêu, NFZ & đồi:"
        ))
        self.canvas = _BuilderCanvas(self)
        self.canvas.set_map(self.cmb_map.currentData())
        self.cmb_map.currentIndexChanged.connect(lambda: self.canvas.set_map(self.cmb_map.currentData()))
        self.canvas.clicked.connect(self._on_canvas_click)
        right.addWidget(self.canvas, 1)

        foot = QHBoxLayout()
        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet(f"color:{THEME['cyan']};")
        self._refresh_info()
        foot.addWidget(self.lbl_info, 1)
        for lbl, fn in (
            ("Save mission" if en else "Lưu nhiệm vụ", self._save),
            ("Save && Fly now" if en else "Lưu && Bay ngay", self._save_and_fly),
            ("Close" if en else "Đóng", self.accept),
        ):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            foot.addWidget(b)
        right.addLayout(foot)
        outer.addLayout(right, 1)

    def _refresh_info(self):
        if self.lang == "en":
            self.lbl_info.setText(
                f"Targets: {len(self.canvas.targets)} • NFZ: {len(self.canvas.nfz_zones)} • Hills: {len(self.canvas.hills)}"
            )
        else:
            self.lbl_info.setText(
                f"Mục tiêu: {len(self.canvas.targets)} • NFZ: {len(self.canvas.nfz_zones)} • Đồi: {len(self.canvas.hills)}"
            )

    def _on_canvas_click(self, x, y):
        code = self.cmb_tool.currentData()
        alt = float(self.spin_alt.value())
        if code == "home":
            self.canvas.home = [x, y]
        elif code == "nfz":
            self.canvas.nfz_zones.append({"name": f"NFZ {len(self.canvas.nfz_zones)+1}", "x": x, "y": y, "r": 38.0})
        elif code == "hill":
            self.canvas.hills.append({"name": f"Vật cản {len(self.canvas.hills)+1} ({int(alt)}m)", "x": x, "y": y, "r": 30.0, "h": alt})
        else:
            act_map = {
                "target_scan": "QUÉT CAMERA",
                "target_4k": "QUAY 4K",
                "target_cargo": "THẢ HÀNG",
                "target_fire": "PHUN NƯỚC",
                "target_gate": "VƯỢT CỔNG",
            }
            act = act_map.get(code, "QUÉT CAMERA")
            self.canvas.targets.append({"name": f"Điểm {len(self.canvas.targets)+1}", "x": x, "y": y, "alt": alt, "action": act})
        self.canvas.update()
        self._refresh_info()

    def _clear_canvas(self):
        self.canvas.targets.clear()
        self.canvas.nfz_zones.clear()
        self.canvas.hills.clear()
        self.canvas.update()
        self._refresh_info()

    def _load_selected(self, name: str):
        spec = self.saved.get(name)
        if not spec:
            return
        self.ed_name.setText(name)
        self.canvas.home = list(spec.get("home", [65.0, 375.0]))
        self.canvas.targets = [dict(t) for t in spec.get("targets", [])]
        self.canvas.nfz_zones = [dict(z) for z in spec.get("nfz_zones", [])]
        self.canvas.hills = [dict(h) for h in spec.get("hills", [])]
        self.spin_time.setValue(float(spec.get("time_limit_s", 240.0)))
        idx = self.cmb_map.findData(spec.get("default_map", "urban_grid"))
        if idx >= 0:
            self.cmb_map.setCurrentIndex(idx)
        self.canvas.set_map(self.cmb_map.currentData())
        self._refresh_info()

    def _delete_saved(self):
        name = self.lst_saved.currentItem().text() if self.lst_saved.currentItem() else ""
        if not name or name not in self.saved:
            return
        del self.saved[name]
        MISSIONS.pop(name, None)
        save_custom_missions(self.saved)
        self.lst_saved.clear()
        self.lst_saved.addItems(list(self.saved.keys()))

    def _build_spec(self):
        en = (self.lang == "en")
        name = self.ed_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Missing Name" if en else "Thiếu tên", "Enter a mission name." if en else "Hãy nhập tên cho nhiệm vụ.")
            return None, None
        if not self.canvas.targets:
            QMessageBox.warning(self, "Missing Targets" if en else "Thiếu mục tiêu", "Click the map to place at least 1 target." if en else "Hãy click bản đồ để đặt ít nhất 1 mục tiêu.")
            return None, None
        acts = {t["action"] for t in self.canvas.targets}
        req_payload = (
            "sprayer" if "PHUN NƯỚC" in acts
            else ("cargo" if "THẢ HÀNG" in acts
                  else ("fpv_cam" if "VƯỢT CỔNG" in acts
                        else ("cinema_cam" if "QUAY 4K" in acts else "camera")))
        )
        wind = float(self.spin_wind.value())
        spec = {
            "id": f"custom_{abs(hash(name)) % 100000}",
            "default_map": self.cmb_map.currentData(),
            "required_payload": req_payload,
            "home": list(self.canvas.home),
            "geofence": [25.0, 25.0, 575.0, 425.0],
            "default_rtl_alt": 45.0,
            "time_limit_s": float(self.spin_time.value()),
            "default_wind": [wind, round(-wind * 0.4, 2)],
            "nfz_zones": list(self.canvas.nfz_zones),
            "hills": list(self.canvas.hills),
            "targets": list(self.canvas.targets),
            "brief": f"Nhiệm vụ tùy chỉnh trên {MAPS[self.cmb_map.currentData()]['label']} ({len(self.canvas.targets)} mục tiêu).",
        }
        clean = validate_mission_spec(spec)
        if clean is None:
            QMessageBox.warning(self, "Invalid Mission" if en else "Dữ liệu không hợp lệ", "Check mission parameters." if en else "Thông số nhiệm vụ không hợp lệ.")
            return None, None
        return name, clean

    def _save(self):
        en = (self.lang == "en")
        name, spec = self._build_spec()
        if not name:
            return None
        self.saved[name] = spec
        register_custom_mission(name, spec)
        save_custom_missions(self.saved)
        if not self.lst_saved.findItems(name, Qt.MatchFlag.MatchExactly):
            self.lst_saved.addItem(name)
        QMessageBox.information(
            self,
            "Saved" if en else "Đã lưu",
            f"Saved mission '{name}' to custom_missions.json." if en else f"Đã lưu nhiệm vụ '{name}' vào custom_missions.json.",
        )
        return name

    def _save_and_fly(self):
        name = self._save()
        if name and self.on_launch is not None:
            self.on_launch(name, self.cmb_map.currentData())
            self.accept()
