# -*- coding: utf-8 -*-
"""Bilingual VI/EN string dictionary & presentation translator for CODE UAV TO PASS."""

import re

STRINGS = {
    "vi": {
        "step_nav": {3: "1. Nhiệm vụ", 5: "2. Địa hình", 4: "3. Thời tiết", 0: "4. Xưởng 3D", 1: "5. Bay 3D", 2: "6. Hộp đen"},
        "btn_settings": "Cài đặt",
        "btn_pause": "Dừng",
        "btn_reset": "Lại",
        "btn_panel_show": "Hiện bảng",
        "btn_panel_hide": "Thu bảng",
        "btn_sfx_on": "Loa",
        "btn_sfx_off": "Tắt",
        "wiz_m_tag": "CHIẾN DỊCH  •  BƯỚC 1 / 6",
        "wiz_m_title": "Chọn nhiệm vụ bay",
        "wiz_m_sub": "Chọn nhiệm vụ đầu tiên — bản đồ tiếp theo sẽ tự mở đường đua nếu chọn Đua Drone FPV.",
        "wiz_m_back": "← Trang mở màn",
        "wiz_m_next": "Tiếp theo: Địa hình / Map →",
        "wiz_map_tag": "CHIẾN DỊCH  •  BƯỚC 2 / 6",
        "wiz_map_title": "Chọn bản đồ & địa hình",
        "wiz_map_sub": "Mỗi bản đồ có địa hình, cây cối và công trình riêng; đường đua chỉ bật ở nhiệm vụ Đua Drone.",
        "wiz_map_back": "← Nhiệm vụ",
        "wiz_map_next": "Tiếp theo: Thời tiết →",
        "wiz_w_tag": "CHIẾN DỊCH  •  BƯỚC 3 / 6",
        "wiz_w_title": "Chọn thời tiết & thử thách vật lý",
        "wiz_w_sub": "Thời tiết tách biệt khỏi bầu trời và tác động trực tiếp tới gió, lực ép xuống và pin.",
        "wiz_w_back": "← Địa hình / Map",
        "wiz_w_next": "Tiếp theo: Xưởng 3D →",
        "hangar_step": "BƯỚC 4 / 6 • XƯỞNG 3D",
        "hangar_back": "← Thời tiết",
        "hangar_drones_lbl": "Drone phù hợp với nhiệm vụ",
        "hangar_custom_closed": "Tự lắp ráp (Tự build linh kiện)  ▾",
        "hangar_custom_open": "Tự lắp ráp (Ẩn linh kiện)  ▴",
        "hangar_deploy": "Bắt đầu bay 3D",
        "selected": "Đã chọn",
        "flight_obj_title": "Nhiệm vụ & Mục tiêu",
        "flight_tab_obj": "Mục tiêu",
        "flight_tab_cmd": "Lệnh && Scratch",
        "flight_cmds_lbl": "Bảng lệnh nhanh",
        "flight_blocks_lbl": "Lập trình Khối Bay (Scratch)",
        "flight_log_lbl": "Nhật ký chuyến bay",
        "bb_title": "Hộp Đen Chuyến Bay",
        "bb_back_flight": "← Quay lại bay",
        "bb_home": "Về trang mở màn",
        "bb_export": "Xuất CSV",
        "sky_auto": "tự động theo giờ máy",
        "sky_random": "ngẫu nhiên",
        "sky_manual": "chọn tay",
        "sky_note_fmt": "Thời tiết ảnh hưởng vật lý thật (tách riêng khỏi bầu trời). Bầu trời hiện tại: {env} ({mode}).",
        "maps": {
            "canyon": ("Hẻm Đá Đỏ", "Sa mạc • Tháp đá", "Sa mạc đất đỏ hẻm núi kiểu Monument Valley, tháp mesa xếp tầng & đá tảng khô."),
            "pine_valley": ("Thung Lũng Thông Xanh", "Rừng dày • Suối xanh", "Thung lũng núi cao phủ thông xanh tỷ lệ thực (9–16 m), dòng suối mát & hồ rừng."),
            "burn_forest": ("Cao Nguyên Dung Nham", "Núi lửa • Khe nham", "Đá bazan đen sẫm, khe dung nham rực sáng âm ỉ, 3 núi lửa & rừng cây cháy khô."),
            "coast_wind": ("Vịnh Biển & Đảo Gió", "Biển ngọc • Tuabin", "Vịnh biển xanh ngọc rộng lớn bao quanh bờ cát vàng, 5 tuabin gió & hải đăng đỏ trắng."),
            "urban_grid": ("Đô Thị Kiểm Tra", "Chuyên ngành • Cao ốc", "Khu đô thị ô bàn cờ kiểm tra hạ tầng: đại lộ nhựa, cụm cao ốc kính & sân đáp mái nhà."),
            "solar_farm": ("Điện Mặt Trời", "Chuyên ngành • Solar PV", "Nông trại pin mặt trời công nghiệp theo hàng lối rõ nét, trạm biến áp & cột truyền tải."),
        },
        "weather": {
            "clear": ("Thời tiết đẹp", "Dễ • Chuẩn", "Gió nhẹ ổn định, tầm nhìn quang đãng, tiêu hao pin chuẩn."),
            "windy": ("Gió mạnh", "Vừa • Bù gió", "Gió nền ×1.8 kèm giật chu kỳ; Drone phải nghiêng bù gió và tốn pin hơn."),
            "storm": ("Mưa bão", "Khó • Bão", "Mưa chéo 3D, sương mù dày, luồng ép xuống & hao +18% công suất pin."),
            "tornado": ("Lốc xoáy", "Cực khó • Xoáy", "Phễu lốc xoáy 3D di động tạo lực xoáy tiếp tuyến, hút tâm & nhiễu loạn mạnh."),
        },
        "bb_replay": "Phát lại",
        "bb_compare": "So sánh",
        "bb_export_pdf": "Xuất PDF",
        "bb_export_md": "Xuất MD",
        "hangar_compare": "So sánh UAV",
        "hangar_vectors": "Vector lực đẩy & CoG",
        "wiz_builder": "Tạo nhiệm vụ riêng",
        "sitl_label": "Bật cầu nối SITL / MAVLink UDP (127.0.0.1:14550/14551)",
        "sensor_noise_label": "Bật nhiễu cảm biến thực tế (IMU / Gyro / Baro / GPS / Mag)",
        "gamepad_label": "Hỗ trợ tay cầm điều khiển (XInput Mode 2)",
        "wiz_m_route_title": "Thứ tự mục tiêu",
        "wiz_m_route_desc": "H là điểm xuất phát. Các số cho biết thứ tự mục tiêu, đường nối chỉ mang tính minh họa.",
        "lbl_parts_hdr": "Linh kiện, Màu sơn & Biểu cảm",
        "part_frame": "Khung máy bay",
        "part_motor": "Động cơ + ESC",
        "part_prop": "Cánh quạt",
        "part_battery": "Pin LiPo",
        "part_payload": "Tải nhiệm vụ",
        "chk_spin": "Chạy thử quay cánh quạt trên bàn xoay 3D",
        "lbl_check_hdr": "Kiểm định & Hiệu suất Pin",
        "btn_exploded": "Tách tầng 3D",
        "btn_vectors": "Vector && CoG",
        "btn_anatomy": "Cấu tạo UAV",
        "btn_test_range": "Bay thử nghiệm",
        "hangar_deploy_fail": "Cấu hình chưa đạt chuẩn bay",
        "components_hdr": "LINH KIỆN ĐANG LẮP",
        "chk_technical": "Kỹ thuật · đường chân trời và liên kết",
        "btn_live_monitor": "Đồ thị trực tiếp  ↗",
        "cmd_takeoff": "[T] Cất cánh",
        "cmd_payload": "[F] Thực thi tải",
        "cmd_auto": "[G] Bay AUTO",
        "cmd_rtl": "[H] Về nhà RTL",
        "cmd_land": "[L] Hạ cánh",
        "cmd_hdg": "[C] Mũi FPV/MAP",
        "cmd_manual": "[M] GPS / Tự do",
        "cmd_fail": "[!] Thử lỗi Motor",
        "blk_takeoff": "+ Cất cánh",
        "blk_next": "+ Điểm kế",
        "blk_all": "+ Tất cả",
        "blk_payload": "+ Hành động",
        "blk_orbit": "+ Bay vòng",
        "blk_rtl": "+ Về tổ",
        "btn_run_blk": "▶ Chạy Khối",
        "btn_undo_blk": "↩ Lùi",
        "btn_clr_blk": "Xóa",
        "btn_lab": "Python / PID [F7]",
        "btn_map2d": "Bản đồ 2D",
        "keys_help": "<b>Phím tắt:</b> WASD/↑↓←→ (Ngang) • Space/Shift (Cao) • Q/E (Xoay) • <b>N</b> (Trời) • F (Tải) • 1-5 (Cam) • <b>Tab</b> (Ẩn bảng) • F7 Python/PID • F8 Tự động • F9 Cửa sổ nhẹ",
        "bb_header_title": "Hộp đen & Phân tích chuyến bay",
        "btn_refresh": "Làm mới",
        "btn_pid_steps": "PID từng đoạn",
        "kpi_duration": "Thời gian bay",
        "kpi_distance": "Quãng đường",
        "kpi_wh_km": "Hiệu suất năng lượng",
        "kpi_min_v": "Áp thấp nhất",
        "kpi_peak_i": "Dòng xả đỉnh",
        "kpi_alt_err": "Sai lệch Z max",
        "bb_tab_alt": "Độ cao && Pin",
        "bb_tab_att": "Tư thế && Vz",
        "bb_tab_mot": "Lực Motor",
        "bb_btn_home": "Về trang chủ",
        "bb_btn_cfg": "Đổi cấu hình (Xưởng 3D)",
        "bb_btn_fly_again": "Bay lại",
        "bb_live_item": "Chuyến hiện tại (Live)",
        "bat_curve_title": "Hiệu suất Pin theo khối lượng (P ∝ m^1.5)",
    },
    "en": {
        "step_nav": {3: "1. Mission", 5: "2. Map", 4: "3. Weather", 0: "4. Hangar", 1: "5. Flight", 2: "6. Blackbox"},
        "btn_settings": "Settings",
        "btn_pause": "Pause",
        "btn_reset": "Reset",
        "btn_panel_show": "Panel",
        "btn_panel_hide": "Hide",
        "btn_sfx_on": "SFX",
        "btn_sfx_off": "Mute",
        "wiz_m_tag": "CAMPAIGN  •  STEP 1 / 6",
        "wiz_m_title": "Select Flight Mission",
        "wiz_m_sub": "Choose a mission first — the closed racing circuit enables automatically only for FPV Drone Race.",
        "wiz_m_back": "← Title Screen",
        "wiz_m_next": "Next: Map / Terrain →",
        "wiz_map_tag": "CAMPAIGN  •  STEP 2 / 6",
        "wiz_map_title": "Select Map & Biome",
        "wiz_map_sub": "Each biome has distinct terrain, flora, and landmarks; race tracks appear only in Race mode.",
        "wiz_map_back": "← Mission",
        "wiz_map_next": "Next: Weather →",
        "wiz_w_tag": "CAMPAIGN  •  STEP 3 / 6",
        "wiz_w_title": "Select Weather & Physics",
        "wiz_w_sub": "Weather is decoupled from sky lighting and directly affects wind drag, sink, and battery power.",
        "wiz_w_back": "← Map / Terrain",
        "wiz_w_next": "Next: 3D Hangar →",
        "hangar_step": "STEP 4 / 6 • 3D HANGAR",
        "hangar_back": "← Weather",
        "hangar_drones_lbl": "Mission-Ready Drones",
        "hangar_custom_closed": "Custom Build (Show Parts)  ▾",
        "hangar_custom_open": "Custom Build (Hide Parts)  ▴",
        "hangar_deploy": "Launch 3D Flight",
        "selected": "Selected",
        "flight_obj_title": "Mission & Objectives",
        "flight_tab_obj": "Targets",
        "flight_tab_cmd": "Controls && Scratch",
        "flight_cmds_lbl": "Quick Commands",
        "flight_blocks_lbl": "Visual Flight Blocks",
        "flight_log_lbl": "Flight Event Log",
        "bb_title": "Flight Blackbox",
        "bb_back_flight": "← Resume Flight",
        "bb_home": "Title Screen",
        "bb_export": "Export CSV",
        "sky_auto": "auto from PC clock",
        "sky_random": "random",
        "sky_manual": "manual",
        "sky_note_fmt": "Weather applies real flight physics (separate from sky). Current sky: {env} ({mode}).",
        "maps": {
            "canyon": ("Red Rock Canyon", "Desert • Mesas", "Monument Valley terracotta canyon, stratified mesas, ripples & desert boulders."),
            "pine_valley": ("Pine Valley", "Forest • River", "Alpine valley with real-scale pines (9–16 m), winding sparkling river & lake."),
            "burn_forest": ("Volcanic Highlands", "Volcano • Lava", "Dark basalt slabs, glowing molten lava fissures, 3 volcanoes & charred deadwood."),
            "coast_wind": ("Wind Bay & Lighthouse", "Bay • Turbines", "Wide turquoise bay ringed by golden sand, 5 wind turbines & striped lighthouse."),
            "urban_grid": ("Urban Inspection Grid", "Industrial • Towers", "City grid with asphalt avenues, glass skyscrapers, rooftop helipads & radar tower."),
            "solar_farm": ("Solar PV Farm", "Industrial • Solar", "Utility-scale solar array rows, service roads, inverter substation & wind turbines."),
        },
        "weather": {
            "clear": ("Clear Sky", "Easy • Calm", "Steady light breeze, crisp visibility, baseline battery draw."),
            "windy": ("Strong Wind", "Medium • Gusts", "1.8× base wind with gusts; drone banks harder and drains more battery."),
            "storm": ("Storm", "Hard • Rain", "3D slanted rain, thick haze, downdraft sink & +18% power draw."),
            "tornado": ("Tornado", "Extreme • Vortex", "Moving 3D vortex funnel applying tangential swirl, pull & turbulence."),
        },
        "bb_replay": "Replay",
        "bb_compare": "Compare",
        "bb_export_pdf": "Export PDF",
        "bb_export_md": "Export MD",
        "hangar_compare": "Compare UAVs",
        "hangar_vectors": "Thrust & CoG Vectors",
        "wiz_builder": "Custom Mission",
        "sitl_label": "Enable SITL / MAVLink UDP Bridge (127.0.0.1:14550/14551)",
        "sensor_noise_label": "Enable realistic sensor noise (IMU / Gyro / Baro / GPS / Mag)",
        "gamepad_label": "Enable Gamepad / RC Controller (XInput Mode 2)",
        "wiz_m_route_title": "Target Sequence",
        "wiz_m_route_desc": "H is the takeoff pad. Numbers show target order; straight segments are illustrative only.",
        "lbl_parts_hdr": "Components, Livery & Face",
        "part_frame": "Airframe",
        "part_motor": "Motor + ESC",
        "part_prop": "Propeller",
        "part_battery": "LiPo Battery",
        "part_payload": "Payload",
        "chk_spin": "Test-spin propellers on 3D turntable",
        "lbl_check_hdr": "Validation & Battery Curve",
        "btn_exploded": "Exploded 3D",
        "btn_vectors": "Thrust && CoG",
        "btn_anatomy": "UAV Anatomy",
        "btn_test_range": "Test Range",
        "hangar_deploy_fail": "Build Failed Checks",
        "components_hdr": "INSTALLED PARTS",
        "chk_technical": "Technical · artificial horizon & link",
        "btn_live_monitor": "Live Telemetry  ↗",
        "cmd_takeoff": "[T] Takeoff",
        "cmd_payload": "[F] Payload",
        "cmd_auto": "[G] Fly AUTO",
        "cmd_rtl": "[H] Return RTL",
        "cmd_land": "[L] Land",
        "cmd_hdg": "[C] FPV/MAP",
        "cmd_manual": "[M] GPS / Free",
        "cmd_fail": "[!] Motor Fail",
        "blk_takeoff": "+ Takeoff",
        "blk_next": "+ Next Tgt",
        "blk_all": "+ All Tgts",
        "blk_payload": "+ Payload",
        "blk_orbit": "+ Orbit",
        "blk_rtl": "+ Home RTL",
        "btn_run_blk": "▶ Run Blocks",
        "btn_undo_blk": "↩ Undo",
        "btn_clr_blk": "Clear",
        "btn_lab": "Python / PID [F7]",
        "btn_map2d": "2D Map",
        "keys_help": "<b>Keys:</b> WASD/Arrows (Move) • Space/Shift (Alt) • Q/E (Yaw) • <b>N</b> (Sky) • F (Payload) • 1-5 (Cam) • <b>Tab</b> (Panel) • F7 Python/PID • F8 Auto-LOD • F9 Compact",
        "bb_header_title": "Flight Blackbox & Analysis",
        "btn_refresh": "Refresh",
        "btn_pid_steps": "PID Segments",
        "kpi_duration": "Flight Time",
        "kpi_distance": "Distance",
        "kpi_wh_km": "Energy Efficiency",
        "kpi_min_v": "Min Voltage",
        "kpi_peak_i": "Peak Current",
        "kpi_alt_err": "Max Alt Error",
        "bb_tab_alt": "Alt && Battery",
        "bb_tab_att": "Attitude && Vz",
        "bb_tab_mot": "Motor Thrust",
        "bb_btn_home": "Title Screen",
        "bb_btn_cfg": "Change Build (3D Hangar)",
        "bb_btn_fly_again": "Fly Again",
        "bb_live_item": "Current Flight (Live)",
        "bat_curve_title": "Battery Endurance vs Mass (P ∝ m^1.5)",
    },
}


def tr(lang: str, key: str, default: str = "") -> str:
    d = STRINGS.get("en" if lang == "en" else "vi", STRINGS["vi"])
    return d.get(key, default)


def map_text(lang: str, map_id: str, fallback_tuple):
    d = STRINGS.get("en" if lang == "en" else "vi", STRINGS["vi"])
    return d.get("maps", {}).get(map_id, fallback_tuple)


def weather_text(lang: str, weather_id: str, fallback_tuple):
    d = STRINGS.get("en" if lang == "en" else "vi", STRINGS["vi"])
    return d.get("weather", {}).get(weather_id, fallback_tuple)


_MISSIONS_EN = {
    "Nhiệm vụ 4: Đua Drone FPV — Vượt Cổng Tốc Độ": (
        "Mission 4: FPV Drone Race — Speed Gates",
        "Race a 5\" FPV drone through 5 illuminated gates. Hold course and altitude through each gate center.",
    ),
    "Nhiệm vụ 1: Trinh sát & Cứu nạn (SAR)": (
        "Mission 1: Search & Rescue Recon (SAR)",
        "Mount AI Camera. Higher altitude widens scan FOV but drains more climb power and catches stronger wind.",
    ),
    "Nhiệm vụ 2: Tiếp tế Y tế vượt đồi & gió": (
        "Mission 2: Medical Airlift over Hills & Wind",
        "Mount Medical Crate (1.4 kg). Clear high terrain (>=55 m), descend <15 m to drop cargo, then return home.",
    ),
    "Nhiệm vụ 3: Chữa cháy Rừng Đa điểm": (
        "Mission 3: Multi-Point Forest Firefighting",
        "Mount Water Tank (3.2 kg). Spray below 12 m to extinguish fires; aircraft gets lighter as water drains.",
    ),
    "Nhiệm vụ 5: Tuần tra VTOL & Quay Phim 4K": (
        "Mission 5: VTOL Patrol & 4K Filming",
        "Fly a 4+1 VTOL Fixed-Wing or Cinewhoop to capture 4K footage across 3 key infrastructure sites.",
    ),
}

_PARTS_EN = {
    # Frames
    "Quad-450 (4 trục)": "Quad-450 (4-rotor)",
    "Hexa-680 (6 trục)": "Hexa-680 (6-rotor)",
    "Octo-900 (8 trục)": "Octo-900 (8-rotor)",
    "FPV Racing 5\" (Drone Đua 4 trục)": "FPV Racing 5\" (4-rotor Racer)",
    "Cinewhoop 3.5\" (Drone Quay Ducted)": "Cinewhoop 3.5\" (Ducted Cinema)",
    "VTOL Fixed-Wing (UAV Cánh bằng 4+1)": "VTOL Fixed-Wing (4+1 Hybrid)",
    # Frame nicknames
    "Bọ Rùa Quad": "Ladybug Quad",
    "Đom Đóm Hexa": "Firefly Hexa",
    "Phượng Hoàng Octo": "Phoenix Octo",
    "Chuồn Chuồn FPV": "Dragonfly FPV",
    "Ong Bầu Cine": "Bumblebee Cine",
    "Hải Âu VTOL": "Seagull VTOL",
    # Props
    "9x4.5 inch (Nhẹ, nhanh)": "9x4.5 in (Light, Agile)",
    "12x5.5 inch (Cân bằng)": "12x5.5 in (Balanced)",
    "15x5.5 inch (Sức nâng lớn)": "15x5.5 in (Heavy Lift)",
    "3.5 inch Ducted (Êm, bảo vệ cánh)": "3.5 in Ducted (Quiet, Guarded)",
    "5x4.3 inch Tri-Blade (Đua FPV)": "5x4.3 in Tri-Blade (FPV Race)",
    # Batteries
    "4S 2200mAh 12C (0.24 kg - Xả yếu)": "4S 2200mAh 12C (0.24 kg - Low C)",
    "4S 1500mAh 100C (0.18 kg - Đua FPV)": "4S 1500mAh 100C (0.18 kg - FPV Race)",
    # Payloads
    "Camera Quang-Nhiệt AI (0.25 kg)": "AI EO/Thermal Camera (0.25 kg)",
    "Kiện hàng Cứu trợ Y tế (1.40 kg)": "Medical Relief Crate (1.40 kg)",
    "Bình Phun Chữa Cháy (3.20 kg)": "Firefighting Water Tank (3.20 kg)",
    "Camera FPV 4K + LED Đua (0.11 kg)": "4K FPV Camera + Race LEDs (0.11 kg)",
    "Gimbal Điện Ảnh 4K Pro (0.38 kg)": "4K Pro Cinema Gimbal (0.38 kg)",
    # Presets
    "Mẫu 4: Drone Đua FPV 5\" (Tốc độ)": "Preset 4: 5\" FPV Race Drone (Speed)",
    "Mẫu 1: Trinh sát SAR (Quad)": "Preset 1: SAR Recon (Quad-450)",
    "Mẫu 2: Tiếp tế Y tế (Hexa Dự phòng)": "Preset 2: Medical Airlift (Hexa N-1)",
    "Mẫu 3: Chữa cháy Đa điểm (Octo)": "Preset 3: Firefighting Heavy (Octo)",
    "Mẫu 5: UAV Cánh bằng VTOL (Tuần tra xa)": "Preset 5: VTOL Fixed-Wing (Long Range)",
    # Mission Drone Choices
    "Chuồn Chuồn FPV 5\"": "Dragonfly FPV 5\"",
    "Ong Bầu Cine 3.5\"": "Bumblebee Cine 3.5\"",
    "Bọ Rùa Đua 4S": "Ladybug Racer 4S",
    "Bọ Rùa Quad SAR": "Ladybug Quad SAR",
    "Đom Đóm Hexa SAR": "Firefly Hexa SAR",
    "Hải Âu VTOL SAR": "Seagull VTOL SAR",
    "Đom Đóm Hexa Y tế": "Firefly Medical Hexa",
    "Phượng Hoàng Cargo": "Phoenix Heavy Cargo",
    "Phượng Hoàng Octo": "Phoenix Octo Fire",
    "Đom Đóm Cứu Hỏa": "Firefly Fire Hexa",
    "Hải Âu VTOL 4+1": "Seagull VTOL 4+1",
    "Ong Bầu Cine 4K": "Bumblebee Cine 4K",
    "Đom Đóm Quay Phim": "Firefly Cinema Hexa",
    # Face styles
    "Kính Phi Công": "Pilot Visor",
    "Kỹ Sư": "Engineer",
    "Mắt Cười": "Happy Eyes",
    "Ngôi Sao": "Starlight",
}

_ACTIONS_EN = {
    "VƯỢT CỔNG": "FLY GATE",
    "QUÉT CAMERA": "CAMERA SCAN",
    "BAY QUA": "FLY OVER",
    "THẢ HÀNG": "DROP CARGO",
    "PHUN NƯỚC": "WATER SPRAY",
    "QUAY 4K": "4K FILM",
}

_TARGETS_EN = {
    "Cổng 1 (Khởi động)": "Gate 1 (Launch)",
    "Cổng 2 (Khúc cua Bắc)": "Gate 2 (North Turn)",
    "Cổng 3 (Đỉnh thung lũng)": "Gate 3 (Valley Crest)",
    "Cổng 3 (Hẻm Mesa Bắc)": "Gate 3 (North Mesa)",
    "Cổng 3 (Chóp Núi Lửa)": "Gate 3 (Volcano Peak)",
    "Cổng 3 (Dãy Tuabin)": "Gate 3 (Turbine Row)",
    "Cổng 4 (Vượt hồ xanh)": "Gate 4 (Lake Crossing)",
    "Cổng 4 (Khúc cua Đá Đỏ)": "Gate 4 (Red Rock Bend)",
    "Cổng 4 (Vượt khe nham)": "Gate 4 (Lava Fissure)",
    "Cổng 4 (Vượt vịnh biển)": "Gate 4 (Bay Crossing)",
    "Cổng 5 (Về đích)": "Gate 5 (Finish)",
    "Vùng nghi vấn A": "Search Zone A",
    "Vùng nghi vấn B": "Search Zone B",
    "Vùng nghi vấn C": "Search Zone C",
    "Đỉnh đèo (Bay vượt)": "Mountain Pass (Flyover)",
    "Trạm Y tế Bản": "Village Medical Post",
    "Đám cháy 1": "Wildfire 1",
    "Đám cháy 2": "Wildfire 2",
    "Trạm Điện Gió": "Wind Farm Station",
    "Hồ Núi Xanh": "Alpine Lake",
    "Tháp Phát Sóng": "Broadcast Tower",
    "Mũi Hải Đăng": "Lighthouse Point",
    "Bờ Đá Phía Nam": "South Rocky Coast",
    "Tháp Đá Phía Đông": "East Rock Spire",
    "Hẻm Mesa Nam": "South Mesa Canyon",
    "Miệng Nham Bắc": "North Lava Vent",
    "Đồi Tro Phía Nam": "South Ash Ridge",
}

_PAYLOAD_TYPES_EN = {
    "camera": "AI Camera",
    "cargo": "Medical Crate (1.4 kg)",
    "sprayer": "Water Tank (3.2 kg)",
    "fpv_cam": "4K FPV Camera (sim)",
    "cinema_cam": "4K Pro Gimbal (sim)",
}

_PAYLOAD_TYPES_VI = {
    "camera": "Camera AI",
    "cargo": "Hàng cứu trợ (1.4kg)",
    "sprayer": "Bình phun nước (3.2kg)",
    "fpv_cam": "Camera FPV 4K (mô phỏng)",
    "cinema_cam": "Gimbal 4K Pro (mô phỏng)",
}

_LANDING_Q_EN = {
    "ĐÁP MƯỢT": "SMOOTH",
    "ĐÁP CHUẨN": "GOOD",
    "HƠI MẠNH": "FIRM",
    "HARD LANDING": "HARD LANDING",
}

_CHECK_TITLES_EN = {
    "1. Tương thích Cơ-Điện-Nhiệt": "1. Mechanical-Electrical-Thermal Fit",
    "2. Tỷ lệ Lực đẩy / Trọng lượng (TWR)": "2. Thrust-to-Weight Ratio (TWR)",
    "3. An toàn Dòng xả Pin & ESC": "3. Battery & ESC Current Safety",
    "4. Công suất Phi tuyến (P ∝ m^1.5)": "4. Nonlinear Hover Power (P ∝ m^1.5)",
    "5. Dự phòng Hỏng 1 Motor": "5. N-1 Motor Failure Redundancy",
}


def mission_display(lang: str, name: str, fallback_brief: str = ""):
    if lang != "en":
        return name, fallback_brief
    hit = _MISSIONS_EN.get(name)
    if hit:
        return hit[0], hit[1]
    return name, fallback_brief


def part_display(lang: str, name: str) -> str:
    if lang != "en" or not isinstance(name, str):
        return name
    return _PARTS_EN.get(name, name)


def action_display(lang: str, action: str) -> str:
    if lang != "en" or not isinstance(action, str):
        return action
    return _ACTIONS_EN.get(action, action)


def target_display(lang: str, name: str) -> str:
    if lang != "en" or not isinstance(name, str):
        return name
    return _TARGETS_EN.get(name, name)


def payload_type_display(lang: str, ptype: str) -> str:
    tbl = _PAYLOAD_TYPES_EN if lang == "en" else _PAYLOAD_TYPES_VI
    return tbl.get(ptype, ptype)


def landing_quality_display(lang: str, quality: str) -> str:
    if lang != "en" or not quality:
        return quality
    return _LANDING_Q_EN.get(quality, quality)


def check_display(lang: str, title: str, desc: str):
    if lang != "en":
        return title, desc
    t_en = _CHECK_TITLES_EN.get(title, title)
    d = desc
    repls = (
        ("Khớp cánh ", "Prop "),
        (", Pin ", ", Battery "),
        ("Cánh ", "Prop "),
        (" vượt cỡ khung tối đa ", " exceeds frame max "),
        ("Pin ", "Battery "),
        (" ngoài dải motor ", " outside motor range "),
        ("Quá nhiệt motor (KV×D=", "Motor thermal overload (KV×D="),
        ("Không đủ dư lực bay", "Insufficient thrust margin"),
        ("1.3-1.8: Bay yếu khi gió mạnh", "1.3–1.8: Sluggish in strong wind"),
        ("Ga treo ", "Hover Thr "),
        ("Tải đĩa ", "Disk Load "),
        ("Giới hạn ", "Limit "),
        ("Thời gian bay ngắn: ", "Short endurance: "),
        ("Bay ~", "Est. ~"),
        (" phút", " min"),
        ("VTOL 4+1 chỉ dự phòng khi bay hành trình cánh bằng (hover 4 rotor sẽ rơi)",
         "4+1 VTOL has redundancy only in fixed-wing cruise (hover failure causes crash)"),
        ("Quad 4 trục không có dự phòng (Hỏng 1 motor sẽ rơi)",
         "4-rotor Quad has no N-1 redundancy (single motor failure causes crash)"),
        ("Không đủ lết về", "Insufficient margin for safe return"),
        ("Sống sót khi mất 1 motor", "Survives single-motor failure"),
    )
    for src, dst in repls:
        d = d.replace(src, dst)
    return t_en, d


def _replace_targets_en(text: str) -> str:
    for vi, en in _TARGETS_EN.items():
        if vi in text:
            text = text.replace(vi, en)
    return text


def log_display(lang: str, line: str) -> str:
    """Translate runtime simulator logs, crash/fail reasons, and Blackbox advice to EN without mutating internal keys."""
    if lang != "en" or not isinstance(line, str) or not line:
        return line
    prefix = ""
    body = line
    m_ts = re.match(r"^(\[\d+\.\d+s\]\s*)(.*)$", line)
    if m_ts:
        prefix, body = m_ts.group(1), m_ts.group(2)

    body = _replace_targets_en(body)

    # Exact & pattern translations for simulator events, crash reasons, and Blackbox advice
    exact = {
        "Bãi thử • lưới 10 m • không gió • không giới hạn thời gian":
            "Test Range • 10 m grid • calm wind • unlimited time",
        "TẠM DỪNG (PAUSED): Nhấn [Esc] hoặc [P] để bay tiếp.":
            "PAUSED: Press [Esc] or [P] to resume flight.",
        "TIẾP TỤC NHIỆM VỤ!": "MISSION RESUMED!",
        "Không thể xóa Waypoint khi đang bay AUTO!": "Cannot clear waypoints during AUTO flight!",
        "Đã xóa danh sách Waypoint.": "Cleared waypoint list.",
        "PRE-ARM PASS -> Động cơ đã ARM.": "PRE-ARM PASS -> Motors ARMED.",
        "KHÓA AN TOÀN: Không được phép DISARM khi UAV đang ở trên không!":
            "SAFETY LOCK: Cannot DISARM while airborne!",
        "Đã DISARM động cơ an toàn trên mặt đất.": "Motors safely DISARMED on ground.",
        "Chuyển chế độ AUTO: Cất cánh thực hiện lộ trình tự động.":
            "AUTO mode engaged: Taking off on autonomous route.",
        "Chế độ LAND: Hạ cánh tại chỗ.": "LAND mode: Descending to land in place.",
        "Chỉ có thể giả lập hỏng 1 motor khi UAV đang bay trên không.":
            "Motor failure can only be injected while airborne.",
        "HẾT GIỜ: Đã quá thời gian thực hiện nhiệm vụ!": "TIME EXPIRED: Mission time limit reached!",
        "CẢNH BÁO LỐC XOÁY: Drone bị cuốn vào rìa phễu xoáy!":
            "VORTEX WARNING: Drone caught in tornado funnel edge!",
        "RTL Pha 3: Đã về đỉnh HOME -> Hạ cánh êm.": "RTL Phase 3: Over HOME pad -> Smooth descent.",
        "Hoàn tất toàn bộ Waypoints -> Tự kích hoạt Smart RTL về căn cứ.":
            "All waypoints completed -> Auto-engaging Smart RTL.",
        "GEOFENCE CẢNH BÁO: Chạm rào ảo -> Chuyển LOITER!":
            "GEOFENCE WARNING: Boundary reached -> Holding LOITER!",
        "CẢNH BÁO ĐỎ: UAV đang xâm nhập VÙNG CẤM BAY (NFZ)! (-100đ) Hãy lái ra ngay!":
            "RED ALERT: Entered NO-FLY ZONE (NFZ)! (-100 pts) Exit immediately!",
        "Đã hạ cánh chạm đất -> Tự động DISARM.": "Touchdown detected -> Auto-DISARMED.",
        "Đã xong mọi mục tiêu! Hãy bay về bãi đáp H rồi hạ cánh [L] hoặc bấm [H] để Smart RTL hoàn thành!":
            "All targets cleared! Return to pad H and land [L] or press [H] for Smart RTL!",
        "Chưa đủ 2 s giữ độ cao đặt để đánh giá PID.":
            "Fewer than 2 s of steady altitude hold to score PID.",
        "Phát hiện hạ cánh mạnh.": "Hard landing detected.",
        "TWR dưới 1,8. Kiểm tra lực đẩy và tải.": "TWR below 1.8. Check propulsion and payload.",
        "Đang ghi dữ liệu chuyến bay...": "Recording flight telemetry...",
        "Không có nhận xét.": "No remarks.",
        "Đã thả hàng!": "Cargo dropped!",
        "Đã phun nước!": "Water sprayed!",
        "Camera AI đã chụp quét!": "AI Camera scan captured!",
        "Hãy cất cánh [T] trước khi kích hoạt tải.": "Take off [T] before triggering payload.",
        "Kiện hàng đã được thả trước đó.": "Cargo crate was already dropped.",
        "Phải hạ độ cao < 16m mới được thả hàng!": "Descend below 16 m to drop cargo!",
        "Bình phun đã hết nước.": "Water tank is empty.",
        "Phải hạ độ cao < 15m để phun dập lửa!": "Descend below 15 m to spray water!",
        "Đang bay AUTO.": "Flying AUTO.",
        "Chưa có Waypoint.": "No waypoints loaded.",
    }
    if body in exact:
        return prefix + exact[body]

    # Ordered phrase substitutions for dynamic formatted logs & advice
    subs = (
        ("Khởi tạo ", "Initialized "),
        (" sẵn sàng tự lái. Nhấn [T] để cất cánh!", " ready for manual flight. Press [T] to take off!"),
        ("HOÀN THÀNH NHIỆM VỤ! Điểm:", "MISSION COMPLETE! Score:"),
        (" | Hạng [", " | Grade ["),
        ("Chế độ hướng lái: THEO MŨI FPV", "Heading mode: FPV NOSE"),
        ("Chế độ hướng lái: THEO BẢN ĐỒ", "Heading mode: MAP NORTH"),
        ("Chế độ lái tay: ", "Manual mode: "),
        ("Biên dịch ", "Compiled "),
        (" khối lệnh -> ", " blocks -> "),
        (" điểm bay A*!", " A* waypoints!"),
        ("CẢNH BÁO A*: ", "A* WARNING: "),
        ("Đã lập lộ trình Grid A* gồm ", "Planned Grid A* route with "),
        (" điểm né NFZ.", " NFZ-safe waypoints."),
        ("Thêm Waypoint ", "Added Waypoint "),
        ("CẤT CÁNH TỰ LÁI (", "MANUAL TAKEOFF ("),
        (" — WASD/↑↓←→: Bay ngang | Space/Shift: Cao | Q/E: Xoay | F: Tải",
         " — WASD/Arrows: Move | Space/Shift: Alt | Q/E: Yaw | F: Payload"),
        ("PHI CÔNG TIẾP QUẢN (", "PILOT TAKEOVER ("),
        ("): Chuyển sang điều khiển tay!", "): Switched to manual control!"),
        ("Chế độ LOITER: Giữ vị trí GPS tại ", "LOITER mode: Holding GPS position at "),
        ("Bị vây kín bởi NFZ -> Hạ cánh khẩn tại chỗ để tránh xâm phạm NFZ!",
         "Boxed in by NFZ -> Emergency landing in place to avoid NFZ violation!"),
        ("Pha 1 leo lên ", "Phase 1 climbing to "),
        (", về qua ", ", returning via "),
        (" điểm A*.", " A* waypoints."),
        ("Lệnh người điều khiển", "Pilot command"),
        ("Hỏng 1 Motor - Degraded Safe Mode", "Single Motor Failure - Degraded Safe Mode"),
        ("VA CHẠM TÁN THÔNG", "COLLISION WITH PINE CANOPY"),
        ("VA CHẠM TÁN CÂY", "COLLISION WITH TREE CANOPY"),
        ("VA CHẠM THÂN CÂY", "COLLISION WITH TREE TRUNK"),
        ("VA CHẠM ĐÁ TẢNG", "COLLISION WITH BOULDER"),
        ("VA CHẠM ĐỊA HÌNH/ĐÁ", "TERRAIN/ROCK IMPACT"),
        ("VA CHẠM ", "COLLISION WITH "),
        (" ở độ cao ", " at altitude "),
        ("cây cao ", "tree "),
        ("đá cao ", "rock "),
        ("công trình cao ", "structure "),
        ("vỏ 0%", "hull 0%"),
        ("-> Bị bật ngược!", "-> Rebounded!"),
        ("% vỏ |", "% hull |"),
        ("đ | còn ", " pts | remaining "),
        ("NUDGE: dịch ", "NUDGE: offset "),
        ("-> z_đặt=", "-> target_z="),
        ("Từ chối thả hàng: Độ cao ", "Drop denied: Altitude "),
        (" (Hãy hạ thấp bằng Shift)!", " (Descend with Shift)!"),
        ("THẢ TRÚNG ĐÍCH ", "CARGO HIT "),
        ("ĐÃ THẢ KIỆN HÀNG ", "CARGO DROPPED "),
        ("Khối lượng: ", "Mass: "),
        ("Từ chối phun: Độ cao ", "Spray denied: Altitude "),
        ("ĐÃ DẬP TẮT HOÀN TOÀN ", "EXTINGUISHED "),
        ("Nước còn: ", "Water left: "),
        ("Đang phun dập ", "Spraying "),
        ("ĐÃ XẢ PHUN ", "WATER SPRAYED "),
        ("nước).", "water)."),
        ("Camera AI quét hoàn tất ", "AI Camera scan complete: "),
        ("Camera AI quét ", "AI Camera scanning "),
        ("Camera AI chụp ảnh vùng ", "AI Camera snapped area "),
        ("Bán kính ", "Radius "),
        ("KHẨN CẤP: ", "EMERGENCY: "),
        ("HỎNG 1 MOTOR TRÊN KHUNG ", "MOTOR FAILURE ON FRAME "),
        ("(Mất cân bằng moment khi bay treo)", "(Hover torque imbalance)"),
        ("-> Rơi tự do!", "-> Free fall!"),
        ("HỎNG 1 MOTOR & ", "MOTOR FAILURE & "),
        ("-> Mất độ cao!", "-> Loss of altitude!"),
        ("CẢNH BÁO ĐỎ: Mất 1 Motor! Chuyển DEGRADED SAFE MODE (Nghiêng ≤15°) — Tự lái về [H] hoặc bấm [H] để Smart RTL!",
         "RED ALERT: 1 Motor Lost! DEGRADED SAFE MODE (Tilt ≤15°) — Fly home or press [H] for Smart RTL!"),
        ("CẢNH BÁO ĐỎ: Mất 1 Motor! Chuyển DEGRADED SAFE MODE (Nghiêng ≤15°) & Smart RTL.",
         "RED ALERT: 1 Motor Lost! DEGRADED SAFE MODE (Tilt ≤15°) & Smart RTL engaged."),
        ("RTL Pha 2: Đã đạt ", "RTL Phase 2: Reached "),
        (" -> Bay ngang theo Grid A* về HOME.", " -> Cruising on A* route to HOME."),
        ("Đang phun nước dập ", "Spraying water on "),
        ("ĐÃ VƯỢT MỤC TIÊU ", "CLEARED TARGET "),
        ("VƯỢT CỔNG ", "PASSED GATE "),
        ("HOÀN THÀNH QUAY/QUÉT ", "COMPLETED SCAN/FILM "),
        ("CẢNH BÁO: HARD LANDING", "WARNING: HARD LANDING"),
        ("ĐÁP CÁNH MƯỢT ", "SMOOTH LANDING "),
        ("ĐÁP CÁNH CHUẨN ", "GOOD LANDING "),
        ("Thưởng +", "Bonus +"),
        ("đ).", " pts)."),
        ("đ)!", " pts)!"),
        ("đ.", " pts."),
        ("Chưa về bãi đáp H (cách ", "Not on pad H (distance "),
        (")! Hãy cất cánh [T] bay về H để hoàn thành nhiệm vụ.", ")! Take off [T] and return to H to finish."),
        ("CẢNH BÁO PIN YẾU: Sụt áp ", "LOW BATTERY: Voltage sag "),
        ("SẬP ÁP PIN LiPo ", "LiPo VOLTAGE CUTOFF "),
        ("-> Mất nguồn trên không!", "-> Mid-air power loss!"),
        ("SỰ CỐ: ", "INCIDENT: "),
        ("Điện áp từng sụt xuống ", "Voltage sagged to "),
        (" -> Đổi pin C-Rating cao hơn hoặc giảm tải.", " -> Use higher C-rating LiPo or lighter payload."),
        ("Đoạn cuối leo lên đến ", "Final climb step to "),
        ("Đoạn cuối hạ xuống đến ", "Final descent step to "),
        ("Đoạn cuối ", "Final segment "),
        (" đến ", " to "),
        ("vượt mức ", "overshoot "),
        ("ổn định ", "settling "),
        ("sai số cuối ", "steady-state error "),
        ("RMSE độ cao toàn chuyến ", "Full-flight altitude RMSE "),
        ("Vượt ngưỡng ", "Exceeded limit "),
    )
    for src, dst in subs:
        body = body.replace(src, dst)
    for vi_act, en_act in _ACTIONS_EN.items():
        body = body.replace(f"[{vi_act}]", f"[{en_act}]")
    return prefix + body
