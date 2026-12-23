# -*- coding: utf-8 -*-
"""
settings_dialog.py — Hộp thoại Cài đặt chuẩn game cho CODE UAV TO PASS.
Lưu trữ cục bộ 100% offline tại user_settings.json (không gửi dữ liệu ra ngoài).
4 nhóm: Chung & Hiển thị • Âm thanh • Tài khoản & Riêng tư • Điều khoản & Thông tin.
"""

import json
import logging
import os

_log = logging.getLogger(__name__)
from PyQt6.QtCore import Qt, QSize, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from catalog import resolve_auto_sky_idx
from ui_theme import THEME, make_icon

DEFAULT_SETTINGS = {
    "sky_mode": "auto",        # auto | random | sunset | day | night
    "brightness_pct": 100,     # 70 .. 130
    "language": "vi",          # vi | en
    "sound_enabled": True,
    "volume_pct": 80,          # 0 .. 100
    "rotor_audio_enabled": True,
    "sensor_noise_enabled": True,
    "closed_loop_sensors": False,
    "gamepad_enabled": True,
    "sitl_enabled": False,
    "pilot_name": "Phi công UAV",
    "save_local_logs": True,
}

SETTINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_settings.json")

_SKY_CHOICES = [
    ("auto", "Tự động (theo giờ máy)", "Auto (PC Clock)"),
    ("random", "Ngẫu nhiên khi mở/đổi", "Random Sky"),
    ("sunset", "Hoàng hôn Đảo Mây", "Sunset Canyon"),
    ("day", "Bình minh Mộng Mơ", "Dawn Horizon"),
    ("night", "Đêm Đom Đóm", "Firefly Night"),
]

_LABELS = {
    "vi": {
        "title": "Cài đặt — CODE UAV TO PASS",
        "nav": ["Chung & Hiển thị", "Âm thanh", "Điều khiển & Mô phỏng", "Tài khoản & Riêng tư", "Điều khoản & Thông tin"],
        "sky_lbl": "Bầu trời (tách riêng khỏi Thời tiết)",
        "sky_hint": "Mặc định tự động theo giờ máy: 05–11h Bình minh • 12–17h Hoàng hôn • 18–04h Đêm.",
        "bright_lbl": "Độ sáng màn hình",
        "lang_lbl": "Ngôn ngữ giao diện",
        "full_btn": "Bật / Tắt Toàn màn hình [F11]",
        "snd_chk": "Bật âm thanh hiệu ứng (Kalimba & Foley)",
        "vol_lbl": "Âm lượng chính",
        "test_snd": "Nghe thử âm thanh",
        "pilot_lbl": "Tên phi công cục bộ",
        "logs_chk": "Lưu nhật ký chuyến bay cục bộ (Blackbox CSV)",
        "priv_note": (
            "100% Offline & Riêng tư: Mọi cài đặt, tên phi công và file Blackbox CSV chỉ lưu trực tiếp "
            "trên máy tính của bạn (user_settings.json & thư mục blackbox_logs). "
            "Ứng dụng không thu thập hay gửi dữ liệu lên máy chủ ngoài."
        ),
        "clear_btn": "Xóa dữ liệu cục bộ",
        "clear_confirm": "Bạn có chắc muốn xóa toàn bộ nhật ký Blackbox (.csv/.json/.pdf/.md) và đặt lại cài đặt về mặc định không?",
        "clear_ok": "Đã xóa các bản ghi cục bộ và đưa cài đặt về mặc định.",
        "terms_title": "Điều khoản sử dụng & Thông tin đồ án",
        "terms_body": (
            "<b>1. Mục đích học tập:</b> CODE UAV TO PASS là mô phỏng phát triển & điều khiển Drone/UAV phục vụ "
            "đồ án cuối kì bằng Python thuần (PyQt6 + OpenGL + QPainter + NumPy).<br><br>"
            "<b>2. An toàn bay thực tế:</b> Thông số TWR, dòng xả LiPo, góc nghiêng gió và mưa bão chỉ mang tính "
            "mô phỏng giáo dục, không thay thế kiểm định khí động học hoặc quy định bay ngoài thực địa.<br><br>"
            "<b>3. Dữ liệu cá nhân:</b> Tên phi công và cài đặt lưu cục bộ; bạn có thể xóa bất cứ lúc nào tại mục "
            "<i>Tài khoản &amp; Riêng tư</i>.<br><br>"
            "<b>4. Khả năng mở rộng tương lai (không ép cài nặng):</b><br>"
            "• <code>uav_link.py</code> đóng gói bản tin kiểu MAVLink, dễ thay lõi bằng <i>pymavlink/MAVSDK</i>.<br>"
            "• <code>matlab_tools/analyze_blackbox.m</code> đọc trực tiếp CSV 24 cột + metadata JSON trên MATLAB Online / Desktop.<br>"
            "• Đã tạm bỏ WSL2 + Gazebo + PX4 cục bộ do máy hiện tại có 15.7 GB RAM (dưới ngưỡng 32 GB khuyến nghị)."
        ),
        "reset_btn": "Khôi phục mặc định",
        "close_btn": "Hoàn tất",
    },
    "en": {
        "title": "Settings — CODE UAV TO PASS",
        "nav": ["General & Display", "Audio", "Controls & Sim", "Account & Privacy", "Terms & Info"],
        "sky_lbl": "Sky Preset (separate from Weather)",
        "sky_hint": "Defaults to PC clock: 05–11 Dawn • 12–17 Sunset • 18–04 Firefly Night.",
        "bright_lbl": "Display Brightness",
        "lang_lbl": "Interface Language",
        "full_btn": "Toggle Fullscreen [F11]",
        "snd_chk": "Enable Kalimba & Foley Audio",
        "vol_lbl": "Master Volume",
        "test_snd": "Test Sound",
        "pilot_lbl": "Local Pilot Name",
        "logs_chk": "Save local flight logs (Blackbox CSV)",
        "priv_note": (
            "100% Offline & Private: All settings, pilot name, and Blackbox CSV logs are stored locally "
            "on your PC (user_settings.json & blackbox_logs). No telemetry is ever sent online."
        ),
        "clear_btn": "Clear Local Data",
        "clear_confirm": "Delete all local Blackbox logs (.csv/.json/.pdf/.md) and restore default settings?",
        "clear_ok": "Cleared local logs and restored default settings.",
        "terms_title": "Terms of Use & Project Info",
        "terms_body": (
            "<b>1. Educational Purpose:</b> CODE UAV TO PASS is a pure Python UAV/Drone engineering & flight simulator "
            "(PyQt6 + OpenGL + QPainter + NumPy).<br><br>"
            "<b>2. Real-World Safety:</b> Physics for TWR, LiPo voltage sag, wind, rain, and tornado vortex are "
            "for educational simulation and do not replace certified flight testing or local regulations.<br><br>"
            "<b>3. Local Privacy:</b> Your pilot name and preferences stay on disk and can be wiped anytime in "
            "<i>Account &amp; Privacy</i>.<br><br>"
            "<b>4. Lightweight Extension Hooks:</b><br>"
            "• <code>uav_link.py</code> isolates MAVLink-style commands/telemetry for future PX4/MAVSDK bridges.<br>"
            "• <code>matlab_tools/analyze_blackbox.m</code> plots the 24-column CSV + JSON log in MATLAB Online / Desktop."
        ),
        "reset_btn": "Reset Defaults",
        "close_btn": "Done",
    },
}


def load_settings(path: str = SETTINGS_PATH) -> dict:
    data = dict(DEFAULT_SETTINGS)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in DEFAULT_SETTINGS:
                        data[k] = v
        except Exception as err:
            _log.debug("load_settings fallback: %s", err)
    data["brightness_pct"] = max(70, min(130, int(data.get("brightness_pct", 100))))
    data["volume_pct"] = max(0, min(100, int(data.get("volume_pct", 80))))
    if data.get("sky_mode") not in ("auto", "random", "sunset", "day", "night"):
        data["sky_mode"] = "auto"
    if data.get("language") not in ("vi", "en"):
        data["language"] = "vi"
    data["sound_enabled"] = bool(data.get("sound_enabled", True))
    data["rotor_audio_enabled"] = bool(data.get("rotor_audio_enabled", True))
    data["sensor_noise_enabled"] = bool(data.get("sensor_noise_enabled", True))
    data["closed_loop_sensors"] = bool(data.get("closed_loop_sensors", False))
    data["gamepad_enabled"] = bool(data.get("gamepad_enabled", True))
    data["sitl_enabled"] = bool(data.get("sitl_enabled", False))
    data["save_local_logs"] = bool(data.get("save_local_logs", True))
    data["pilot_name"] = str(data.get("pilot_name", DEFAULT_SETTINGS["pilot_name"])).strip() or DEFAULT_SETTINGS["pilot_name"]
    return data


def save_settings(settings: dict, path: str = SETTINGS_PATH):
    try:
        from PyQt6.QtCore import QSaveFile, QIODevice
        raw = json.dumps(settings, ensure_ascii=False, indent=2).encode("utf-8")
        f = QSaveFile(path)
        if f.open(QIODevice.OpenModeFlag.WriteOnly) and f.write(raw) == len(raw):
            f.commit()
    except Exception as err:
        _log.debug("save_settings failed: %s", err)


class SettingsDialog(QDialog):
    """Hộp thoại Cài đặt 4 mục (thêm mục Tạm dừng / Chuyến bay lên đầu khi mở trong lúc bay)."""

    settingsChanged = pyqtSignal(dict)
    fullscreenRequested = pyqtSignal()
    testSoundRequested = pyqtSignal()
    clearDataRequested = pyqtSignal()
    resumeRequested = pyqtSignal()
    stopToBlackboxRequested = pyqtSignal()
    restartRequested = pyqtSignal()
    homeRequested = pyqtSignal()

    def __init__(self, current_settings: dict, parent=None, flight_pause_mode: bool = False, flight_summary: str = ""):
        super().__init__(parent)
        self.data = dict(DEFAULT_SETTINGS)
        self.data.update(current_settings or {})
        self.flight_pause_mode = bool(flight_pause_mode)
        self.flight_summary = flight_summary
        self._loading = True

        self.setModal(True)
        self.resize(760, 500)
        self.setMinimumSize(640, 440)
        self.setStyleSheet(
            f"QDialog{{background:{THEME['bg_deep']};color:{THEME['text_primary']};}}"
            f"QListWidget{{background:{THEME['bg_well']};border:1px solid {THEME['border_subtle']};"
            f"border-radius:10px;padding:6px;outline:none;}}"
            f"QListWidget::item{{padding:10px 10px;border-radius:7px;color:{THEME['text_secondary']};"
            f"font-weight:600;margin-bottom:3px;}}"
            f"QListWidget::item:selected{{background:{THEME['bg_elevated']};color:{THEME['cyan']};"
            f"border:1px solid {THEME['cyan']};}}"
            f"QListWidget::item:hover{{background:#242842;color:{THEME['text_primary']};}}"
            f"QLineEdit{{background:{THEME['bg_elevated']};border:1px solid {THEME['border_mid']};"
            f"border-radius:8px;padding:7px 10px;color:{THEME['text_primary']};font-size:13px;}}"
            f"QLineEdit:focus{{border-color:{THEME['cyan']};}}"
            f"QSlider::groove:horizontal{{height:6px;background:{THEME['bg_elevated']};border-radius:3px;}}"
            f"QSlider::sub-page:horizontal{{background:{THEME['cyan']};border-radius:3px;}}"
            f"QSlider::handle:horizontal{{width:16px;height:16px;margin:-5px 0;border-radius:8px;"
            f"background:#fdf6e3;border:2px solid {THEME['cyan']};}}"
        )

        self._build_ui()
        self._sync_controls_from_data()
        self._apply_lang()
        self._loading = False

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 14)
        outer.setSpacing(12)

        body = QHBoxLayout()
        body.setSpacing(12)

        # Left category sidebar (thêm mục Dừng / Tiếp tục lên ĐẦU nếu đang bay)
        self.nav_list = QListWidget()
        self.nav_list.setFixedWidth(220)
        self.nav_list.setIconSize(QSize(15, 15))
        if self.flight_pause_mode:
            it_p = QListWidgetItem("")
            it_p.setIcon(make_icon("pause", THEME["amber"], 15))
            self.nav_list.addItem(it_p)
        for icon_name in ("sunset", "sound_on", "compass", "user", "info"):
            it = QListWidgetItem("")
            it.setIcon(make_icon(icon_name, THEME["cyan"], 15))
            self.nav_list.addItem(it)
        self.nav_list.currentRowChanged.connect(lambda i: self.pages.setCurrentIndex(max(0, i)))
        body.addWidget(self.nav_list)

        # Right content card
        card = QFrame()
        card.setObjectName("Panel")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(18, 16, 18, 16)
        self.pages = QStackedWidget()
        cv.addWidget(self.pages)
        body.addWidget(card, 1)
        outer.addLayout(body, 1)

        # Optional Page -1 (index 0 when flight_pause_mode=True): Dừng / Tiếp tục chuyến bay
        if self.flight_pause_mode:
            pp = QWidget()
            lp = QVBoxLayout(pp)
            lp.setSpacing(12)
            self.lbl_pause_title = QLabel("Chuyến bay đang tạm dừng")
            self.lbl_pause_title.setStyleSheet(f"color:{THEME['amber']};font-size:18px;font-weight:800;")
            lp.addWidget(self.lbl_pause_title)
            self.lbl_pause_sub = QLabel(self.flight_summary or "Chọn Tiếp tục để bay tiếp hoặc Dừng để chuyển thẳng sang Hộp đen phân tích.")
            self.lbl_pause_sub.setWordWrap(True)
            self.lbl_pause_sub.setStyleSheet(
                f"background:{THEME['bg_well']};border:1px solid {THEME['border_subtle']};"
                f"border-left:3px solid {THEME['amber']};border-radius:9px;"
                f"padding:10px 12px;color:{THEME['text_secondary']};font-size:12px;"
            )
            lp.addWidget(self.lbl_pause_sub)

            self.btn_resume_fl = QPushButton("Tiếp tục bay")
            self.btn_resume_fl.setObjectName("PrimaryCTA")
            self.btn_resume_fl.setMinimumHeight(42)
            self.btn_resume_fl.setIcon(make_icon("play", "#0f172a", 15))
            self.btn_resume_fl.clicked.connect(lambda: (self.resumeRequested.emit(), self.accept()))
            lp.addWidget(self.btn_resume_fl)

            self.btn_stop_bb = QPushButton("Dừng && Mở Hộp đen")
            self.btn_stop_bb.setMinimumHeight(40)
            self.btn_stop_bb.setStyleSheet(
                "QPushButton{background:#fbbf24;border:1px solid #fef08a;border-radius:10px;"
                "color:#0f172a;font-size:13px;font-weight:700;padding:8px 14px;}"
                "QPushButton:hover{background:#fcd34d;}"
            )
            self.btn_stop_bb.setIcon(make_icon("blackbox", "#0f172a", 15))
            self.btn_stop_bb.clicked.connect(lambda: (self.stopToBlackboxRequested.emit(), self.accept()))
            lp.addWidget(self.btn_stop_bb)

            row_extra = QHBoxLayout()
            row_extra.setSpacing(10)
            self.btn_restart_fl = QPushButton("Bay lại từ đầu")
            self.btn_restart_fl.setIcon(make_icon("reset", THEME["cyan"], 14))
            self.btn_restart_fl.clicked.connect(lambda: (self.restartRequested.emit(), self.accept()))
            self.btn_home_fl = QPushButton("Về trang chủ")
            self.btn_home_fl.setIcon(make_icon("back", THEME["text_secondary"], 14))
            self.btn_home_fl.clicked.connect(lambda: (self.homeRequested.emit(), self.accept()))
            row_extra.addWidget(self.btn_restart_fl)
            row_extra.addWidget(self.btn_home_fl)
            lp.addLayout(row_extra)
            lp.addStretch(1)
            self.pages.addWidget(pp)

        # Page 0: General & Display
        p0 = QWidget()
        l0 = QVBoxLayout(p0)
        l0.setSpacing(11)
        self.lbl_sky = QLabel()
        self.lbl_sky.setStyleSheet(f"color:{THEME['text_primary']};font-weight:700;")
        l0.addWidget(self.lbl_sky)
        self.cmb_sky = QComboBox()
        for code, vi_lbl, _ in _SKY_CHOICES:
            self.cmb_sky.addItem(vi_lbl, code)
        self.cmb_sky.currentIndexChanged.connect(self._on_changed)
        l0.addWidget(self.cmb_sky)
        self.lbl_sky_hint = QLabel()
        self.lbl_sky_hint.setWordWrap(True)
        self.lbl_sky_hint.setStyleSheet(f"color:{THEME['text_muted']};font-size:11px;")
        l0.addWidget(self.lbl_sky_hint)

        bright_hdr = QHBoxLayout()
        self.lbl_bright = QLabel()
        self.lbl_bright.setStyleSheet(f"color:{THEME['text_primary']};font-weight:700;")
        self.lbl_bright_val = QLabel("100%")
        self.lbl_bright_val.setStyleSheet(f"color:{THEME['cyan']};font-family:Consolas;font-weight:700;")
        bright_hdr.addWidget(self.lbl_bright)
        bright_hdr.addStretch(1)
        bright_hdr.addWidget(self.lbl_bright_val)
        l0.addLayout(bright_hdr)
        self.sld_bright = QSlider(Qt.Orientation.Horizontal)
        self.sld_bright.setRange(70, 130)
        self.sld_bright.valueChanged.connect(self._on_changed)
        l0.addWidget(self.sld_bright)

        self.lbl_lang = QLabel()
        self.lbl_lang.setStyleSheet(f"color:{THEME['text_primary']};font-weight:700;")
        l0.addWidget(self.lbl_lang)
        self.cmb_lang = QComboBox()
        self.cmb_lang.addItem("Tiếng Việt", "vi")
        self.cmb_lang.addItem("English", "en")
        self.cmb_lang.currentIndexChanged.connect(self._on_changed)
        l0.addWidget(self.cmb_lang)

        self.btn_full = QPushButton()
        self.btn_full.setIcon(make_icon("fullscreen", THEME["cyan"], 14))
        self.btn_full.clicked.connect(self.fullscreenRequested.emit)
        l0.addWidget(self.btn_full)
        l0.addStretch(1)
        self.pages.addWidget(p0)

        # Page 1: Audio
        p1 = QWidget()
        l1 = QVBoxLayout(p1)
        l1.setSpacing(14)
        self.chk_snd = QCheckBox()
        self.chk_snd.toggled.connect(self._on_changed)
        l1.addWidget(self.chk_snd)

        vol_hdr = QHBoxLayout()
        self.lbl_vol = QLabel()
        self.lbl_vol.setStyleSheet(f"color:{THEME['text_primary']};font-weight:700;")
        self.lbl_vol_val = QLabel("80%")
        self.lbl_vol_val.setStyleSheet(f"color:{THEME['cyan']};font-family:Consolas;font-weight:700;")
        vol_hdr.addWidget(self.lbl_vol)
        vol_hdr.addStretch(1)
        vol_hdr.addWidget(self.lbl_vol_val)
        l1.addLayout(vol_hdr)
        self.sld_vol = QSlider(Qt.Orientation.Horizontal)
        self.sld_vol.setRange(0, 100)
        self.sld_vol.valueChanged.connect(self._on_changed)
        l1.addWidget(self.sld_vol)

        self.btn_test_snd = QPushButton()
        self.btn_test_snd.setIcon(make_icon("sound_on", THEME["cyan"], 14))
        self.btn_test_snd.clicked.connect(self.testSoundRequested.emit)
        l1.addWidget(self.btn_test_snd)
        self.chk_rotor_snd = QCheckBox()
        self.chk_rotor_snd.toggled.connect(self._on_changed)
        l1.addWidget(self.chk_rotor_snd)
        l1.addStretch(1)
        self.pages.addWidget(p1)

        # Page 1b: Controls & Simulation (dedicated tab — separated cleanly from Audio!)
        p_sim = QWidget()
        l_sim = QVBoxLayout(p_sim)
        l_sim.setSpacing(12)
        self.lbl_sim_hdr = QLabel()
        self.lbl_sim_hdr.setStyleSheet(f"color:{THEME['cyan']};font-size:14px;font-weight:700;")
        l_sim.addWidget(self.lbl_sim_hdr)
        self.chk_sensor_noise = QCheckBox()
        self.chk_sensor_noise.toggled.connect(self._on_changed)
        l_sim.addWidget(self.chk_sensor_noise)
        self.chk_closed_loop = QCheckBox()
        self.chk_closed_loop.toggled.connect(self._on_changed)
        l_sim.addWidget(self.chk_closed_loop)
        self.chk_gamepad = QCheckBox()
        self.chk_gamepad.toggled.connect(self._on_changed)
        l_sim.addWidget(self.chk_gamepad)
        self.chk_sitl = QCheckBox()
        self.chk_sitl.toggled.connect(self._on_changed)
        l_sim.addWidget(self.chk_sitl)
        self.lbl_sim_note = QLabel()
        self.lbl_sim_note.setWordWrap(True)
        self.lbl_sim_note.setStyleSheet(
            f"background:{THEME['bg_well']};border:1px solid {THEME['border_subtle']};"
            f"border-left:3px solid {THEME['cyan']};border-radius:9px;"
            f"padding:10px 12px;color:{THEME['text_secondary']};font-size:11px;"
        )
        l_sim.addWidget(self.lbl_sim_note)
        l_sim.addStretch(1)
        self.pages.addWidget(p_sim)

        # Page 2: Account & Privacy
        p2 = QWidget()
        l2 = QVBoxLayout(p2)
        l2.setSpacing(12)
        self.lbl_pilot = QLabel()
        self.lbl_pilot.setStyleSheet(f"color:{THEME['text_primary']};font-weight:700;")
        l2.addWidget(self.lbl_pilot)
        self.txt_pilot = QLineEdit()
        self.txt_pilot.setMaxLength(32)
        self.txt_pilot.textChanged.connect(self._on_changed)
        l2.addWidget(self.txt_pilot)

        self.chk_logs = QCheckBox()
        self.chk_logs.toggled.connect(self._on_changed)
        l2.addWidget(self.chk_logs)

        self.lbl_priv = QLabel()
        self.lbl_priv.setWordWrap(True)
        self.lbl_priv.setStyleSheet(
            f"background:{THEME['bg_well']};border:1px solid {THEME['border_subtle']};"
            f"border-left:3px solid {THEME['emerald']};border-radius:9px;"
            f"padding:11px 12px;color:{THEME['text_secondary']};font-size:12px;"
        )
        l2.addWidget(self.lbl_priv)

        self.btn_clear = QPushButton()
        self.btn_clear.setObjectName("DangerBtn")
        self.btn_clear.clicked.connect(self._on_clear_local)
        l2.addWidget(self.btn_clear)
        l2.addStretch(1)
        self.pages.addWidget(p2)

        # Page 3: Terms & Info
        p3 = QWidget()
        l3 = QVBoxLayout(p3)
        l3.setSpacing(10)
        self.lbl_terms_title = QLabel()
        self.lbl_terms_title.setStyleSheet(f"color:{THEME['cyan']};font-size:15px;font-weight:700;")
        l3.addWidget(self.lbl_terms_title)
        self.lbl_terms_body = QLabel()
        self.lbl_terms_body.setWordWrap(True)
        self.lbl_terms_body.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_terms_body.setStyleSheet(
            f"background:{THEME['bg_well']};border:1px solid {THEME['border_subtle']};"
            f"border-radius:10px;padding:12px;color:{THEME['text_secondary']};font-size:12px;line-height:135%;"
        )
        l3.addWidget(self.lbl_terms_body, 1)
        self.pages.addWidget(p3)

        self.nav_list.setCurrentRow(0)

        # Footer buttons
        foot = QHBoxLayout()
        self.btn_reset = QPushButton()
        self.btn_reset.clicked.connect(self._on_reset_defaults)
        self.btn_close = QPushButton()
        self.btn_close.setObjectName("PrimaryCTA")
        self.btn_close.setMinimumWidth(130)
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_reset)
        foot.addStretch(1)
        foot.addWidget(self.btn_close)
        outer.addLayout(foot)

    def _sync_controls_from_data(self):
        self._loading = True
        idx_sky = self.cmb_sky.findData(self.data["sky_mode"])
        self.cmb_sky.setCurrentIndex(max(0, idx_sky))
        self.sld_bright.setValue(int(self.data["brightness_pct"]))
        self.lbl_bright_val.setText(f"{int(self.data['brightness_pct'])}%")
        idx_lang = self.cmb_lang.findData(self.data["language"])
        self.cmb_lang.setCurrentIndex(max(0, idx_lang))
        self.chk_snd.setChecked(bool(self.data["sound_enabled"]))
        self.chk_rotor_snd.setChecked(bool(self.data.get("rotor_audio_enabled", True)))
        self.chk_sensor_noise.setChecked(bool(self.data.get("sensor_noise_enabled", True)))
        self.chk_closed_loop.setChecked(bool(self.data.get("closed_loop_sensors", False)))
        self.chk_gamepad.setChecked(bool(self.data.get("gamepad_enabled", True)))
        self.chk_sitl.setChecked(bool(self.data.get("sitl_enabled", False)))
        self.sld_vol.setValue(int(self.data["volume_pct"]))
        self.lbl_vol_val.setText(f"{int(self.data['volume_pct'])}%")
        self.sld_vol.setEnabled(bool(self.data["sound_enabled"]))
        self.txt_pilot.setText(str(self.data["pilot_name"]))
        self.chk_logs.setChecked(bool(self.data["save_local_logs"]))
        self._loading = False

    def _apply_lang(self):
        lang = self.data.get("language", "vi")
        t = _LABELS.get(lang, _LABELS["vi"])
        self.setWindowTitle(t["title"])
        offset = 1 if self.flight_pause_mode else 0
        if self.flight_pause_mode:
            self.nav_list.item(0).setText("Flight / Pause" if lang == "en" else "Dừng / Tiếp tục")
            self.lbl_pause_title.setText("Flight Paused" if lang == "en" else "Chuyến bay đang tạm dừng")
            self.btn_resume_fl.setText("Resume Flight" if lang == "en" else "Tiếp tục bay")
            self.btn_stop_bb.setText("Stop && Open Blackbox" if lang == "en" else "Dừng && Mở Hộp đen")
            self.btn_restart_fl.setText("Restart Flight" if lang == "en" else "Bay lại từ đầu")
            self.btn_home_fl.setText("Main Menu" if lang == "en" else "Về trang chủ")
        for i, name in enumerate(t["nav"]):
            self.nav_list.item(i + offset).setText(name)
        sky_code = self.cmb_sky.currentData()
        self.cmb_sky.blockSignals(True)
        for i, (_, vi_lbl, en_lbl) in enumerate(_SKY_CHOICES):
            self.cmb_sky.setItemText(i, vi_lbl if lang == "vi" else en_lbl)
        self.cmb_sky.setCurrentIndex(max(0, self.cmb_sky.findData(sky_code)))
        self.cmb_sky.blockSignals(False)

        auto_names_vi = {0: "Hoàng hôn", 1: "Bình minh", 2: "Đêm đom đóm"}
        auto_names_en = {0: "Sunset", 1: "Dawn", 2: "Night"}
        now_sky = (auto_names_vi if lang == "vi" else auto_names_en)[resolve_auto_sky_idx()]
        self.lbl_sky.setText(t["sky_lbl"])
        self.lbl_sky_hint.setText(f"{t['sky_hint']} ({'Hiện tại' if lang == 'vi' else 'Now'}: {now_sky})")
        self.lbl_bright.setText(t["bright_lbl"])
        self.lbl_lang.setText(t["lang_lbl"])
        self.btn_full.setText(t["full_btn"])
        self.chk_snd.setText(t["snd_chk"])
        self.lbl_vol.setText(t["vol_lbl"])
        self.btn_test_snd.setText(t["test_snd"])
        en_s = (lang == "en")
        self.chk_rotor_snd.setText("Dynamic brushless rotor sound" if en_s else "Âm thanh động cơ cánh quạt động theo ga")
        self.lbl_sim_hdr.setText("Controls, Sensors & SITL" if en_s else "Điều khiển, Cảm biến & Cầu nối SITL")
        self.chk_sensor_noise.setText("Realistic sensor noise (IMU / Baro / GPS)" if en_s else "Nhiễu cảm biến thực tế (IMU / Baro / GPS / Mag)")
        self.chk_closed_loop.setText("Closed-loop sensor filter in PID (Complementary Filter)" if en_s else "Dùng cảm biến có nhiễu trong vòng kín PID (Complementary Filter)")
        self.chk_gamepad.setText("Gamepad / RC controller (XInput Mode 2)" if en_s else "Hỗ trợ tay cầm điều khiển (XInput Mode 2)")
        self.chk_sitl.setText("SITL / MAVLink v1+v2 UDP bridge (127.0.0.1:14550/14551)" if en_s else "Cầu nối SITL / MAVLink v1+v2 UDP (127.0.0.1:14550/14551)")
        self.lbl_sim_note.setText(
            "SITL transmits MAVLink v1 binary frames on UDP 14550, JSON telemetry on 14552, and accepts MAVLink v1/v2 binary & JSON commands on 14551."
            if en_s else
            "SITL phát gói MAVLink v1 nhị phân ra UDP 14550, JSON telemetry ra 14552, và nhận đồng thời lệnh nhị phân MAVLink v1/v2 lẫn JSON trên cổng 14551."
        )
        self.lbl_pilot.setText(t["pilot_lbl"])
        self.chk_logs.setText(t["logs_chk"])
        self.lbl_priv.setText(t["priv_note"])
        self.btn_clear.setText(t["clear_btn"])
        self.lbl_terms_title.setText(t["terms_title"])
        self.lbl_terms_body.setText(t["terms_body"])
        self.btn_reset.setText(t["reset_btn"])
        self.btn_close.setText(t["close_btn"])

    def _on_changed(self):
        if self._loading:
            return
        self.data["sky_mode"] = self.cmb_sky.currentData() or "auto"
        self.data["brightness_pct"] = int(self.sld_bright.value())
        self.lbl_bright_val.setText(f"{self.data['brightness_pct']}%")
        new_lang = self.cmb_lang.currentData() or "vi"
        lang_changed = (new_lang != self.data.get("language"))
        self.data["language"] = new_lang
        self.data["sound_enabled"] = bool(self.chk_snd.isChecked())
        self.data["rotor_audio_enabled"] = bool(self.chk_rotor_snd.isChecked())
        self.data["sensor_noise_enabled"] = bool(self.chk_sensor_noise.isChecked())
        self.data["closed_loop_sensors"] = bool(self.chk_closed_loop.isChecked())
        self.data["gamepad_enabled"] = bool(self.chk_gamepad.isChecked())
        self.data["sitl_enabled"] = bool(self.chk_sitl.isChecked())
        self.data["volume_pct"] = int(self.sld_vol.value())
        self.lbl_vol_val.setText(f"{self.data['volume_pct']}%")
        self.sld_vol.setEnabled(self.data["sound_enabled"])
        self.data["pilot_name"] = self.txt_pilot.text().strip() or DEFAULT_SETTINGS["pilot_name"]
        self.data["save_local_logs"] = bool(self.chk_logs.isChecked())
        if lang_changed:
            self._apply_lang()
        save_settings(self.data)
        self.settingsChanged.emit(dict(self.data))

    def _on_reset_defaults(self):
        self.data = dict(DEFAULT_SETTINGS)
        self._sync_controls_from_data()
        self._apply_lang()
        save_settings(self.data)
        self.settingsChanged.emit(dict(self.data))

    def _on_clear_local(self):
        t = _LABELS.get(self.data.get("language", "vi"), _LABELS["vi"])
        ans = QMessageBox.question(
            self,
            t["clear_btn"],
            t["clear_confirm"],
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.clearDataRequested.emit()
        self._on_reset_defaults()
        QMessageBox.information(self, t["title"], t["clear_ok"])


class GuideDialog(QDialog):
    """Bảng Hướng dẫn nhanh hiện ra ngay khi nhấn Chiến Dịch (ấn 'Đã hiểu' để vào Bước 1)."""

    def __init__(self, parent=None, language: str = "vi"):
        super().__init__(parent)
        en = (language == "en")
        self.setModal(True)
        self.resize(620, 440)
        self.setMinimumSize(540, 380)
        self.setWindowTitle("Campaign Guide" if en else "Hướng dẫn Chiến Dịch")
        self.setStyleSheet(
            f"QDialog{{background:rgba(21,23,40,248);color:{THEME['text_primary']};}}"
        )
        vl = QVBoxLayout(self)
        vl.setContentsMargins(24, 20, 24, 18)
        vl.setSpacing(12)

        tag = QLabel("CODE UAV TO PASS  •  CAMPAIGN GUIDE" if en else "CODE UAV TO PASS  •  HƯỚNG DẪN CHIẾN DỊCH")
        tag.setStyleSheet(f"color:{THEME['amber']};font-size:11px;font-weight:700;letter-spacing:1.2px;")
        vl.addWidget(tag)

        title = QLabel("Before you take off" if en else "Chào mừng đến chế độ Chiến Dịch!")
        title.setStyleSheet(f"color:{THEME['text_primary']};font-size:21px;font-weight:800;")
        vl.addWidget(title)

        card = QFrame()
        card.setStyleSheet(
            f"QFrame{{background:{THEME['bg_well']};border:1px solid rgba(123,241,225,95);"
            "border-radius:12px;}"
            "QLabel{background:transparent;border:none;}"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(9)
        body_txt = (
            "<b>1. Mission → 2. Map → 3. Weather → 4. Build → 5. Fly → 6. Blackbox</b><br><br>"
            "• <b>Easy mouse steering:</b> Drag mouse left/right on the sky to turn the drone's nose directly.<br>"
            "• <b>Flight controls:</b> <code>WASD / Arrows</code> move • <code>Space / Shift</code> climb/descend • "
            "<code>F</code> payload • <code>1–5</code> camera.<br>"
            "• <b>Real-scale obstacles:</b> Trees and boulders are solid — hitting them damages your Hull HP.<br>"
            "• <b>Pause & Settings:</b> Press <code>Esc</code> (or top-right Settings) anytime to resume, stop to Blackbox, or adjust audio/sky."
            if en else
            "<b>Lộ trình 6 bước:</b><br>"
            "1. <b>Nhiệm vụ</b> (bắt đầu từ Đua Drone đến SAR, Cứu trợ, Chữa cháy, VTOL).<br>"
            "2. <b>Địa hình / Map</b> (mỗi map thay đổi hẳn đường đua, đồi đá, hồ nước & rừng cây).<br>"
            "3. <b>Thời tiết</b> (Đẹp / Gió mạnh / Mưa bão / Lốc xoáy — tác động vật lý thật).<br>"
            "4. <b>Đề xuất & Xưởng 3D</b> (gợi ý sẵn 1 UAV tối ưu, hoặc bấm <i>Tự build</i> để chọn từng linh kiện).<br>"
            "5. <b>Bay 3D</b>: <b>Kéo chuột trái/phải</b> ngay trên màn hình để xoay hướng mũi Drone dễ dàng • "
            "<code>WASD / ↑↓←→</code> bay theo hướng nhìn • <code>Space / Shift</code> lên/xuống • <code>F</code> tải.<br>"
            "6. <b>Hộp đen</b>: Ấn <code>Esc</code> hoặc nút <b>Cài đặt</b> góc phải bất cứ lúc nào để Tạm dừng, Dừng sang Hộp đen hoặc đổi bầu trời/âm thanh.<br><br>"
            "<span style='color:#fbbf24;'><b>Lưu ý an toàn:</b></span> Cây & đá theo tỷ lệ thực và có va chạm thật — đâm mạnh sẽ hỏng thân vỏ UAV."
        )
        lbl_b = QLabel(body_txt)
        lbl_b.setWordWrap(True)
        lbl_b.setTextFormat(Qt.TextFormat.RichText)
        lbl_b.setStyleSheet(f"color:{THEME['text_secondary']};font-size:12px;line-height:142%;")
        cl.addWidget(lbl_b)
        vl.addWidget(card, 1)

        btn_ok = QPushButton("Got it!" if en else "Đã hiểu")
        btn_ok.setMinimumHeight(42)
        btn_ok.setStyleSheet(
            "QPushButton{background:#fbbf24;border:1px solid #fef08a;border-radius:10px;"
            "color:#0f172a;font-size:13px;font-weight:800;padding:8px 18px;}"
            "QPushButton:hover{background:#fcd34d;}"
        )
        btn_ok.clicked.connect(self.accept)
        vl.addWidget(btn_ok)

