# -*- coding: utf-8 -*-
"""
compare_dialog.py — Side-by-side comparison of UAV builds & Blackbox flight logs.
Pure Python + PyQt6 QPainter. Zero web assets.
"""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from blackbox import list_saved_logs, load_log
from catalog import PRESET_BUILDS
from uav_core import validate_uav_build
from ui_theme import THEME


class _DualLogChart(QWidget):
    """Overlays altitude (m) and current (A) traces from 2 saved flight logs."""

    def __init__(self, parent=None, en: bool = False):
        super().__init__(parent)
        self._en = bool(en)
        self.setMinimumHeight(250)
        self.rec_a = []
        self.rec_b = []
        self.name_a = "Log A"
        self.name_b = "Log B"

    def set_logs(self, ra, na, rb, nb):
        self.rec_a, self.name_a = ra or [], na
        self.rec_b, self.name_b = rb or [], nb
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#0d1525"))
        if not self.rec_a and not self.rec_b:
            p.setPen(QColor("#94a3b8"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "Select 2 CSV log files to compare." if self._en else "Chọn 2 file nhật ký CSV để so sánh.")
            return
        max_t = max([1.0] + [r["time_s"] for r in self.rec_a] + [r["time_s"] for r in self.rec_b])
        max_z = max([10.0] + [r["alt_m"] for r in self.rec_a] + [r["alt_m"] for r in self.rec_b]) * 1.15
        pad_l, pad_t, pad_r, pad_b = 46, 30, 18, 28
        pw, ph = max(50, w - pad_l - pad_r), max(50, h - pad_t - pad_b)
        p.setPen(QPen(QColor("#24344d"), 1.0))
        for i in range(5):
            yy = pad_t + ph * (i / 4.0)
            p.drawLine(pad_l, int(yy), pad_l + pw, int(yy))
            val = max_z * (1.0 - i / 4.0)
            p.setPen(QColor("#94a3b8"))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QRectF(2, yy - 7, 40, 14), Qt.AlignmentFlag.AlignRight, f"{val:.0f}m")
            p.setPen(QPen(QColor("#24344d"), 1.0))

        for recs, col in ((self.rec_a, QColor("#38bdf8")), (self.rec_b, QColor("#fbbf24"))):
            if len(recs) < 2:
                continue
            p.setPen(QPen(col, 2.2))
            step = max(1, len(recs) // 1200)
            sampled = recs[::step]
            if sampled[-1] is not recs[-1]:
                sampled.append(recs[-1])
            prev = None
            for r in sampled:
                x = pad_l + (r["time_s"] / max_t) * pw
                y = pad_t + (1.0 - r["alt_m"] / max_z) * ph
                if prev is not None:
                    p.drawLine(prev[0], prev[1], x, y)
                prev = (x, y)

        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.setPen(QColor("#38bdf8"))
        p.drawText(pad_l, 18, f"━ A: {self.name_a[:34]}")
        p.setPen(QColor("#fbbf24"))
        p.drawText(pad_l + 290, 18, f"━ B: {self.name_b[:34]}")


class CompareDialog(QDialog):
    """Compares up to 4 UAV builds side-by-side AND overlays 2 saved Blackbox CSV flights."""

    def __init__(self, current_build: dict, log_dir: str, parent=None, on_apply_build=None, initial_tab: int = 0, language: str = "vi"):
        super().__init__(parent)
        self.current_build = dict(current_build)
        self.log_dir = log_dir
        self.on_apply_build = on_apply_build
        en = (language == "en") or (getattr(parent, "settings", {}).get("language") == "en")
        self._en = en
        self.setWindowTitle("CODE UAV TO PASS  /  Compare UAV Builds & Flight Logs" if en else "CODE UAV TO PASS  /  So sánh Cấu hình UAV & Lịch sử Bay")
        self.resize(920, 560)
        self.setStyleSheet(f"QDialog{{background:{THEME['bg_deep']};color:{THEME['text_primary']};}}")

        tabs = QTabWidget()
        QVBoxLayout(self).addWidget(tabs)

        # ---- Tab 1: UAV Configuration Matrix ----
        b_page = QWidget()
        bl = QVBoxLayout(b_page)
        from i18n import part_display
        lang_c = "en" if en else "vi"
        cur_lbl = "Active Build" if en else "Cấu hình đang lắp"
        choices = [(cur_lbl, self.current_build)] + [(part_display(lang_c, k), v) for k, v in PRESET_BUILDS.items()]
        self.choice_map = {k: v for k, v in choices}
        self.build_combos = []
        top_row = QHBoxLayout()
        for idx in range(4):
            cmb = QComboBox()
            for k in self.choice_map:
                cmb.addItem(k)
            cmb.setCurrentIndex(min(idx, len(choices) - 1))
            cmb.currentIndexChanged.connect(self._update_matrix)
            top_row.addWidget(cmb, 1)
            self.build_combos.append(cmb)
        bl.addLayout(top_row)

        self.tbl = QTableWidget(10, 5)
        self.tbl.setHorizontalHeaderLabels(["Metric" if en else "Chỉ số kỹ thuật", "Slot 1", "Slot 2", "Slot 3", "Slot 4"])
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        bl.addWidget(self.tbl, 1)

        apply_row = QHBoxLayout()
        for idx in range(4):
            btn = QPushButton(f"Apply Slot {idx + 1}" if en else f"Áp dụng Slot {idx + 1}")
            btn.clicked.connect(lambda _=False, i=idx: self._apply_slot(i))
            if self.on_apply_build is None:
                btn.setEnabled(False)
            apply_row.addWidget(btn)
        bl.addLayout(apply_row)
        tabs.addTab(b_page, "Compare UAV Builds" if en else "So sánh Cấu hình UAV")
        self._update_matrix()

        # ---- Tab 2: Dual Blackbox Flight Log Comparison ----
        f_page = QWidget()
        fl = QVBoxLayout(f_page)
        self.logs = list_saved_logs(log_dir)
        frow = QHBoxLayout()
        self.cmb_log_a = QComboBox()
        self.cmb_log_b = QComboBox()
        for path, lbl in self.logs:
            self.cmb_log_a.addItem(lbl, path)
            self.cmb_log_b.addItem(lbl, path)
        if len(self.logs) >= 2:
            self.cmb_log_b.setCurrentIndex(1)
        self.cmb_log_a.currentIndexChanged.connect(self._update_logs)
        self.cmb_log_b.currentIndexChanged.connect(self._update_logs)
        frow.addWidget(QLabel("Flight A:" if en else "Chuyến A:"))
        frow.addWidget(self.cmb_log_a, 1)
        frow.addWidget(QLabel("Flight B:" if en else "Chuyến B:"))
        frow.addWidget(self.cmb_log_b, 1)
        fl.addLayout(frow)

        self.dual_chart = _DualLogChart(en=en)
        fl.addWidget(self.dual_chart, 1)
        self.lbl_delta = QLabel("")
        self.lbl_delta.setStyleSheet(f"color:{THEME['cyan']};font-family:Consolas;font-size:11px;padding:6px;")
        fl.addWidget(self.lbl_delta)
        tabs.addTab(f_page, "Compare 2 Flights" if en else "So sánh 2 Chuyến bay")
        tabs.setCurrentIndex(max(0, min(1, initial_tab)))
        self._update_logs()

    def _update_matrix(self):
        from catalog import FRAMES
        en = getattr(self, "_en", False)
        def _red_txt(s, b):
            if FRAMES.get(b["frame"], {}).get("style") == "vtol":
                return "VTOL (Cruise only)" if en else "VTOL (chỉ bay bằng)"
            if s.get("twr_degraded", 0) >= 1.15:
                return "N-1 Safe" if en else "N-1 An toàn"
            return "No redundancy" if en else "Không dự phòng"
        rows = [
            ("AUW Mass (kg)" if en else "Khối lượng (kg)", lambda s, b: f"{s['total_mass_kg']:.2f}", False),
            ("Thrust / Weight (TWR)" if en else "TWR (Lực đẩy/TL)", lambda s, b: f"{s['twr']:.2f}x", True),
            ("Hover Throttle (%)" if en else "Ga lơ lửng (%)", lambda s, b: f"{s.get('hover_throttle_pct', 0):.0f}%", False),
            ("Hover Power (W)" if en else "Công suất Hover (W)", lambda s, b: f"{s.get('p_hover_w', 0):.0f} W", False),
            ("Est. Endurance" if en else "Thời lượng ước tính", lambda s, b: f"{s.get('flight_time_min', 0):.1f} {'min' if en else 'phút'}", True),
            ("Disk Loading (g/dm²)" if en else "Tải đĩa cánh (g/dm²)", lambda s, b: f"{s.get('disk_loading_g_dm2', 0):.0f}", False),
            ("Peak Current (A)" if en else "Dòng đỉnh (A)", lambda s, b: f"{s.get('i_peak_a', 0):.1f} A", False),
            ("Redundancy" if en else "Số trục / Redundancy", _red_txt, True),
            ("Propeller" if en else "Cánh quạt", lambda s, b: b["prop"].split("(")[0].strip(), None),
            ("Flight Readiness" if en else "Khả năng bay", lambda s, b: ("Ready" if en else "Sẵn sàng") if s["can_fly"] else ("FAIL" if en else "KHÔNG ĐẠT"), True),
        ]
        sizes = []
        for idx, cmb in enumerate(self.build_combos):
            nm = cmb.currentText()
            b = self.choice_map[nm]
            s = validate_uav_build(b["frame"], b["motor"], b["prop"], b["battery"], b["payload"])
            sizes.append((s, b))
            self.tbl.setHorizontalHeaderItem(idx + 1, self._hdr_item(f"{nm.split(':')[0][:18]}"))

        for r_i, (label, fn, _hi) in enumerate(rows):
            it0 = QTableWidgetItem(label)
            it0.setForeground(QColor("#cbd5e1"))
            self.tbl.setItem(r_i, 0, it0)
            for c_i, (s, b) in enumerate(sizes):
                txt = fn(s, b)
                it = QTableWidgetItem(txt)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if "KHÔNG ĐẠT" in txt or "FAIL" in txt:
                    it.setForeground(QColor("#f97066"))
                elif "VTOL" in txt:
                    it.setForeground(QColor("#fbbf24"))
                elif "Sẵn sàng" in txt or "An toàn" in txt or "Ready" in txt or "Safe" in txt:
                    it.setForeground(QColor("#34d399"))
                self.tbl.setItem(r_i, c_i + 1, it)

    def _hdr_item(self, text):
        from PyQt6.QtWidgets import QTableWidgetItem
        return QTableWidgetItem(text)

    def _apply_slot(self, idx: int):
        if self.on_apply_build is not None:
            nm = self.build_combos[idx].currentText()
            self.on_apply_build(dict(self.choice_map[nm]))
            self.accept()

    def _update_logs(self):
        pa = self.cmb_log_a.currentData()
        pb = self.cmb_log_b.currentData()
        en = getattr(self, "_en", False)
        if not pa and not pb:
            self.dual_chart.set_logs([], "A", [], "B")
            self.lbl_delta.setText(
                "No saved CSV flight logs in blackbox_logs/." if en else "Chưa có file lịch sử CSV nào trong blackbox_logs/."
            )
            return
        try:
            ra, _ca = load_log(pa) if pa else ([], {})
            rb, _cb = load_log(pb) if pb else ([], {})
        except (ValueError,TypeError,OSError,KeyError) as exc:
            self.dual_chart.set_logs([],"",[],"")
            self.lbl_delta.setText(f"{'Log read error' if en else 'Lỗi đọc bản ghi'} • {exc}")
            return
        self.dual_chart.set_logs(ra, self.cmb_log_a.currentText(), rb, self.cmb_log_b.currentText())

        def _sum(recs):
            if not recs:
                return 0.0, 0.0, 0.0
            dur = recs[-1]["time_s"]
            max_z = max(r["alt_m"] for r in recs)
            peak_i = max(r["current_a"] for r in recs)
            return dur, max_z, peak_i

        da, za, ia = _sum(ra)
        db, zb, ib = _sum(rb)
        self.lbl_delta.setText(
            f"A: {da:.1f}s | z_max={za:.1f}m | I_peak={ia:.1f}A   •   "
            f"B: {db:.1f}s | z_max={zb:.1f}m | I_peak={ib:.1f}A   •   "
            f"Δt={da - db:+.1f}s | Δz={za - zb:+.1f}m"
        )
