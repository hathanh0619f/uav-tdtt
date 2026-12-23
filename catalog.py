# -*- coding: utf-8 -*-
"""
catalog.py — Cơ sở dữ liệu linh kiện UAV & Bản đồ 3 Nhiệm vụ.
Tách rời 5 nhóm linh kiện (Khung, Động cơ/ESC, Cánh quạt, Pin LiPo, Tải nhiệm vụ)
để kiểm định tính tương thích cơ khí - điện - khí động học.
"""

import copy
import math

# Hằng số vật lý & ngưỡng an toàn chuẩn (khớp Chương 9 tài liệu thiết kế)
GRAVITY = 9.81                  # m/s^2
AIR_DENSITY_ALT_COEFF = 0.000095  # Suy giảm mật độ không khí theo độ cao z (m)
THERMAL_KV_PROP_LIMIT = 9500.0  # Ngưỡng quá nhiệt cuộn dây motor (KV * inch)
HOVER_POWER_KP = 115.0          # Hệ số công suất bay lơ lửng P = kp * m^1.5
TWR_MIN_TAKEOFF = 1.30          # Dưới 1.3: Cấm cất cánh
TWR_SAFE_STANDARD = 1.80        # Từ 1.8 trở lên: Đạt chuẩn an toàn
TWR_DEGRADED_MIN = 1.15         # TWR tối thiểu khi hỏng 1 motor trên Hexa/Octo
CELL_FULL_V = 4.20
CELL_NOMINAL_V = 3.70
CELL_LOW_V = 3.50
CELL_CUTOFF_V = 3.30
MAX_TILT_NORMAL_DEG = 45.0
MAX_TILT_DEGRADED_DEG = 15.0
MAX_SAFE_LAND_VS_MPS = 2.5

# Kích thước bản đồ mô phỏng (đơn vị: mét)
WORLD_WIDTH_M = 600.0
WORLD_HEIGHT_M = 450.0
GRID_COLS = 20                  # 600 / 20 = 30m mỗi ô
GRID_ROWS = 15                  # 450 / 15 = 30m mỗi ô
CELL_SIZE_M = 30.0


FRAMES = {
    "Quad-450 (4 trục)": {
        "id": "quad450",
        "nickname": "Bọ Rùa Quad",
        "category": "UAV",
        "style": "multirotor",
        "num_motors": 4,
        "mass_kg": 0.55,
        "max_prop_in": 10.0,
        "max_speed_mps": 15.0,
        "max_tilt_deg": 45.0,
        "redundancy": False,
        "desc": "Nhẹ, cơ động cho trinh sát. Mất 1 motor sẽ mất cân bằng ngay.",
    },
    "Hexa-680 (6 trục)": {
        "id": "hexa680",
        "nickname": "Đom Đóm Hexa",
        "category": "UAV",
        "style": "multirotor",
        "num_motors": 6,
        "mass_kg": 1.15,
        "max_prop_in": 13.0,
        "max_speed_mps": 15.0,
        "max_tilt_deg": 45.0,
        "redundancy": True,
        "desc": "Tải trung bình, chịu lỗi mất 1 motor để lết về căn cứ.",
    },
    "Octo-900 (8 trục)": {
        "id": "octo900",
        "nickname": "Phượng Hoàng Octo",
        "category": "UAV",
        "style": "multirotor",
        "num_motors": 8,
        "mass_kg": 1.85,
        "max_prop_in": 16.0,
        "max_speed_mps": 15.0,
        "max_tilt_deg": 45.0,
        "redundancy": True,
        "desc": "Hạng nặng công nghiệp, tải bình phun lớn & dự phòng cao.",
    },
    "FPV Racing 5\" (Drone Đua 4 trục)": {
        "id": "fpv5",
        "nickname": "Chuồn Chuồn FPV",
        "category": "DRONE",
        "style": "fpv",
        "num_motors": 4,
        "mass_kg": 0.20,
        "max_prop_in": 5.5,
        "max_speed_mps": 25.0,
        "max_tilt_deg": 55.0,
        "redundancy": False,
        "desc": "Khung carbon X-race siêu nhẹ, bứt tốc nhanh qua cổng đua.",
    },
    "Cinewhoop 3.5\" (Drone Quay Ducted)": {
        "id": "cine35",
        "nickname": "Ong Bầu Cine",
        "category": "DRONE",
        "style": "cinewhoop",
        "num_motors": 4,
        "mass_kg": 0.24,
        "max_prop_in": 4.0,
        "max_speed_mps": 14.0,
        "max_tilt_deg": 35.0,
        "redundancy": False,
        "desc": "Vòng bảo vệ cánh êm ái, chuyên bay cận cảnh & quay phim mượt.",
    },
    "VTOL Fixed-Wing (UAV Cánh bằng 4+1)": {
        "id": "vtol_wing",
        "nickname": "Hải Âu VTOL",
        "category": "UAV",
        "style": "vtol",
        "num_motors": 4,
        "mass_kg": 1.25,
        "max_prop_in": 13.0,
        "max_speed_mps": 22.0,
        "max_tilt_deg": 42.0,
        "redundancy": True,
        "desc": "Cất/hạ cánh thẳng đứng + cánh bằng lướt xa tuần tra tầm rộng.",
    },
}

FACE_STYLES = ["Kính Phi Công", "Kỹ Sư", "Mắt Cười", "Ngôi Sao"]

LIVERIES = {
    "Stealth Carbon": {"primary": (0.16, 0.19, 0.28), "accent": (0.48, 0.95, 0.88), "led": (0.48, 0.95, 0.88)},
    "SAR Rescue": {"primary": (0.94, 0.45, 0.30), "accent": (0.99, 0.96, 0.89), "led": (1.0, 0.80, 0.25)},
    "FPV Neon Volt": {"primary": (0.18, 0.17, 0.30), "accent": (0.48, 0.95, 0.88), "led": (0.98, 0.46, 0.72)},
    "Arctic Ops": {"primary": (0.94, 0.96, 0.99), "accent": (0.36, 0.78, 0.96), "led": (0.48, 0.95, 0.88)},
    "Crimson Fire": {"primary": (0.86, 0.30, 0.36), "accent": (0.99, 0.82, 0.36), "led": (1.0, 0.62, 0.28)},
}

ENV_PRESETS = [
    {
        "id": "sunset",
        "label": "Hoàng hôn",
        "label_en": "Sunset",
        "icon": "sunset",
        "sky_zenith": (0.14, 0.12, 0.27),
        "fog_color": (0.88, 0.44, 0.30),
        "sun_dir": (0.12, 0.34, -0.93),
        "sun_color": (1.00, 0.70, 0.44),
        "ambient_low": (0.24, 0.16, 0.25),
        "ambient_high": (0.58, 0.36, 0.34),
    },
    {
        "id": "day",
        "label": "Bình minh",
        "label_en": "Dawn",
        "icon": "sun",
        "sky_zenith": (0.24, 0.54, 0.86),
        "fog_color": (0.95, 0.84, 0.78),
        "sun_dir": (0.18, 0.56, -0.80),
        "sun_color": (1.00, 0.94, 0.80),
        "ambient_low": (0.34, 0.34, 0.44),
        "ambient_high": (0.64, 0.66, 0.76),
    },
    {
        "id": "night",
        "label": "Đêm đom đóm",
        "label_en": "Firefly Night",
        "icon": "moon",
        "sky_zenith": (0.05, 0.08, 0.20),
        "fog_color": (0.16, 0.22, 0.38),
        "sun_dir": (0.15, 0.48, -0.86),
        "sun_color": (0.62, 0.82, 1.00),
        "ambient_low": (0.18, 0.20, 0.30),
        "ambient_high": (0.32, 0.38, 0.54),
    },
]

# Thời tiết tách biệt hoàn toàn khỏi bầu trời — tác động trực tiếp tới vật lý bay & tầm nhìn 3D
WEATHER_PRESETS = {
    "clear": {
        "id": "clear",
        "label": "Thời tiết đẹp",
        "label_en": "Clear Sky",
        "badge": "Dễ • Chuẩn",
        "icon": "sun",
        "accent": "#34d399",
        "wind_mult": 1.0,
        "gust_mps": 0.0,
        "downdraft_mps": 0.0,
        "drag_mult": 1.0,
        "power_mult": 1.0,
        "fog_scale": 1.0,
        "rain": False,
        "tornado": False,
        "min_twr_rec": 1.3,
        "desc": "Gió nhẹ ổn định, tầm nhìn quang đãng, tiêu hao pin chuẩn.",
        "desc_en": "Calm wind, crisp visibility, standard power draw.",
    },
    "windy": {
        "id": "windy",
        "label": "Gió mạnh",
        "label_en": "Strong Wind",
        "badge": "Vừa • Bù gió",
        "icon": "compass",
        "accent": "#fbbf24",
        "wind_mult": 1.8,
        "gust_mps": 3.2,
        "downdraft_mps": 0.25,
        "drag_mult": 1.18,
        "power_mult": 1.10,
        "fog_scale": 0.88,
        "rain": False,
        "tornado": False,
        "min_twr_rec": 1.7,
        "desc": "Gió nền ×1.8 kèm giật chu kỳ; Drone phải nghiêng bù gió và hao +10% pin.",
        "desc_en": "1.8x wind with gusts; higher tilt correction and +10% power draw.",
    },
    "storm": {
        "id": "storm",
        "label": "Mưa bão",
        "label_en": "Rainstorm",
        "badge": "Khó • Bão",
        "icon": "bolt",
        "accent": "#38bdf8",
        "wind_mult": 2.2,
        "gust_mps": 5.2,
        "downdraft_mps": 1.05,
        "drag_mult": 1.32,
        "power_mult": 1.18,
        "fog_scale": 0.48,
        "rain": True,
        "tornado": False,
        "min_twr_rec": 2.0,
        "desc": "Mưa chéo 3D, sương mù dày, luồng ép xuống & hao +18% công suất pin.",
        "desc_en": "3D slanted rain, thick fog, downdraft sink and +18% power draw.",
    },
    "tornado": {
        "id": "tornado",
        "label": "Lốc xoáy",
        "label_en": "Tornado",
        "badge": "Cực khó • Xoáy",
        "icon": "alert",
        "accent": "#f97066",
        "wind_mult": 2.4,
        "gust_mps": 6.5,
        "downdraft_mps": 0.80,
        "drag_mult": 1.38,
        "power_mult": 1.22,
        "fog_scale": 0.42,
        "rain": True,
        "tornado": True,
        "min_twr_rec": 2.3,
        "desc": "Phễu lốc xoáy 3D di động tạo lực xoáy tiếp tuyến, hút tâm & nhiễu loạn mạnh.",
        "desc_en": "Moving 3D vortex funnel with swirl force, inward pull and turbulence.",
    },
}


def resolve_auto_sky_idx(hour=None) -> int:
    """Tự động chọn bầu trời theo giờ máy tính: 5-11h Bình minh, 12-17h Hoàng hôn, còn lại Đêm."""
    if hour is None:
        from datetime import datetime
        hour = datetime.now().hour
    h = int(hour) % 24
    if 5 <= h <= 11:
        return 1
    if 12 <= h <= 17:
        return 0
    return 2


# 4 Địa hình / Bản đồ khác biệt rõ rệt (đường đua CHỈ xuất hiện khi chọn nhiệm vụ Đua!)
MAPS = {
    "canyon": {
        "id": "canyon",
        "label": "Hẻm Đá Đỏ",
        "badge": "Sa mạc • Tháp đá",
        "icon": "compass",
        "accent": "#f59e0b",
        "hill_style": "mesa",
        "tree_density": 0.14,
        "boulder_count": 30,
        "turbine_count": 0,
        "lake": None,
        "river": False,
        "lava": False,
        "lighthouse": False,
        "floor_a": (0.64, 0.30, 0.18),
        "floor_b": (0.86, 0.54, 0.30),
        "rock_col": (0.76, 0.34, 0.22),
        "fog_tint": (0.94, 0.56, 0.30),
        "sky_tint": (0.36, 0.18, 0.16),
        "desc": "Sa mạc đất đỏ hẻm núi kiểu Monument Valley, tháp mesa xếp tầng & đá tảng khô.",
    },
    "pine_valley": {
        "id": "pine_valley",
        "label": "Thung Lũng Thông Xanh",
        "badge": "Rừng dày • Suối xanh",
        "icon": "sar",
        "accent": "#34d399",
        "hill_style": "mountain",
        "tree_density": 0.95,
        "boulder_count": 32,
        "turbine_count": 0,
        "lake": (495.0, 130.0, 34.0),
        "river": True,
        "lava": False,
        "lighthouse": False,
        "floor_a": (0.14, 0.36, 0.16),
        "floor_b": (0.28, 0.50, 0.22),
        "rock_col": (0.44, 0.46, 0.44),
        "fog_tint": (0.52, 0.72, 0.62),
        "sky_tint": (0.18, 0.32, 0.34),
        "desc": "Thung lũng núi cao phủ thông xanh tỷ lệ thực (9–16 m), dòng suối mát & hồ rừng.",
    },
    "burn_forest": {
        "id": "burn_forest",
        "label": "Cao Nguyên Dung Nham",
        "badge": "Núi lửa • Khe nham",
        "icon": "fire",
        "accent": "#f97066",
        "hill_style": "mountain",
        "tree_density": 0.48,
        "boulder_count": 42,
        "turbine_count": 0,
        "lake": None,
        "river": False,
        "lava": True,
        "lighthouse": False,
        "floor_a": (0.13, 0.11, 0.13),
        "floor_b": (0.30, 0.16, 0.14),
        "rock_col": (0.20, 0.18, 0.20),
        "fog_tint": (0.52, 0.24, 0.18),
        "sky_tint": (0.22, 0.10, 0.12),
        "desc": "Đá bazan đen sẫm, khe dung nham rực sáng âm ỉ, khói tro bụi & rừng cháy thưa.",
    },
    "coast_wind": {
        "id": "coast_wind",
        "label": "Vịnh Biển & Đảo Gió",
        "badge": "Biển ngọc • Tuabin",
        "icon": "wing",
        "accent": "#38bdf8",
        "hill_style": "mountain",
        "tree_density": 0.18,
        "boulder_count": 18,
        "turbine_count": 5,
        "lake": (355.0, 215.0, 128.0),
        "river": False,
        "lava": False,
        "lighthouse": True,
        "floor_a": (0.76, 0.68, 0.48),
        "floor_b": (0.26, 0.52, 0.34),
        "rock_col": (0.56, 0.60, 0.64),
        "fog_tint": (0.48, 0.78, 0.94),
        "sky_tint": (0.12, 0.34, 0.58),
        "desc": "Vịnh biển xanh ngọc rộng lớn bao quanh bờ cát vàng, 5 tuabin gió & hải đăng đỏ trắng.",
    },
    "urban_grid": {
        "id": "urban_grid",
        "label": "Đô Thị Kiểm Tra",
        "badge": "Chuyên ngành • Nhà cao tầng",
        "icon": "compass",
        "accent": "#94a3b8",
        "hill_style": "urban_skyline",
        "tree_density": 0.08,
        "boulder_count": 6,
        "turbine_count": 0,
        "lake": None,
        "river": False,
        "lava": False,
        "lighthouse": False,
        "urban": True,
        "floor_a": (0.22, 0.24, 0.28),
        "floor_b": (0.30, 0.33, 0.38),
        "rock_col": (0.46, 0.50, 0.56),
        "fog_tint": (0.56, 0.64, 0.76),
        "sky_tint": (0.16, 0.24, 0.38),
        "desc": "Khu đô thị ô bàn cờ kiểm tra hạ tầng: đại lộ nhựa, cụm cao ốc kính, sân đáp mái nhà & trạm radar.",
    },
    "solar_farm": {
        "id": "solar_farm",
        "label": "Điện Mặt Trời",
        "badge": "Chuyên ngành • Solar PV",
        "icon": "sun",
        "accent": "#fbbf24",
        "hill_style": "mountain",
        "tree_density": 0.06,
        "boulder_count": 10,
        "turbine_count": 2,
        "lake": None,
        "river": False,
        "lava": False,
        "lighthouse": False,
        "solar": True,
        "floor_a": (0.68, 0.62, 0.46),
        "floor_b": (0.52, 0.48, 0.34),
        "rock_col": (0.72, 0.64, 0.48),
        "fog_tint": (0.86, 0.78, 0.60),
        "sky_tint": (0.28, 0.36, 0.52),
        "desc": "Nông trại pin mặt trời công nghiệp theo hàng lối rõ nét, trạm biến áp & cột truyền tải kiểm tra nhiệt.",
    },
}

MOTORS = {
    "2212-920KV (ESC 30A | 3S-4S)": {
        "id": "m2212",
        "kv": 920,
        "s_min": 3,
        "s_max": 4,
        "esc_max_a": 30.0,
        "mass_kg": 0.085,       # Motor + ESC
        "base_thrust_kgf": 0.86,
        "base_peak_a": 15.0,
        "desc": "Phù hợp cánh nhỏ 9 inch, tốc độ phản hồi nhanh.",
    },
    "3508-580KV (ESC 40A | 4S-6S)": {
        "id": "m3508",
        "kv": 580,
        "s_min": 4,
        "s_max": 6,
        "esc_max_a": 40.0,
        "mass_kg": 0.135,
        "base_thrust_kgf": 1.12,
        "base_peak_a": 13.5,
        "desc": "Cân bằng giữa lực nâng và thời gian bay (12 inch).",
    },
    "5010-360KV (ESC 60A | 6S)": {
        "id": "m5010",
        "kv": 360,
        "s_min": 6,
        "s_max": 6,
        "esc_max_a": 60.0,
        "mass_kg": 0.195,
        "base_thrust_kgf": 1.25,
        "base_peak_a": 11.0,
        "desc": "Mô-men xoắn lớn chuyên kéo cánh 15 inch chở nặng.",
    },
    "2306-1750KV (FPV 45A | 4S-6S)": {
        "id": "m2306",
        "kv": 1750,
        "s_min": 4,
        "s_max": 6,
        "esc_max_a": 45.0,
        "mass_kg": 0.042,
        "base_thrust_kgf": 1.18,
        "base_peak_a": 24.0,
        "desc": "Động cơ drone đua FPV tua cao, gia tốc tức thì.",
    },
    "2004-2400KV (Cine 35A | 4S)": {
        "id": "m2004",
        "kv": 2400,
        "s_min": 4,
        "s_max": 4,
        "esc_max_a": 35.0,
        "mass_kg": 0.028,
        "base_thrust_kgf": 0.68,
        "base_peak_a": 16.0,
        "desc": "Siêu nhẹ cho Cinewhoop 3.5 inch bay quay cận cảnh.",
    },
}

PROPS = {
    "9x4.5 inch (Nhẹ, nhanh)": {
        "id": "p9",
        "diameter_in": 9.0,
        "pitch_in": 4.5,
        "mass_kg": 0.014,
        "thrust_mult": 1.00,
        "current_mult": 1.00,
    },
    "12x5.5 inch (Cân bằng)": {
        "id": "p12",
        "diameter_in": 12.0,
        "pitch_in": 5.5,
        "mass_kg": 0.026,
        "thrust_mult": 1.45,
        "current_mult": 1.40,
    },
    "15x5.5 inch (Sức nâng lớn)": {
        "id": "p15",
        "diameter_in": 15.0,
        "pitch_in": 5.5,
        "mass_kg": 0.042,
        "thrust_mult": 1.90,
        "current_mult": 1.85,
    },
    "3.5 inch Ducted (Êm, bảo vệ cánh)": {
        "id": "p35",
        "diameter_in": 3.5,
        "pitch_in": 3.0,
        "mass_kg": 0.004,
        "thrust_mult": 0.78,
        "current_mult": 0.80,
    },
    "5x4.3 inch Tri-Blade (Đua FPV)": {
        "id": "p5",
        "diameter_in": 5.0,
        "pitch_in": 4.3,
        "mass_kg": 0.005,
        "thrust_mult": 0.92,
        "current_mult": 0.95,
    },
}

BATTERIES = {
    "3S 2200mAh 30C (0.19 kg)": {
        "id": "b3s2200",
        "cells": 3,
        "capacity_mah": 2200.0,
        "c_rating": 30.0,
        "r_int_ohm": 0.022,
        "mass_kg": 0.19,
    },
    "4S 2200mAh 12C (0.24 kg - Xả yếu)": {
        "id": "b4s2200_low",
        "cells": 4,
        "capacity_mah": 2200.0,
        "c_rating": 12.0,
        "r_int_ohm": 0.075,
        "mass_kg": 0.24,
    },
    "4S 4500mAh 25C (0.46 kg)": {
        "id": "b4s4500",
        "cells": 4,
        "capacity_mah": 4500.0,
        "c_rating": 25.0,
        "r_int_ohm": 0.018,
        "mass_kg": 0.46,
    },
    "6S 6000mAh 25C (0.82 kg)": {
        "id": "b6s6000",
        "cells": 6,
        "capacity_mah": 6000.0,
        "c_rating": 25.0,
        "r_int_ohm": 0.016,
        "mass_kg": 0.82,
    },
    "6S 12000mAh 15C (1.58 kg)": {
        "id": "b6s12000",
        "cells": 6,
        "capacity_mah": 12000.0,
        "c_rating": 15.0,
        "r_int_ohm": 0.015,
        "mass_kg": 1.58,
    },
    "4S 1500mAh 100C (0.18 kg - Đua FPV)": {
        "id": "b4s1500_race",
        "cells": 4,
        "capacity_mah": 1500.0,
        "c_rating": 100.0,
        "r_int_ohm": 0.012,
        "mass_kg": 0.18,
    },
}

PAYLOADS = {
    "Camera Quang-Nhiệt AI (0.25 kg)": {
        "id": "cam_ai",
        "type": "camera",
        "mass_kg": 0.25,
        "power_w": 18.0,
        "fov_deg": 62.0,
        "desc": "Quét tìm kiếm từ trên cao (bán kính quét tỷ lệ độ cao).",
    },
    "Kiện hàng Cứu trợ Y tế (1.40 kg)": {
        "id": "med_box",
        "type": "cargo",
        "mass_kg": 1.40,
        "power_w": 5.0,
        "fov_deg": 28.0,
        "desc": "Thả rơi tại điểm đích (<15m) làm giảm khối lượng tức thời.",
    },
    "Bình Phun Chữa Cháy (3.20 kg)": {
        "id": "spray_tank",
        "type": "sprayer",
        "mass_kg": 3.20,
        "dry_mass_kg": 0.70,
        "spray_rate_kg_s": 0.25,
        "power_w": 35.0,
        "fov_deg": 24.0,
        "desc": "Tải rất nặng; phun ở độ cao <12m làm khối lượng giảm dần.",
    },
    "Camera FPV 4K + LED Đua (0.11 kg)": {
        "id": "fpv_cam",
        "type": "fpv_cam",
        "mass_kg": 0.11,
        "power_w": 10.0,
        "fov_deg": 110.0,
        "desc": "Ống kính góc siêu rộng FPV 110° cho đường đua tốc độ cao.",
    },
    "Gimbal Điện Ảnh 4K Pro (0.38 kg)": {
        "id": "cinema_cam",
        "type": "cinema_cam",
        "mass_kg": 0.38,
        "power_w": 16.0,
        "fov_deg": 78.0,
        "desc": "Cảm biến điện ảnh chống rung 3 trục tuần tra công trình.",
    },
}

PRESET_BUILDS = {
    "Mẫu 4: Drone Đua FPV 5\" (Tốc độ)": {
        "frame": "FPV Racing 5\" (Drone Đua 4 trục)",
        "motor": "2306-1750KV (FPV 45A | 4S-6S)",
        "prop": "5x4.3 inch Tri-Blade (Đua FPV)",
        "battery": "4S 1500mAh 100C (0.18 kg - Đua FPV)",
        "payload": "Camera FPV 4K + LED Đua (0.11 kg)",
    },
    "Mẫu 1: Trinh sát SAR (Quad)": {
        "frame": "Quad-450 (4 trục)",
        "motor": "2212-920KV (ESC 30A | 3S-4S)",
        "prop": "9x4.5 inch (Nhẹ, nhanh)",
        "battery": "4S 4500mAh 25C (0.46 kg)",
        "payload": "Camera Quang-Nhiệt AI (0.25 kg)",
    },
    "Mẫu 2: Tiếp tế Y tế (Hexa Dự phòng)": {
        "frame": "Hexa-680 (6 trục)",
        "motor": "3508-580KV (ESC 40A | 4S-6S)",
        "prop": "12x5.5 inch (Cân bằng)",
        "battery": "6S 6000mAh 25C (0.82 kg)",
        "payload": "Kiện hàng Cứu trợ Y tế (1.40 kg)",
    },
    "Mẫu 3: Chữa cháy Đa điểm (Octo)": {
        "frame": "Octo-900 (8 trục)",
        "motor": "5010-360KV (ESC 60A | 6S)",
        "prop": "15x5.5 inch (Sức nâng lớn)",
        "battery": "6S 12000mAh 15C (1.58 kg)",
        "payload": "Bình Phun Chữa Cháy (3.20 kg)",
    },
    "Mẫu 5: UAV Cánh bằng VTOL (Tuần tra xa)": {
        "frame": "VTOL Fixed-Wing (UAV Cánh bằng 4+1)",
        "motor": "3508-580KV (ESC 40A | 4S-6S)",
        "prop": "12x5.5 inch (Cân bằng)",
        "battery": "6S 6000mAh 25C (0.82 kg)",
        "payload": "Gimbal Điện Ảnh 4K Pro (0.38 kg)",
    },
}

MISSIONS = {
    "Nhiệm vụ 4: Đua Drone FPV — Vượt Cổng Tốc Độ": {
        "id": "race",
        "default_map": "canyon",
        "required_payload": "fpv_cam",
        "home": (60.0, 380.0),
        "geofence": (25.0, 25.0, 575.0, 425.0),
        "default_rtl_alt": 45.0,
        "time_limit_s": 180.0,
        "default_wind": (2.0, -1.0),
        "nfz_zones": [
            {"name": "Trạm Biến Áp NFZ", "x": 455.0, "y": 270.0, "r": 42.0},
        ],
        "hills": [
            {"name": "Đồi Gió (30m)", "x": 300.0, "y": 235.0, "r": 36.0, "h": 30.0},
        ],
        "targets": [
            {"name": "Cổng 1 (Khởi động)", "x": 160.0, "y": 260.0, "alt": 18.0, "action": "VƯỢT CỔNG"},
            {"name": "Cổng 2 (Khúc cua Bắc)", "x": 220.0, "y": 115.0, "alt": 20.0, "action": "VƯỢT CỔNG"},
            {"name": "Cổng 3 (Đỉnh thung lũng)", "x": 380.0, "y": 105.0, "alt": 22.0, "action": "VƯỢT CỔNG"},
            {"name": "Cổng 4 (Vượt hồ xanh)", "x": 505.0, "y": 165.0, "alt": 18.0, "action": "VƯỢT CỔNG"},
            {"name": "Cổng 5 (Về đích)", "x": 340.0, "y": 345.0, "alt": 18.0, "action": "VƯỢT CỔNG"},
        ],
        "brief": "Đua Drone FPV 5\" qua 5 cổng phát sáng. Giữ hướng và điều chỉnh độ cao qua tâm cổng.",
    },
    "Nhiệm vụ 1: Trinh sát & Cứu nạn (SAR)": {
        "id": "sar",
        "default_map": "pine_valley",
        "required_payload": "camera",
        "home": (60.0, 380.0),
        "geofence": (30.0, 25.0, 570.0, 425.0),
        "default_rtl_alt": 50.0,
        "time_limit_s": 180.0,
        "default_wind": (3.2, -1.5),
        "nfz_zones": [
            {"name": "Khu quân sự NFZ", "x": 295.0, "y": 230.0, "r": 62.0},
        ],
        "hills": [
            {"name": "Đồi Radar (38m)", "x": 180.0, "y": 310.0, "r": 42.0, "h": 38.0},
        ],
        "targets": [
            {"name": "Vùng nghi vấn A", "x": 185.0, "y": 120.0, "alt": 45.0, "action": "QUÉT CAMERA"},
            {"name": "Vùng nghi vấn B", "x": 450.0, "y": 110.0, "alt": 55.0, "action": "QUÉT CAMERA"},
            {"name": "Vùng nghi vấn C", "x": 490.0, "y": 335.0, "alt": 40.0, "action": "QUÉT CAMERA"},
        ],
        "brief": "Lắp Camera AI. Bay cao tăng bán kính quét FOV nhưng tốn pin leo cao và chịu gió mạnh.",
    },
    "Nhiệm vụ 2: Tiếp tế Y tế vượt đồi & gió": {
        "id": "medical",
        "default_map": "pine_valley",
        "required_payload": "cargo",
        "home": (65.0, 375.0),
        "geofence": (25.0, 25.0, 575.0, 425.0),
        "default_rtl_alt": 60.0,
        "time_limit_s": 220.0,
        "default_wind": (5.5, 2.0),
        "nfz_zones": [
            {"name": "Sân bay trực thăng NFZ", "x": 300.0, "y": 225.0, "r": 58.0},
        ],
        "hills": [
            {"name": "Đồi Đá (45m)", "x": 180.0, "y": 285.0, "r": 45.0, "h": 45.0},
            {"name": "Rừng Thông (28m)", "x": 405.0, "y": 155.0, "r": 38.0, "h": 28.0},
        ],
        "targets": [
            {"name": "Đỉnh đèo (Bay vượt)", "x": 190.0, "y": 120.0, "alt": 60.0, "action": "BAY QUA"},
            {"name": "Trạm Y tế Bản", "x": 495.0, "y": 120.0, "alt": 12.0, "action": "THẢ HÀNG"},
        ],
        "brief": "Lắp Kiện hàng Y tế (1.4kg). Vượt đồi cao (>=55m), hạ <15m thả hàng (PID Overshoot) rồi về.",
    },
    "Nhiệm vụ 3: Chữa cháy Rừng Đa điểm": {
        "id": "fire",
        "default_map": "burn_forest",
        "required_payload": "sprayer",
        "home": (65.0, 380.0),
        "geofence": (25.0, 25.0, 575.0, 425.0),
        "default_rtl_alt": 55.0,
        "time_limit_s": 210.0,
        "default_wind": (4.0, -2.5),
        "nfz_zones": [
            {"name": "Đường dây 500kV NFZ", "x": 285.0, "y": 250.0, "r": 55.0},
            {"name": "Khu dân cư NFZ", "x": 420.0, "y": 325.0, "r": 48.0},
        ],
        "hills": [
            {"name": "Đồi thông (35m)", "x": 165.0, "y": 195.0, "r": 36.0, "h": 35.0},
        ],
        "targets": [
            {"name": "Đám cháy 1", "x": 220.0, "y": 95.0, "alt": 10.0, "action": "PHUN NƯỚC"},
            {"name": "Đám cháy 2", "x": 485.0, "y": 125.0, "alt": 10.0, "action": "PHUN NƯỚC"},
        ],
        "brief": "Lắp Bình phun nước (3.2kg). Phun ở độ cao <12m làm khối lượng giảm dần, nhẹ khi quay về.",
    },
    "Nhiệm vụ 5: Tuần tra VTOL & Quay Phim 4K": {
        "id": "vtol_patrol",
        "default_map": "coast_wind",
        "required_payload": "cinema_cam",
        "home": (60.0, 380.0),
        "geofence": (25.0, 25.0, 575.0, 425.0),
        "default_rtl_alt": 55.0,
        "time_limit_s": 210.0,
        "default_wind": (4.5, 1.5),
        "nfz_zones": [
            {"name": "Cột Cao Thế NFZ", "x": 345.0, "y": 240.0, "r": 46.0},
        ],
        "hills": [
            {"name": "Đồi Điện Gió (40m)", "x": 210.0, "y": 250.0, "r": 40.0, "h": 40.0},
        ],
        "targets": [
            {"name": "Trạm Điện Gió", "x": 175.0, "y": 110.0, "alt": 38.0, "action": "QUAY 4K"},
            {"name": "Hồ Núi Xanh", "x": 485.0, "y": 130.0, "alt": 32.0, "action": "QUAY 4K"},
            {"name": "Tháp Phát Sóng", "x": 475.0, "y": 345.0, "alt": 36.0, "action": "QUAY 4K"},
        ],
        "brief": "Bay UAV Cánh bằng VTOL 4+1 hoặc Cinewhoop ghi hình 4K qua 3 công trình trọng điểm.",
    },
}


# Danh sách mẫu Drone được LỌC CHỈ PHÙ HỢP với từng nhiệm vụ (thay cho 5 nút cố định)
MISSION_DRONE_CHOICES = {
    "Nhiệm vụ 4: Đua Drone FPV — Vượt Cổng Tốc Độ": [
        ("Chuồn Chuồn FPV 5\"", "gate", "FPV Neon Volt", {
            "frame": "FPV Racing 5\" (Drone Đua 4 trục)",
            "motor": "2306-1750KV (FPV 45A | 4S-6S)",
            "prop": "5x4.3 inch Tri-Blade (Đua FPV)",
            "battery": "4S 1500mAh 100C (0.18 kg - Đua FPV)",
            "payload": "Camera FPV 4K + LED Đua (0.11 kg)",
        }),
        ("Ong Bầu Cine 3.5\"", "compass", "Arctic Ops", {
            "frame": "Cinewhoop 3.5\" (Drone Quay Ducted)",
            "motor": "2004-2400KV (Cine 35A | 4S)",
            "prop": "3.5 inch Ducted (Êm, bảo vệ cánh)",
            "battery": "4S 1500mAh 100C (0.18 kg - Đua FPV)",
            "payload": "Camera FPV 4K + LED Đua (0.11 kg)",
        }),
        ("Bọ Rùa Đua 4S", "bolt", "Crimson Fire", {
            "frame": "Quad-450 (4 trục)",
            "motor": "2212-920KV (ESC 30A | 3S-4S)",
            "prop": "9x4.5 inch (Nhẹ, nhanh)",
            "battery": "4S 4500mAh 25C (0.46 kg)",
            "payload": "Camera FPV 4K + LED Đua (0.11 kg)",
        }),
    ],
    "Nhiệm vụ 1: Trinh sát & Cứu nạn (SAR)": [
        ("Bọ Rùa Quad SAR", "sar", "Stealth Carbon", {
            "frame": "Quad-450 (4 trục)",
            "motor": "2212-920KV (ESC 30A | 3S-4S)",
            "prop": "9x4.5 inch (Nhẹ, nhanh)",
            "battery": "4S 4500mAh 25C (0.46 kg)",
            "payload": "Camera Quang-Nhiệt AI (0.25 kg)",
        }),
        ("Đom Đóm Hexa SAR", "compass", "SAR Rescue", {
            "frame": "Hexa-680 (6 trục)",
            "motor": "3508-580KV (ESC 40A | 4S-6S)",
            "prop": "12x5.5 inch (Cân bằng)",
            "battery": "6S 6000mAh 25C (0.82 kg)",
            "payload": "Camera Quang-Nhiệt AI (0.25 kg)",
        }),
        ("Hải Âu VTOL SAR", "wing", "Arctic Ops", {
            "frame": "VTOL Fixed-Wing (UAV Cánh bằng 4+1)",
            "motor": "3508-580KV (ESC 40A | 4S-6S)",
            "prop": "12x5.5 inch (Cân bằng)",
            "battery": "6S 6000mAh 25C (0.82 kg)",
            "payload": "Camera Quang-Nhiệt AI (0.25 kg)",
        }),
    ],
    "Nhiệm vụ 2: Tiếp tế Y tế vượt đồi & gió": [
        ("Đom Đóm Hexa Y tế", "medical", "SAR Rescue", {
            "frame": "Hexa-680 (6 trục)",
            "motor": "3508-580KV (ESC 40A | 4S-6S)",
            "prop": "12x5.5 inch (Cân bằng)",
            "battery": "6S 6000mAh 25C (0.82 kg)",
            "payload": "Kiện hàng Cứu trợ Y tế (1.40 kg)",
        }),
        ("Phượng Hoàng Cargo", "bolt", "Arctic Ops", {
            "frame": "Octo-900 (8 trục)",
            "motor": "5010-360KV (ESC 60A | 6S)",
            "prop": "15x5.5 inch (Sức nâng lớn)",
            "battery": "6S 12000mAh 15C (1.58 kg)",
            "payload": "Kiện hàng Cứu trợ Y tế (1.40 kg)",
        }),
    ],
    "Nhiệm vụ 3: Chữa cháy Rừng Đa điểm": [
        ("Phượng Hoàng Octo", "fire", "Crimson Fire", {
            "frame": "Octo-900 (8 trục)",
            "motor": "5010-360KV (ESC 60A | 6S)",
            "prop": "15x5.5 inch (Sức nâng lớn)",
            "battery": "6S 12000mAh 15C (1.58 kg)",
            "payload": "Bình Phun Chữa Cháy (3.20 kg)",
        }),
        ("Đom Đóm Cứu Hỏa", "bolt", "SAR Rescue", {
            "frame": "Hexa-680 (6 trục)",
            "motor": "5010-360KV (ESC 60A | 6S)",
            "prop": "12x5.5 inch (Cân bằng)",
            "battery": "6S 6000mAh 25C (0.82 kg)",
            "payload": "Bình Phun Chữa Cháy (3.20 kg)",
        }),
    ],
    "Nhiệm vụ 5: Tuần tra VTOL & Quay Phim 4K": [
        ("Hải Âu VTOL 4+1", "wing", "Arctic Ops", {
            "frame": "VTOL Fixed-Wing (UAV Cánh bằng 4+1)",
            "motor": "3508-580KV (ESC 40A | 4S-6S)",
            "prop": "12x5.5 inch (Cân bằng)",
            "battery": "6S 6000mAh 25C (0.82 kg)",
            "payload": "Gimbal Điện Ảnh 4K Pro (0.38 kg)",
        }),
        ("Ong Bầu Cine 4K", "compass", "Stealth Carbon", {
            "frame": "Cinewhoop 3.5\" (Drone Quay Ducted)",
            "motor": "2004-2400KV (Cine 35A | 4S)",
            "prop": "3.5 inch Ducted (Êm, bảo vệ cánh)",
            "battery": "4S 4500mAh 25C (0.46 kg)",
            "payload": "Gimbal Điện Ảnh 4K Pro (0.38 kg)",
        }),
        ("Đom Đóm Cinema", "sar", "FPV Neon Volt", {
            "frame": "Hexa-680 (6 trục)",
            "motor": "3508-580KV (ESC 40A | 4S-6S)",
            "prop": "12x5.5 inch (Cân bằng)",
            "battery": "6S 6000mAh 25C (0.82 kg)",
            "payload": "Gimbal Điện Ảnh 4K Pro (0.38 kg)",
        }),
    ],
}


def resolve_mission_for_map(mission_name: str, map_id: str) -> dict:
    """Return a copy of the mission with context-aware names/NFZs/hills per biome map.

    Preserves base mission targets/NFZ coordinates for default pine_valley medical tests.
    """
    import copy
    m = copy.deepcopy(MISSIONS[mission_name])
    mid = map_id if map_id in MAPS else m.get("default_map", "pine_valley")
    m_id = m.get("id", "")

    # Context-aware target names (no "Hồ xanh" in desert/volcano!)
    gate4_labels = {
        "canyon": "Cổng 4 (Khúc cua Đá Đỏ)",
        "pine_valley": "Cổng 4 (Vượt hồ xanh)",
        "burn_forest": "Cổng 4 (Vượt khe nham)",
        "coast_wind": "Cổng 4 (Vượt vịnh biển)",
    }
    if m_id == "race" and len(m["targets"]) >= 4:
        m["targets"][3]["name"] = gate4_labels.get(mid, m["targets"][3]["name"])
        if mid == "canyon":
            m["targets"][2]["name"] = "Cổng 3 (Hẻm Mesa Bắc)"
        elif mid == "burn_forest":
            m["targets"][2]["name"] = "Cổng 3 (Chóp Núi Lửa)"
        elif mid == "coast_wind":
            m["targets"][2]["name"] = "Cổng 3 (Dãy Tuabin)"

    if m_id == "vtol_patrol" and len(m["targets"]) >= 3:
        if mid == "coast_wind":
            m["targets"][1]["name"] = "Mũi Hải Đăng"
            m["targets"][2]["name"] = "Bờ Đá Phía Nam"
            # Move NFZ onto southern coastal land instead of middle of the sea bay
            m["nfz_zones"] = [{"name": "Khu Neo Tàu NFZ", "x": 205.0, "y": 355.0, "r": 34.0}]
            m["hills"] = [{"name": "Mũi Đá Ven Biển (36m)", "x": 205.0, "y": 195.0, "r": 36.0, "h": 36.0}]
        elif mid == "canyon":
            m["targets"][1]["name"] = "Tháp Đá Phía Đông"
            m["targets"][2]["name"] = "Hẻm Mesa Nam"
            m["hills"] = [{"name": "Tháp Mesa Giữa (40m)", "x": 210.0, "y": 250.0, "r": 40.0, "h": 40.0}]
        elif mid == "burn_forest":
            m["targets"][1]["name"] = "Miệng Nham Bắc"
            m["targets"][2]["name"] = "Đồi Tro Phía Nam"
            m["hills"] = [{"name": "Đỉnh Bazan (40m)", "x": 210.0, "y": 250.0, "r": 40.0, "h": 40.0}]

    # Keep hill names matching each biome
    hill_rename = {
        "canyon": "Tháp Mesa",
        "burn_forest": "Đỉnh Bazan",
        "coast_wind": "Đồi Ven Biển",
    }
    if mid in hill_rename:
        for h in m["hills"]:
            for bad in ("Đồi thông", "Rừng Thông", "Đồi Gió", "Đồi Điện Gió"):
                if bad in h["name"]:
                    h["name"] = f"{hill_rename[mid]} ({int(h['h'])}m)"

    # Avoid placing NFZ right inside the coast_wind sea bay on any mission
    if mid == "coast_wind" and m_id != "vtol_patrol":
        lx, ly, lr = MAPS["coast_wind"]["lake"]
        for z in m["nfz_zones"]:
            if math.hypot(z["x"] - lx, z["y"] - ly) < lr + z["r"] * 0.4:
                z["x"], z["y"], z["r"] = 200.0, 345.0, min(z["r"], 36.0)
                z["name"] = "Khu Cấm Bay Bờ Tây NFZ"
    if mid == "urban_grid":
        for h in m["hills"]:
            h["name"] = f"Tòa tháp {h['name'].split('(')[0].strip()} ({int(h['h'])}m)"
    elif mid == "solar_farm":
        for h in m["hills"]:
            h["name"] = f"Trạm Inverter ({int(h['h'])}m)"
    return m


# Runtime registry for user-created custom missions (persisted in custom_missions.json)
def register_custom_mission(name: str, data: dict):
    """Register or update a custom mission cleanly without altering default missions."""
    import copy
    clean = copy.deepcopy(data)
    clean.setdefault("id", f"custom_{abs(hash(name)) % 100000}")
    clean.setdefault("default_map", "urban_grid")
    clean.setdefault("required_payload", "camera")
    clean.setdefault("home", (65.0, 375.0))
    clean.setdefault("geofence", (25.0, 25.0, 575.0, 425.0))
    clean.setdefault("default_rtl_alt", 45.0)
    clean.setdefault("time_limit_s", 210.0)
    clean.setdefault("default_wind", (2.0, -1.0))
    clean.setdefault("nfz_zones", [])
    clean.setdefault("hills", [])
    clean.setdefault("targets", [])
    clean.setdefault("brief", "Nhiệm vụ tùy chỉnh do người dùng thiết kế.")
    clean["home"] = tuple(clean["home"])
    clean["geofence"] = tuple(clean["geofence"])
    clean["default_wind"] = tuple(clean["default_wind"])
    clean["custom"] = True
    MISSIONS[name] = clean
    return clean
