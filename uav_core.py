# -*- coding: utf-8 -*-
"""
uav_core.py — Lõi tính toán Thiết kế (Sizing), Bộ điều khiển PID,
Động lực học 2.5D ghép kênh góc nghiêng, Lái tay 4 kênh (POS_HOLD / STABILIZE),
Pin LiPo (Voltage Sag) & Máy trạng thái bay.
"""

import math
from trees import boulders_for, forest_for, hill_height_at, obstacles_for, ARM_LENGTHS, UAV_SCALE
import random
import time
from catalog import (
    AIR_DENSITY_ALT_COEFF,
    BATTERIES,
    CELL_CUTOFF_V,
    CELL_FULL_V,
    CELL_LOW_V,
    CELL_NOMINAL_V,
    FRAMES,
    GRAVITY,
    HOVER_POWER_KP,
    MAPS,
    MAX_SAFE_LAND_VS_MPS,
    MAX_TILT_DEGRADED_DEG,
    MAX_TILT_NORMAL_DEG,
    MISSIONS,
    MOTORS,
    PAYLOADS,
    PROPS,
    THERMAL_KV_PROP_LIMIT,
    TWR_DEGRADED_MIN,
    TWR_MIN_TAKEOFF,
    TWR_SAFE_STANDARD,
    WEATHER_PRESETS,
    resolve_mission_for_map,
)
from path_planner import (
    line_clear_of_nfz,
    path_length_m,
    plan_astar_path,
    point_in_obstacle,
    segment_intersects_circle,
)


def _clamp(val, lo, hi):
    if not math.isfinite(val):
        return 0.0 if lo <= 0.0 <= hi else lo
    return max(lo, min(hi, val))


class PIDController:
    """Bộ điều khiển PID phản hồi độ cao có Anti-Windup và chuẩn hóa bước thời gian dt."""

    def __init__(self, kp=0.22, ki=0.06, kd=0.14, i_limit=0.25):
        self.kp = kp
        self.ki = ki
        self.kd = kd
        self.i_limit = i_limit
        self.integral = 0.0
        self.prev_error = 0.0
        self.last_measurement = None
        self.d_rate = 0.
        self.last_time = time.perf_counter()

    def reset(self):
        self.integral = 0.0
        self.prev_error = 0.0
        self.last_measurement = None
        self.d_rate = 0.
        self.last_time = time.perf_counter()

    def compute(self, target_alt, measured_alt, hover_throttle, dt=None):
        now = time.perf_counter()
        if dt is None:
            dt = min(now - self.last_time, 0.1)
        else:
            dt = min(max(dt, 1e-4), 0.1)
        self.last_time = now
        if dt <= 1e-4:
            return max(0.0, min(1.0, hover_throttle))

        error = target_alt - measured_alt
        # Tích phân có kẹp trần (Anti-Windup Clamping)
        self.integral = max(-self.i_limit, min(self.i_limit, self.integral + error * dt))
        # Differentiate the measured altitude to avoid setpoint kick.
        raw = 0. if self.last_measurement is None else (self.last_measurement-measured_alt)/dt
        self.last_measurement = measured_alt
        self.d_rate += dt/(.035+dt)*(raw-self.d_rate)
        derivative = self.d_rate
        self.prev_error = error

        output = hover_throttle + (self.kp * error) + (self.ki * self.integral) + (self.kd * derivative)
        return max(0.0, min(1.0, output))


def _actuator_hover_power_w(total_mass_kg: float, num_motors: int, prop_diam_in: float, rho: float = 1.225, eta: float = 0.68) -> float:
    """Actuator Disk Momentum Theory: P_hover = (m*g)^1.5 / (eta * sqrt(2 * rho * A_total))."""
    r_m = max(0.03, float(prop_diam_in) * 0.0127)
    area_m2 = max(0.01, float(num_motors) * math.pi * r_m * r_m)
    thrust_n = max(0.1, float(total_mass_kg) * GRAVITY)
    return (thrust_n ** 1.5) / (eta * math.sqrt(2.0 * rho * area_m2))


def _bldc_voltage_scales(motor: dict, cells: int):
    """Physical BLDC + fixed-pitch prop scaling relative to motor's nominal rated cell voltage.

    Under winding resistance load: omega ~ (V / V_ref)^0.75 -> Thrust ~ omega^2 ~ (V / V_ref)^1.50,
    Electrical current I = P / (eta * V) ~ omega^3 / V ~ (V / V_ref)^1.30.
    """
    s_ref = max(3.0, 0.5 * (float(motor["s_min"]) + float(motor["s_max"])))
    v_ratio = max(0.4, float(cells) / s_ref)
    return v_ratio ** 1.50, v_ratio ** 1.30


def _obs_to_planner_dict(o, extra_pad: float = 2.0) -> dict:
    """Convert Landmark or BoxObstacle into exact circle/AABB planner obstacle dict."""
    if hasattr(o, "hw") and hasattr(o, "hd"):
        return {"x": float(o.x), "y": float(o.y), "hw": float(o.hw) + extra_pad, "hd": float(o.hd) + extra_pad}
    return {"x": float(o.x), "y": float(o.y), "r": float(o.r) + extra_pad}


def validate_uav_build(frame_name, motor_name, prop_name, battery_name, payload_name, check_alt=50.0):
    """
    Chạy đủ 5 chốt kiểm định kỹ thuật cho cấu hình UAV.
    Trả về dict chứa thông số tính toán, trạng thái từng chốt và cờ can_fly.
    """
    frame = FRAMES[frame_name]
    motor = MOTORS[motor_name]
    prop = PROPS[prop_name]
    bat = BATTERIES[battery_name]
    payload = PAYLOADS[payload_name]

    n = frame["num_motors"]
    total_mass = (
        frame["mass_kg"]
        + n * (motor["mass_kg"] + prop["mass_kg"])
        + bat["mass_kg"]
        + payload["mass_kg"]
    )

    rho_ratio = max(0.70, 1.0 - AIR_DENSITY_ALT_COEFF * check_alt)
    thrust_v_scale, current_v_scale = _bldc_voltage_scales(motor, bat["cells"])
    f_max_1_kgf = motor["base_thrust_kgf"] * prop["thrust_mult"] * thrust_v_scale * rho_ratio
    total_thrust_kgf = n * f_max_1_kgf
    twr = total_thrust_kgf / max(total_mass, 0.1)

    i_peak_1 = motor["base_peak_a"] * prop["current_mult"] * current_v_scale
    i_peak_total = n * i_peak_1 + (payload["power_w"] / (bat["cells"] * CELL_NOMINAL_V))
    bat_max_discharge_a = (bat["capacity_mah"] / 1000.0) * bat["c_rating"]
    esc_total_max_a = n * motor["esc_max_a"]

    p_hover_w = _actuator_hover_power_w(total_mass, n, prop["diameter_in"], rho=1.225 * rho_ratio) + payload["power_w"] + 12.0
    v_nom = bat["cells"] * CELL_NOMINAL_V
    i_hover_a = p_hover_w / v_nom
    usable_wh = 0.80 * v_nom * (bat["capacity_mah"] / 1000.0)
    flight_time_min = (usable_wh / max(p_hover_w, 1.0)) * 60.0

    if frame["redundancy"] and n >= 6:
        twr_degraded = ((n - 1) * f_max_1_kgf * 0.85) / total_mass
    else:
        twr_degraded = 0.0

    checks = []
    can_fly = True

    kv_prop = motor["kv"] * prop["diameter_in"]
    c1_reasons = []
    if prop["diameter_in"] > frame["max_prop_in"]:
        c1_reasons.append(f"Cánh {prop['diameter_in']:.0f}\" vượt cỡ khung ({frame['max_prop_in']:.0f}\")")
    if not (motor["s_min"] <= bat["cells"] <= motor["s_max"]):
        c1_reasons.append(f"Pin {bat['cells']}S lệch dải motor ({motor['s_min']}S-{motor['s_max']}S)")
    if kv_prop > THERMAL_KV_PROP_LIMIT:
        c1_reasons.append(f"Quá tải nhiệt KV×Cánh={kv_prop:.0f} > {THERMAL_KV_PROP_LIMIT:.0f}")
    if c1_reasons:
        checks.append(("1. Tương thích Cơ-Điện-Nhiệt", "FAIL", "; ".join(c1_reasons)))
        can_fly = False
    else:
        checks.append(("1. Tương thích Cơ-Điện-Nhiệt", "PASS", f"Khớp cánh {prop['diameter_in']:.0f}\", Pin {bat['cells']}S, KV×D={kv_prop:.0f}"))

    hover_throttle_pct = round(min(100.0, (total_mass / max(total_thrust_kgf, 0.05)) * 100.0), 1)
    disk_area_dm2 = n * math.pi * ((prop["diameter_in"] * 0.254 * 0.5) ** 2)
    disk_loading_g_dm2 = round((total_mass * 1000.0) / max(disk_area_dm2, 0.1), 1)
    aero_tag = f"Ga treo {hover_throttle_pct:.0f}% • Tải đĩa {disk_loading_g_dm2:.0f}g/dm²"

    if twr < TWR_MIN_TAKEOFF:
        checks.append(("2. Tỷ lệ Lực đẩy / Trọng lượng (TWR)", "FAIL", f"TWR={twr:.2f} < {TWR_MIN_TAKEOFF:.1f} (Không đủ dư lực bay)"))
        can_fly = False
    elif twr < TWR_SAFE_STANDARD:
        checks.append(("2. Tỷ lệ Lực đẩy / Trọng lượng (TWR)", "WARN", f"TWR={twr:.2f} (1.3-1.8: Bay yếu khi gió mạnh) | {aero_tag}"))
    else:
        checks.append(("2. Tỷ lệ Lực đẩy / Trọng lượng (TWR)", "PASS", f"TWR={twr:.2f} ≥ {TWR_SAFE_STANDARD:.1f} | {aero_tag}"))

    discharge_limit = min(bat_max_discharge_a, esc_total_max_a)
    if i_peak_total > discharge_limit:
        checks.append((
            "3. An toàn Dòng xả Pin & ESC",
            "FAIL",
            f"I_peak={i_peak_total:.1f}A > Giới hạn {discharge_limit:.1f}A (Pin {bat_max_discharge_a:.0f}A / ESC {esc_total_max_a:.0f}A)",
        ))
        can_fly = False
    else:
        checks.append((
            "3. An toàn Dòng xả Pin & ESC",
            "PASS",
            f"I_peak={i_peak_total:.1f}A < Pin {bat_max_discharge_a:.0f}A & ESC {esc_total_max_a:.0f}A",
        ))

    if flight_time_min < 4.0:
        checks.append(("4. Công suất Phi tuyến (P ∝ m^1.5)", "WARN", f"Hover {p_hover_w:.0f}W | Thời gian bay ngắn: {flight_time_min:.1f} phút"))
    else:
        checks.append(("4. Công suất Phi tuyến (P ∝ m^1.5)", "PASS", f"Hover {p_hover_w:.0f}W ({i_hover_a:.1f}A) | Bay ~{flight_time_min:.1f} phút"))

    if frame.get("style") == "vtol":
        checks.append(("5. Dự phòng Hỏng 1 Motor", "WARN", "VTOL 4+1 chỉ dự phòng khi bay hành trình cánh bằng (hover 4 rotor sẽ rơi)"))
    elif not frame["redundancy"]:
        checks.append(("5. Dự phòng Hỏng 1 Motor", "WARN", "Quad 4 trục không có dự phòng (Hỏng 1 motor sẽ rơi)"))
    elif twr_degraded < TWR_DEGRADED_MIN:
        checks.append(("5. Dự phòng Hỏng 1 Motor", "FAIL", f"TWR_degraded={twr_degraded:.2f} < {TWR_DEGRADED_MIN} (Không đủ lết về)"))
        can_fly = False
    else:
        checks.append(("5. Dự phòng Hỏng 1 Motor", "PASS", f"TWR_degraded={twr_degraded:.2f} ≥ {TWR_DEGRADED_MIN} (Sống sót khi mất 1 motor)"))

    return {
        "frame_name": frame_name,
        "motor_name": motor_name,
        "prop_name": prop_name,
        "battery_name": battery_name,
        "payload_name": payload_name,
        "num_motors": n,
        "total_mass_kg": round(total_mass, 3),
        "f_max_1_kgf": round(f_max_1_kgf, 3),
        "total_thrust_kgf": round(total_thrust_kgf, 2),
        "twr": round(twr, 2),
        "twr_degraded": round(twr_degraded, 2),
        "hover_throttle_pct": hover_throttle_pct,
        "disk_loading_g_dm2": disk_loading_g_dm2,
        "i_peak_a": round(i_peak_total, 1),
        "bat_max_discharge_a": round(bat_max_discharge_a, 1),
        "esc_total_max_a": round(esc_total_max_a, 1),
        "p_hover_w": round(p_hover_w, 1),
        "i_hover_a": round(i_hover_a, 1),
        "flight_time_min": round(flight_time_min, 1),
        "kv_prop": round(kv_prop, 0),
        "checks": checks,
        "can_fly": can_fly,
    }


def compute_battery_weight_curve(frame_name, motor_name, prop_name, payload_name, cells=4):
    """Tính đường cong thời gian bay theo khối lượng pin (Actuator Disk + giới hạn lực đẩy)."""
    frame = FRAMES[frame_name]
    motor = MOTORS[motor_name]
    prop = PROPS[prop_name]
    payload = PAYLOADS[payload_name]
    n = frame["num_motors"]
    dry_mass = frame["mass_kg"] + n * (motor["mass_kg"] + prop["mass_kg"]) + payload["mass_kg"]
    thrust_v_scale, _ = _bldc_voltage_scales(motor, max(3, min(6, int(cells))))
    max_thrust_kgf = n * motor["base_thrust_kgf"] * prop["thrust_mult"] * thrust_v_scale
    max_bat_mass = max(0.35, min(11.5, (max_thrust_kgf / 1.2) - dry_mass))
    step = max(0.05, (max_bat_mass - 0.15) / 22.0)

    points = []
    bat_mass = 0.15
    while bat_mass <= max_bat_mass + 1e-6:
        m_tot = dry_mass + bat_mass
        energy_wh = 0.80 * 165.0 * bat_mass
        p_w = _actuator_hover_power_w(m_tot, n, prop["diameter_in"]) + payload["power_w"] + 12.0
        t_min = (energy_wh / p_w) * 60.0
        points.append((round(bat_mass, 2), round(t_min, 2)))
        bat_mass += step
    return points


class UAVSimulator:
    """Bộ mô phỏng 2.5D hỗ trợ Tự lái tay 4 kênh (POS_HOLD / STABILIZE) & Tự hành (AUTO / Smart RTL)."""

    def __init__(self, build_names, mission_name):
        self.pid_z = PIDController(kp=0.24, ki=0.06, kd=0.16, i_limit=0.25)
        self.events = []
        self.gameplay_events = []
        self.face_style = "Mắt Cười"
        self.weather_id = "clear"
        self.map_id = None
        self.active_blocks = []
        self.next_gate_idx = 0
        self.vtol_cruise = False
        self.wing_lift = self.drag_n = 0.
        self.rotor_state = []
        self.motor_forces = []
        from sensors import SensorSuite
        self.sensors = SensorSuite(seed=2026, noise_enabled=True)
        self.closed_loop_sensors = False
        self._est_z = 0.0
        self._est_vz = 0.0
        self._prev_accel = 0.0
        self.pid_roll = PIDController(kp=5.8, ki=0.4, kd=0.18, i_limit=12.0)
        self.pid_pitch = PIDController(kp=5.8, ki=0.4, kd=0.18, i_limit=12.0)
        self._alt_err_sq_sum = 0.0
        self._alt_err_n = 0
        self.reset(build_names, mission_name)

    def set_map(self, map_id: str):
        if map_id in MAPS:
            self.map_id = map_id
            self.mission = resolve_mission_for_map(self.mission_name, map_id)
            w_info = dict(self.mission)
            w_info["map_id"] = map_id
            self.forest = forest_for(w_info)
            self.rocks = boulders_for(w_info)
            self.obstacles = obstacles_for(w_info)
            self.target_progress = {t["name"]: 0.0 for t in self.mission["targets"]}
            self.completed_targets = set()
            self.next_gate_idx = 0

    def enter_range(self):
        """Use a flat, calm simulator range with no timed objectives."""
        from trees import Forest, RockField, ObstacleField
        self.testing = True
        self.mission = dict(self.mission, targets=[], hills=[], nfz_zones=[],
                            required_payload=self.payload["type"],home=(300.,225.),
                            geofence=(20.,20.,580.,430.),default_wind=(0.,0.))
        self.x = self.home_x = 300.
        self.y = self.home_y = 225.
        self.trail = [(self.x,self.y,0.)]
        self.forest,self.rocks,self.obstacles = Forest([]),RockField([]),ObstacleField([])
        self._base_wind_xy = (0.,0.)
        self.set_weather("clear")
        self.completed_targets.clear()
        self.target_progress.clear()
        self.clear_waypoints()
        self.attitude_rates = [0.,0.]
        self.log_event("Bãi thử • lưới 10 m • không gió • không giới hạn thời gian")

    def steer_yaw(self, delta_deg: float):
        if self.mode == "CRASHED":
            return
        try:
            d = float(delta_deg)
        except (TypeError, ValueError):
            return
        if not math.isfinite(d):
            return
        self.yaw_deg = (self.yaw_deg + d) % 360.0

    def set_weather(self, weather_id: str):
        wid = str(weather_id) if str(weather_id) in WEATHER_PRESETS else "clear"
        self.weather_id = wid
        wp = WEATHER_PRESETS[wid]
        bwx, bwy = getattr(self, "_base_wind_xy", self.mission["default_wind"])
        self.wind_vx = bwx * wp["wind_mult"]
        self.wind_vy = bwy * wp["wind_mult"]
        self._gust_vx = 0.0
        self._gust_vy = 0.0
        self._vortex_updraft = 0.0
        self.in_vortex = False
        return wp

    def emit_gameplay_event(self, kind, **data):
        """Đẩy sự kiện gameplay cho lớp đồ họa 3D/Audio tiêu thụ 1 lần."""
        self.gameplay_events.append({"kind": kind, "t": round(self.sim_time, 2), **data})
        if len(self.gameplay_events) > 40:
            self.gameplay_events.pop(0)

    def consume_gameplay_events(self):
        ev = list(self.gameplay_events)
        self.gameplay_events.clear()
        return ev

    def log_event(self, text):
        self.events.append(f"[{self.sim_time:05.1f}s] {text}")
        if len(self.events) > 80:
            self.events.pop(0)

    def reset(self, build_names, mission_name, wind_xy=None, rtl_alt=None):
        self.build_names = dict(build_names)
        self.livery = self.build_names.get("livery", "Stealth Carbon")
        self.face_style = self.build_names.get("face_style", getattr(self, "face_style", "Mắt Cười"))
        self.active_blocks = []
        prev_mission = getattr(self, "mission_name", None)
        self.mission_name = mission_name
        base_m = MISSIONS[mission_name]
        if getattr(self, "map_id", None) not in MAPS or prev_mission != mission_name:
            self.map_id = base_m.get("default_map", "pine_valley")
        self.mission = resolve_mission_for_map(mission_name, self.map_id)
        self.flight_time = 0.0
        self.testing = False
        self.attitude_rates = [0.0, 0.0]
        self._smooth_sticks = [0.0, 0.0, 0.0, 0.0]  # pitch, roll, thr, yaw low-pass filtered
        self._impact_cooldown_s = 0.0
        self._bounce_tilt = [0.0, 0.0]
        self.return_home_required = False
        self._return_home_notified = False
        self.touchdown_vs_mps = 0.0
        self.landing_quality = ""
        self.landing_bonus = 0
        self.brake_smooth_score = 100.0
        self._prev_h_spd = 0.0
        self._prev_accel = 0.0
        self._est_z = 0.0
        self._est_vz = 0.0
        if hasattr(self, "pid_roll"):
            self.pid_roll.reset()
            self.pid_pitch.reset()
        self.hull_hp = 100.0
        self.next_gate_idx = 0
        self.vtol_cruise = False
        self.wing_lift = self.drag_n = 0.
        self.rotor_state = []
        self.motor_forces = []
        self._alt_err_sq_sum = 0.0
        self._alt_err_n = 0
        if hasattr(self, "sensors"):
            self.sensors.reset(seed=2026)
        self.sizing = validate_uav_build(
            build_names["frame"],
            build_names["motor"],
            build_names["prop"],
            build_names["battery"],
            build_names["payload"],
        )

        self.frame = FRAMES[build_names["frame"]]
        self.motor = MOTORS[build_names["motor"]]
        self.prop = PROPS[build_names["prop"]]
        self.battery = BATTERIES[build_names["battery"]]
        self.payload = PAYLOADS[build_names["payload"]]

        w_info = dict(self.mission)
        w_info["map_id"] = self.map_id
        self.forest = forest_for(w_info)
        self.rocks = boulders_for(w_info)
        self.obstacles = obstacles_for(w_info)
        self.rotor_radius = UAV_SCALE * (ARM_LENGTHS[self.frame["num_motors"]] + self.prop["diameter_in"]*.056)
        self.home_x, self.home_y = self.mission["home"]
        self.x = self.home_x
        self.y = self.home_y
        self.z = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.vz = 0.0
        self.yaw_deg = 0.0          # La bàn hàng không: 0° = Lên trên (Bắc), 90° = Phải (Đông)
        self.roll_deg = 0.0         # + nghiêng phải, - nghiêng trái
        self.pitch_deg = 0.0        # + chúi mũi tiến tới, - ngẩng mũi lùi
        self.tilt_deg = 0.0
        self.target_alt = 0.0
        self.throttle = 0.0

        # Cần gạt điều khiển 4 kênh (-1.0 .. +1.0)
        self.stick_pitch = 0.0
        self.stick_roll = 0.0
        self.stick_thr = 0.0
        self.stick_yaw = 0.0
        self.heading_mode = "FPV"           # Mặc định bay theo hướng mũi drone 3D ("FPV" hoặc "MAP")
        self.manual_flight_mode = "POS_HOLD"  # "POS_HOLD" (phanh GPS) hoặc "STABILIZE" (trôi vật lý)

        self._base_wind_xy = tuple(wind_xy) if wind_xy is not None else tuple(self.mission["default_wind"])
        self.weather_id = getattr(self, "weather_id", "clear")
        if self.weather_id not in WEATHER_PRESETS:
            self.weather_id = "clear"
        wp_init = WEATHER_PRESETS[self.weather_id]
        self.wind_vx = self._base_wind_xy[0] * wp_init["wind_mult"]
        self.wind_vy = self._base_wind_xy[1] * wp_init["wind_mult"]
        self._gust_vx = 0.0
        self._gust_vy = 0.0
        self.tornado_xy = [300.0, 225.0]
        self._vortex_updraft = 0.0
        self._vortex_cooldown = 0.0
        self.in_vortex = False
        self.rtl_alt = float(rtl_alt if rtl_alt is not None else self.mission["default_rtl_alt"])

        # Trạng thái khối lượng & hiệu ứng tương tác 3D
        self.cargo_dropped = False
        self.dropped_crate_pos = None
        self.dropped_crate_state = None
        self.spray_capacity_kg = (
            self.payload["mass_kg"] - self.payload.get("dry_mass_kg", 0.0)
            if self.payload["type"] == "sprayer"
            else 0.0
        )
        self.spray_remaining_kg = self.spray_capacity_kg
        self.current_mass_kg = self.sizing["total_mass_kg"]
        self.active_effect_timer = 0.0
        self.active_effect_type = ""

        # Pin LiPo thời gian thực
        self.cap_mah = self.battery["capacity_mah"]
        self.rem_mah = self.cap_mah
        self.soc_pct = 100.0
        self.current_a = 0.5
        self.voltage_v = self.battery["cells"] * CELL_FULL_V
        self.voltage_per_cell = CELL_FULL_V
        self.energy_used_wh = 0.0
        self.distance_traveled_m = 0.0

        # Sóng & Máy trạng thái bay
        self.rssi_pct = 100.0
        self.armed = False
        self.mode = "DISARMED"      # DISARMED, IDLE_ARMED, POS_HOLD, STABILIZE, AUTO, LOITER, RTL_*, LAND, CRASHED
        self.motor_failed = False
        self.degraded_mode = False
        self.crashed_reason = ""
        self.hard_landing = False
        self.low_volt_warned = False
        self.smart_rtl_triggered = False
        self.in_nfz_warning = False
        self._nfz_logged = False

        # Nhiệm vụ & Tiến độ mục tiêu
        self.waypoints = []
        self.wp_index = 0
        self.wp_dwell_s = 0.0
        self.rtl_route = []
        self.rtl_idx = 0
        self.completed_targets = set()
        self.target_progress = {t["name"]: 0.0 for t in self.mission["targets"]}
        self.trail = [(self.x, self.y, self.z)]
        from collections import deque
        self.alt_trace=deque(maxlen=6000)
        self.sim_time = 0.0
        self._last_perf = time.perf_counter()
        self.pid_z.reset()
        self.est_hover_throttle = (self.current_mass_kg * GRAVITY) / max(self._max_thrust_n(), 1.0)

        # Vòng lặp Game (Core Loop: Timer, Điểm, Xếp hạng, Boost, Combo, Pause/Victory/Failed)
        self.time_limit_s = float(self.mission.get("time_limit_s", 180.0))
        self.time_remaining_s = self.time_limit_s
        self.mission_state = "READY"    # READY, PLAYING, PAUSED, VICTORY, FAILED
        self.score = 0
        self.grade = "-"
        self.nfz_penalties = 0
        self.boost_active = False
        self.boost_pct = 100.0
        self.combo_count = 0
        self.combo_timer = 0.0
        self.fail_reason = ""
        self._victory_delay_s = -1.0
        self.gameplay_events.clear()

        self.events.clear()
        self.log_event(f"Khởi tạo {self.frame['id'].upper()} sẵn sàng tự lái. Nhấn [T] để cất cánh!")

    def toggle_pause(self):
        """Tạm dừng hoặc tiếp tục nhiệm vụ đang chơi."""
        if self.mission_state == "PLAYING":
            self.mission_state = "PAUSED"
            self.log_event("TẠM DỪNG (PAUSED): Nhấn [Esc] hoặc [P] để bay tiếp.")
            return "PAUSED"
        if self.mission_state == "PAUSED":
            self.mission_state = "PLAYING"
            self._last_perf = time.perf_counter()
            self.log_event("TIẾP TỤC NHIỆM VỤ!")
            return "PLAYING"
        return self.mission_state

    def _compute_final_grade(self):
        """Tính điểm tổng & xếp hạng S/A/B/C dựa trên mục tiêu, thời gian, pin, phanh/đáp & độ nguyên vẹn UAV."""
        pts = self.score
        pts += int(self.time_remaining_s * 4.5)
        pts += int(self.soc_pct * 5.0)
        if self.degraded_mode and self.mode != "CRASHED":
            pts += 180
        # Landing quality & smooth braking bonus / penalty
        pts += int(getattr(self, "landing_bonus", 0))
        brake_q = float(getattr(self, "brake_smooth_score", 100.0))
        if brake_q >= 80.0:
            pts += 60
        # Proportional hull-damage penalty (encourages clean obstacle avoidance)
        damage_taken = max(0.0, 100.0 - float(getattr(self, "hull_hp", 100.0)))
        if damage_taken > 0.0:
            pts -= int(damage_taken * 2.5)
        # NFZ penalties are already included in the live score.
        if self.hard_landing:
            pts -= 80
        pts = max(100, pts)
        if pts >= 2100:
            g = "S"
        elif pts >= 1650:
            g = "A"
        elif pts >= 1150:
            g = "B"
        else:
            g = "C"
        return pts, g

    def _complete_target(self, tname, points=350):
        """Đánh dấu mục tiêu hoàn thành 1 lần, cộng điểm và phát gameplay event."""
        if tname in self.target_progress and tname not in self.completed_targets:
            self.completed_targets.add(tname)
            self.target_progress[tname] = 100.0
            self.score += int(points)
            self.emit_gameplay_event("TARGET_DONE", name=tname, points=int(points))
            # Advance race gate pointer cleanly to the first uncompleted gate
            targets = self.mission["targets"]
            for i_g, tg in enumerate(targets):
                if tg.get("action") == "VƯỢT CỔNG" and tg["name"] not in self.completed_targets:
                    self.next_gate_idx = i_g
                    break
            else:
                self.next_gate_idx = len(targets)

    def _trigger_victory(self):
        if self.mission_state == "VICTORY":
            return
        self.mission_state = "VICTORY"
        self.score, self.grade = self._compute_final_grade()
        self.log_event(f"HOÀN THÀNH NHIỆM VỤ! Điểm: {self.score} | Hạng [{self.grade}]")
        self.emit_gameplay_event("VICTORY", score=self.score, grade=self.grade)

    def _trigger_fail(self, reason):
        if self.mission_state == "FAILED":
            return
        self.mission_state = "FAILED"
        self.fail_reason = reason
        self.score = max(0, self.score)
        self.grade = "F"
        self.emit_gameplay_event("CRASH", reason=reason)

    def set_boost(self, active: bool):
        # Legacy entry point, kept for older flight scripts.
        self.boost_active=False

    def set_sticks(self, pitch=None, roll=None, thr=None, yaw=None):
        """Cập nhật giá trị cần gạt 4 kênh từ bàn phím hoặc joystick ảo."""
        if pitch is not None:
            self.stick_pitch = _clamp(float(pitch), -1.0, 1.0)
        if roll is not None:
            self.stick_roll = _clamp(float(roll), -1.0, 1.0)
        if thr is not None:
            self.stick_thr = _clamp(float(thr), -1.0, 1.0)
        if yaw is not None:
            self.stick_yaw = _clamp(float(yaw), -1.0, 1.0)

    def toggle_heading_mode(self):
        self.heading_mode = "FPV" if self.heading_mode == "MAP" else "MAP"
        self.log_event(f"Chế độ hướng lái: {'THEO MŨI FPV' if self.heading_mode == 'FPV' else 'THEO BẢN ĐỒ (Dễ lái)'}.")
        return self.heading_mode

    def set_manual_mode(self, mode_name=None):
        """Chuyển qua lại giữa POS_HOLD (phanh GPS) và STABILIZE (trôi vật lý & gió)."""
        if mode_name is None:
            mode_name = "STABILIZE" if self.manual_flight_mode == "POS_HOLD" else "POS_HOLD"
        if mode_name not in ("POS_HOLD", "STABILIZE"):
            return False, "Chế độ lái tay không hợp lệ."
        self.manual_flight_mode = mode_name
        if self.armed and self.mode not in ("DISARMED", "CRASHED"):
            self.mode = mode_name
            self.target_alt = max(2.0, self.z) if self.z >= 1.0 else max(15.0, self.target_alt)
        self.log_event(
            f"Cảm giác lái: {mode_name} ("
            + ("Giữ GPS & phanh mượt)" if mode_name == "POS_HOLD" else "Nghiêng thân trực tiếp, trôi theo quán tính & gió)")
        )
        return True, mode_name

    def _plan_leg_safe(self, start_xy, goal_xy, target_alt: float, transit_alt: float = 45.0):
        """Plan an A* leg avoiding NFZs, tall hills, and exact AABB/cylindrical obstacles.

        If low-altitude obstacles block the corridor, raises transit altitude above max obstacle
        height and replans around NFZs only. Never returns a route crossing an NFZ.
        """
        nfz = list(self.mission["nfz_zones"])
        leg_alt = max(float(target_alt), float(transit_alt))
        min_alt = min(float(target_alt), leg_alt)
        hills = [h for h in self.mission["hills"] if min_alt < h["h"] + 5.0]
        tall_obs = []
        for o in self.obstacles.items:
            if o.h >= min_alt - 2.0:
                od = _obs_to_planner_dict(o, extra_pad=2.0)
                if not point_in_obstacle(goal_xy[0], goal_xy[1], od, margin=4.0):
                    tall_obs.append(od)
        segs = plan_astar_path(start_xy, goal_xy, nfz + hills + tall_obs, margin=8.0)
        if segs:
            return segs, leg_alt
        # Corridor blocked by buildings/hills at low altitude: climb over them while still strictly avoiding NFZ!
        max_h = max([h["h"] for h in self.mission["hills"]] + [o.h for o in self.obstacles.items] + [0.0])
        high_alt = min(95.0, max(leg_alt, max_h + 7.0))
        segs = plan_astar_path(start_xy, goal_xy, nfz, margin=8.0)
        return segs, high_alt

    def compile_and_run_blocks(self, block_types):
        """Biên dịch chuỗi Khối Lập trình Bay (Visual Flight Blocks) thành Waypoints A* & thực thi."""
        blocks = list(block_types or [])
        if not blocks:
            return False, "Chưa có khối lệnh nào! Hãy thêm ít nhất 1 khối."
        if self.mode == "CRASHED" or self.mission_state in ("VICTORY", "FAILED"):
            self.reset(self.build_names, self.mission_name, wind_xy=self._base_wind_xy, rtl_alt=self.rtl_alt)

        nfz = self.mission["nfz_zones"]
        all_targets = [t for t in self.mission["targets"] if t["name"] not in self.completed_targets]
        if not all_targets:
            all_targets = list(self.mission["targets"])
        planned_names = set()
        wps = []
        cur_xy = (self.x, self.y)
        cur_alt = max(22.0, self.z)

        for btype in blocks:
            if btype == "TAKEOFF":
                wps.append({"x": cur_xy[0], "y": cur_xy[1], "alt": 22.0, "action": "BAY QUA", "target_name": "Cất cánh Khối"})
                cur_alt = 22.0
            elif isinstance(btype, tuple) and btype[0] == "goto":
                if not self.testing or len(btype) != 4:
                    return False, "goto chỉ dùng trong Bãi thử."
                _, x, y, alt = btype
                if not all(math.isfinite(float(v)) for v in (x, y, alt)):
                    return False, "Tọa độ goto không hợp lệ."
                if not (20 <= x <= 580 and 20 <= y <= 430 and 5 <= alt <= 100):
                    return False, "Điểm ngoài Bãi thử."
                wps.append(dict(x=float(x), y=float(y), alt=float(alt), action="BAY QUA", target_name=f"WP {len(wps)}"))
                cur_xy, cur_alt = (float(x), float(y)), float(alt)
            elif btype == "GOTO_NEXT":
                nxt = next((t for t in all_targets if t["name"] not in planned_names), all_targets[0] if all_targets else None)
                if nxt:
                    planned_names.add(nxt["name"])
                    segs, leg_alt = self._plan_leg_safe(cur_xy, (nxt["x"], nxt["y"]), nxt["alt"])
                    if not segs:
                        return False, f"Không tìm thấy đường bay an toàn né NFZ tới {nxt['name']}."
                    for idx, (px, py) in enumerate(segs):
                        is_fin = idx == len(segs) - 1
                        wps.append({
                            "x": px, "y": py,
                            "alt": nxt["alt"] if is_fin else leg_alt,
                            "action": nxt["action"] if is_fin else "BAY QUA",
                            "target_name": nxt["name"] if is_fin else "Né vật cản/NFZ (A*)",
                        })
                    cur_xy = (nxt["x"], nxt["y"])
                    cur_alt = float(nxt["alt"])
            elif btype == "ALL_TARGETS":
                for nxt in all_targets:
                    if nxt["name"] in planned_names:
                        continue
                    planned_names.add(nxt["name"])
                    segs, leg_alt = self._plan_leg_safe(cur_xy, (nxt["x"], nxt["y"]), nxt["alt"])
                    if not segs:
                        return False, f"Không tìm thấy đường bay an toàn né NFZ tới {nxt['name']}."
                    for idx, (px, py) in enumerate(segs):
                        is_fin = idx == len(segs) - 1
                        wps.append({
                            "x": px, "y": py,
                            "alt": nxt["alt"] if is_fin else leg_alt,
                            "action": nxt["action"] if is_fin else "BAY QUA",
                            "target_name": nxt["name"] if is_fin else "Né vật cản/NFZ (A*)",
                        })
                    cur_xy = (nxt["x"], nxt["y"])
                    cur_alt = float(nxt["alt"])
            elif btype == "PAYLOAD":
                nxt = next((t for t in all_targets if t["name"] in planned_names), all_targets[0] if all_targets else None)
                if nxt:
                    wps.append({
                        "x": cur_xy[0], "y": cur_xy[1],
                        "alt": float(nxt["alt"]),
                        "action": nxt["action"],
                        "target_name": nxt["name"],
                    })
            elif btype == "ORBIT":
                r_orb = 24.0
                for ox, oy in ((r_orb, 0.0), (0.0, r_orb), (-r_orb, 0.0), (0.0, -r_orb)):
                    wx = _clamp(cur_xy[0] + ox, 35.0, 565.0)
                    wy = _clamp(cur_xy[1] + oy, 35.0, 415.0)
                    if any(point_in_obstacle(wx, wy, z, margin=8.0) for z in nfz):
                        continue
                    wps.append({"x": wx, "y": wy, "alt": cur_alt, "action": "BAY QUA", "target_name": "Bay vòng ngắm cảnh"})
            elif btype == "RTL":
                # Auto mode automatically executes A* RTL after finishing waypoints
                pass

        if not wps:
            wps.append({"x": min(560.0, self.home_x + 22.0), "y": self.home_y, "alt": 22.0, "action": "BAY QUA", "target_name": "Điểm khởi động"})

        self.waypoints = wps
        self.wp_index = 0
        self.active_blocks = blocks
        self.log_event(f"Biên dịch {len(blocks)} khối lệnh -> {len(wps)} điểm bay A*!")
        return self.start_auto()

    def load_default_mission_waypoints(self):
        """Tự động dùng Grid A* lập chuỗi Waypoints tránh toàn bộ vùng cấm bay NFZ & vật cản AABB."""
        wps = []
        cur_xy = (self.x, self.y)
        for t in self.mission["targets"]:
            segs, leg_alt = self._plan_leg_safe(cur_xy, (t["x"], t["y"]), t["alt"])
            if not segs:
                self.route_error = f"Không tìm thấy đường né NFZ tới {t['name']}."
                self.log_event(f"CẢNH BÁO A*: {self.route_error}")
                continue
            for idx, (px, py) in enumerate(segs):
                is_final = idx == len(segs) - 1
                wps.append({
                    "x": px,
                    "y": py,
                    "alt": t["alt"] if is_final else leg_alt,
                    "action": t["action"] if is_final else "BAY QUA",
                    "target_name": t["name"] if is_final else "Điểm né NFZ (A*)",
                })
            cur_xy = (t["x"], t["y"])
        self.waypoints = wps
        self.wp_index = 0
        self.log_event(f"Đã lập lộ trình Grid A* gồm {len(wps)} điểm né NFZ.")
        return wps

    def add_waypoint(self, x, y, alt=40.0, action="BAY QUA", target_name="WP Thủ công"):
        """Thêm Waypoint từ thao tác click chuột trên Radar (tự né NFZ & AABB bằng Grid A*)."""
        def reject(reason):
            self.route_error = reason
            self.log_event(reason)
            return False
        try:
            x, y, alt = float(x), float(y), float(alt)
        except (TypeError, ValueError):
            return reject("Tọa độ Waypoint không hợp lệ.")
        if not all(math.isfinite(v) for v in (x, y, alt)):
            return reject("Tọa độ Waypoint chứa giá trị NaN/Inf.")
        if self.mode == "AUTO":
            return reject("Hãy dừng AUTO trước khi sửa lộ trình.")
        x0, y0, x1, y1 = self.mission["geofence"]
        if not (x0 <= x <= x1 and y0 <= y <= y1 and 5 <= alt <= 100):
            return reject("Ngoài hàng rào hoặc độ cao ngoài 5–100 m.")
        blocked = list(self.mission["nfz_zones"])
        blocked.extend(h for h in self.mission["hills"] if h["h"] + 4 >= alt)
        blocked.extend(_obs_to_planner_dict(o, extra_pad=0.0) for o in self.obstacles.items if o.h + 3 >= alt)
        if any(point_in_obstacle(x, y, o, margin=8.0) for o in blocked):
            return reject("Điểm nằm trong vùng cấm hoặc quá gần địa hình, công trình.")
        start_xy = (self.waypoints[-1]["x"], self.waypoints[-1]["y"]) if self.waypoints else (self.x, self.y)
        segs = plan_astar_path(start_xy, (x, y), blocked, margin=8.0)
        prev = start_xy
        if not segs:
            return reject("Không tìm thấy đường.")
        for point in segs:
            if not (x0 <= point[0] <= x1 and y0 <= point[1] <= y1 and line_clear_of_nfz(*prev, *point, blocked, margin=6.0)):
                return reject("Không có đường hợp lệ trong hàng rào.")
            prev = point
        self.route_error = ""
        for idx, (px, py) in enumerate(segs):
            is_last = idx == len(segs) - 1
            self.waypoints.append({
                "x": px,
                "y": py,
                "alt": float(alt) if is_last else max(float(alt), 45.0),
                "action": action if is_last else "BAY QUA",
                "target_name": target_name if is_last else "Điểm né NFZ (A*)",
            })
        self.log_event(f"Thêm Waypoint ({x:.0f}m, {y:.0f}m, z={alt:.0f}m) [{action}].")
        return True

    def clear_waypoints(self):
        if self.mode == "AUTO":
            self.log_event("Không thể xóa Waypoint khi đang bay AUTO!")
            return False
        self.waypoints.clear()
        self.wp_index = 0
        self.log_event("Đã xóa danh sách Waypoint.")
        return True

    def pre_arm_checks(self, require_waypoints=False):
        """Kiểm tra an toàn trước khi ARM. Tự lái tay không bắt buộc Waypoint."""
        issues = []
        if not self.sizing["can_fly"]:
            issues.append("Cấu hình UAV chưa đạt 5 chốt kiểm định ở Tab 1.")
        if self.voltage_per_cell < 3.70 or self.soc_pct < 25.0:
            issues.append("Pin quá yếu (<3.70V/cell hoặc <25%), không đạt chuẩn cất cánh.")
        if require_waypoints:
            max_hill = max((h["h"] for h in self.mission["hills"]), default=0.0)
            if self.rtl_alt < max_hill + 8.0:
                issues.append(f"RTL_ALT ({self.rtl_alt:.0f}m) phải cao hơn đỉnh đồi ({max_hill:.0f}m + 8m).")
            if len(self.waypoints) == 0:
                issues.append("Chưa có Waypoint nào (hãy click bản đồ hoặc bấm Tự lập lộ trình A*).")
            req = self.mission["required_payload"]
            if self.payload["type"] != req:
                issues.append(f"Sai tải nhiệm vụ! Chế độ AUTO yêu cầu tải loại '{req}'.")
        return (len(issues) == 0), issues

    def arm(self, require_waypoints=False):
        if self.mode == "CRASHED":
            return False, "UAV đã gặp sự cố rơi, cần Reset mô phỏng."
        ok, issues = self.pre_arm_checks(require_waypoints=require_waypoints)
        if not ok:
            for msg in issues:
                self.log_event(f"PRE-ARM FAIL: {msg}")
            return False, issues[0]
        self.armed = True
        self.mode = "IDLE_ARMED"
        self.pid_z.reset()
        self.log_event("PRE-ARM PASS -> Động cơ đã ARM.")
        return True, "Đã ARM động cơ."

    def quick_takeoff(self, takeoff_alt=22.0):
        from control_policy import takeoff_alt as bounded
        if self.mission_state=="PAUSED":
            return False,"Đang tạm dừng"
        try:
            takeoff_alt=bounded(takeoff_alt)
        except (TypeError,ValueError,OverflowError):
            return False,"Độ cao không hợp lệ"
        if self.mode == "CRASHED":
            return False, "UAV đã gặp sự cố rơi, hãy bấm Reset Bay [R]."
        # Nếu nhiệm vụ trước đã kết thúc (VICTORY/hết giờ/đã xong hết mục tiêu), tự Reset sạch trước khi cất cánh mới!
        all_done = bool(self.mission["targets"]) and len(self.completed_targets) >= len(self.mission["targets"])
        if self.mission_state == "VICTORY" or self.time_remaining_s <= 1.0 or (all_done and not getattr(self, "return_home_required", False)):
            self.reset(
                self.build_names,
                self.mission_name,
                wind_xy=self._base_wind_xy,
                rtl_alt=self.rtl_alt,
            )
        if not self.armed:
            ok, msg = self.arm(require_waypoints=False)
            if not ok:
                return False, msg
        self.mode = self.manual_flight_mode
        self.target_alt = max(self.z, float(takeoff_alt))
        self.mission_state = "PLAYING"
        self.emit_gameplay_event("TAKEOFF", alt=self.target_alt)
        self.log_event(f"CẤT CÁNH TỰ LÁI ({self.mode}): {self.target_alt:.0f}m — WASD/↑↓←→: Bay • Space/Shift: Lên/Xuống • F: Tải.")
        return True, "Đang cất cánh tự lái!"

    def takeover_manual(self):
        """Chuyển ngay từ AUTO/LOITER/RTL/LAND sang tự lái tay khi phi công gạt cần/bấm WASD."""
        if not self.armed or self.mode == "CRASHED" or self.mission_state != "PLAYING":
            return False
        if self.mode in ("POS_HOLD", "STABILIZE"):
            return False
        self.mode = self.manual_flight_mode
        self.target_alt = max(2.0, self.z)
        self.log_event(f"PHI CÔNG TIẾP QUẢN ({self.mode}): Chuyển sang điều khiển tay!")
        return True

    def disarm(self):
        if self.z > 0.35:
            self.log_event("KHÓA AN TOÀN: Không được phép DISARM khi UAV đang ở trên không!")
            return False
        self.armed = False
        self.throttle = 0.0
        self.mode = "DISARMED"
        self.log_event("Đã DISARM động cơ an toàn trên mặt đất.")
        return True

    def start_auto(self):
        if not self.armed:
            ok, msg = self.arm(require_waypoints=True)
            if not ok:
                return False, msg
        else:
            ok, issues = self.pre_arm_checks(require_waypoints=True)
            if not ok:
                self.log_event(f"AUTO FAIL: {issues[0]}")
                return False, issues[0]
        if not self.waypoints:
            return False, "Chưa có Waypoint."
        self.mode = "AUTO"
        self.mission_state = "PLAYING"
        self.emit_gameplay_event("TAKEOFF", alt=self.waypoints[0]["alt"])
        if self.z < 1.0:
            self.target_alt = max(20.0, self.waypoints[0]["alt"])
        self.log_event("Chuyển chế độ AUTO: Cất cánh thực hiện lộ trình tự động.")
        return True, "Đang bay AUTO."

    def set_loiter(self):
        if not self.armed or self.mode == "CRASHED":
            return False
        self.mode = "LOITER"
        self.target_alt = max(10.0, self.z)
        self.log_event(f"Chế độ LOITER: Giữ vị trí GPS tại ({self.x:.0f}, {self.y:.0f}, z={self.z:.1f}m).")
        return True

    def start_rtl(self, reason="Lệnh người điều khiển"):
        if not self.armed or self.mode == "CRASHED":
            return False
        rtl_obs = list(self.mission["nfz_zones"])
        rtl_obs += [h for h in self.mission["hills"] if self.rtl_alt < h["h"] + 6.0]
        for o in self.obstacles.items:
            if o.h >= self.rtl_alt - 2.0:
                od = _obs_to_planner_dict(o, extra_pad=2.0)
                if not point_in_obstacle(self.home_x, self.home_y, od, margin=4.0):
                    rtl_obs.append(od)
        self.rtl_route = plan_astar_path((self.x, self.y), (self.home_x, self.home_y), rtl_obs, margin=8.0)
        if not self.rtl_route:
            max_h = max([h["h"] for h in self.mission["hills"]] + [o.h for o in self.obstacles.items] + [0.0])
            self.rtl_alt = min(95.0, max(self.rtl_alt, max_h + 8.0))
            self.rtl_route = plan_astar_path((self.x, self.y), (self.home_x, self.home_y), self.mission["nfz_zones"], margin=8.0)
        if not self.rtl_route:
            # Completely enclosed by NFZ: never cut straight across NFZ, land safely in place instead
            self.log_event(f"SMART RTL ({reason}): Bị vây kín bởi NFZ -> Hạ cánh khẩn tại chỗ để tránh xâm phạm NFZ!")
            return self.start_land()
        self.rtl_idx = 0
        self.mode = "RTL_CLIMB"
        self.target_alt = max(self.z, self.rtl_alt)
        self.log_event(f"SMART RTL ({reason}): Pha 1 leo lên {self.target_alt:.0f}m, về qua {len(self.rtl_route)} điểm A*.")
        return True

    def start_land(self):
        if not self.armed or self.mode == "CRASHED":
            return False
        self.mode = "LAND"
        self.target_alt = min(self.z, self.target_alt)
        self.log_event("Chế độ LAND: Hạ cánh tại chỗ.")
        return True

    def _tree_impact(self, start):
        if not self.armed:
            return False
        hit = self.forest.sweep(start, (self.x, self.y, self.z), self.rotor_radius)
        if not hit:
            hit_r = self.rocks.sweep(start, (self.x, self.y, self.z), self.rotor_radius)
            if hit_r:
                part, point, obs = hit_r
                label_detail = f"đá cao {obs.h:.1f} m"
            else:
                hit_o = self.obstacles.sweep(start, (self.x, self.y, self.z), self.rotor_radius)
                if not hit_o:
                    return False
                part, point, obs = hit_o
                label_detail = f"công trình cao {obs.h:.1f} m"
        else:
            part, point, obs = hit
            label_detail = f"cây cao {obs.h:.1f} m"

        if self._impact_cooldown_s > 0.0:
            return False
        spd = math.hypot(self.vx, self.vy, self.vz)
        # Physical momentum rebound + proportional hull damage & score penalty (no instant death on first hit!)
        dx_n = self.x - float(getattr(obs, "x", start[0]))
        dy_n = self.y - float(getattr(obs, "y", start[1]))
        d_n = math.hypot(dx_n, dy_n)
        if d_n < 0.05:
            hv = math.hypot(self.vx, self.vy)
            nx, ny = (-self.vx / hv, -self.vy / hv) if hv > 0.05 else (0.0, 1.0)
        else:
            nx, ny = dx_n / d_n, dy_n / d_n

        if part in ("TÁN THÔNG", "TÁN CÂY") and spd < 6.0:
            dmg, pen = 25.0, 50
        elif spd < 10.5:
            dmg, pen = 38.0, 120
        else:
            dmg, pen = 50.0, 200

        self.hull_hp = max(0.0, self.hull_hp - dmg)
        self.score = max(0, self.score - pen)
        self._impact_cooldown_s = 0.14

        if self.hull_hp > 0.0:
            # Physical horizontal rebound (no trampoline upward boost!)
            push_spd = max(3.6, min(8.5, spd * 0.42 + 1.2))
            self.x = start[0] + nx * 1.15
            self.y = start[1] + ny * 1.15
            self.z = start[2]
            self.vx = nx * push_spd
            self.vy = ny * push_spd
            self.vz = self.vz * 0.25
            self._bounce_tilt = [ny * 14.0, -nx * 14.0]
            self.emit_gameplay_event("BOUNCE", speed=round(spd, 1))
            self.log_event(
                f"VA CHẠM {part} ({spd:.1f}m/s) -> Bị bật ngược! (-{dmg:.0f}% vỏ | -{pen}đ | còn {self.hull_hp:.0f}% HP)"
            )
            return False
        self.x, self.y, self.z = point
        self.vx = self.vy = self.vz = self.throttle = 0.
        self.mode = "CRASHED"
        self.armed = False
        self.crashed_reason = f"VA CHẠM {part} ở độ cao {self.z:.1f} m ({label_detail} | vỏ 0%)"
        self.log_event(self.crashed_reason)
        self._trigger_fail(self.crashed_reason)
        return True

    def nudge(self, dx=0.0, dy=0.0, dz=0.0):
        """Tinh chỉnh nhanh vị trí/độ cao."""
        if not self.armed or self.mode == "CRASHED":
            return
        try:
            dx, dy, dz = float(dx), float(dy), float(dz)
        except (TypeError, ValueError):
            return
        if not all(math.isfinite(v) for v in (dx, dy, dz)):
            return
        if self.mode not in ("POS_HOLD", "STABILIZE", "LOITER"):
            self.set_loiter()
        gx1, gy1, gx2, gy2 = self.mission["geofence"]
        start = self.x, self.y, self.z
        self.x = max(gx1 + 5, min(gx2 - 5, self.x + dx))
        self.y = max(gy1 + 5, min(gy2 - 5, self.y + dy))
        if self._tree_impact(start):
            return
        self.target_alt = max(3.0, min(100.0, self.target_alt + dz))
        self.log_event(f"NUDGE: dịch ({dx:+.0f}, {dy:+.0f}, dz={dz:+.0f}m) -> z_đặt={self.target_alt:.0f}m.")

    def _nearest_target(self):
        best_t, best_d = None, 1e9
        for t in self.mission["targets"]:
            d = math.hypot(self.x - t["x"], self.y - t["y"])
            if d < best_d:
                best_d = d
                best_t = t
        return best_t, best_d

    def trigger_payload(self):
        """Thực thi hành động tải (Thả hàng, Phun nước hoặc Quét Camera) tại vị trí đang lái."""
        if not self.armed or self.mode == "CRASHED":
            return False, "Hãy cất cánh [T] trước khi kích hoạt tải."
        ptype = self.payload["type"]
        tgt, dist = self._nearest_target()

        if ptype == "cargo":
            if self.cargo_dropped:
                return False, "Kiện hàng đã được thả trước đó."
            if self.z > 16.0:
                self.log_event(f"Từ chối thả hàng: Độ cao {self.z:.1f}m > 16m (Hãy hạ thấp bằng Shift)!")
                return False, "Phải hạ độ cao < 16m mới được thả hàng!"
            self.cargo_dropped = True
            self.dropped_crate_pos = (self.x, self.y)
            self.dropped_crate_state = {"x": self.x, "y": self.y, "z": max(0.5, self.z - 0.8), "on_ground": False}
            self.dropped_crate_state["release_z"] = self.dropped_crate_state["z"]
            self.active_effect_type = "DROP"
            self.active_effect_timer = 1.0
            self.current_mass_kg = max(0.5, self.current_mass_kg - self.payload["mass_kg"])
            if tgt and dist <= 36.0:
                self._complete_target(tgt["name"], points=450)
                self.emit_gameplay_event("DROP_HIT", name=tgt["name"])
                self.log_event(f"THẢ TRÚNG ĐÍCH {tgt['name']} (-{self.payload['mass_kg']:.2f}kg)! Khối lượng: {self.current_mass_kg:.2f}kg.")
            else:
                self.emit_gameplay_event("DROP_MISS")
                self.log_event(f"ĐÃ THẢ KIỆN HÀNG (-{self.payload['mass_kg']:.2f}kg) tại ({self.x:.0f}, {self.y:.0f}).")
            return True, "Đã thả hàng!"

        if ptype == "sprayer":
            if self.spray_remaining_kg <= 0.05:
                return False, "Bình phun đã hết nước."
            if self.z > 15.0:
                self.log_event(f"Từ chối phun: Độ cao {self.z:.1f}m > 15m (Hãy hạ thấp bằng Shift)!")
                return False, "Phải hạ độ cao < 15m để phun dập lửa!"
            used = min(self.spray_remaining_kg, 0.45)
            self.spray_remaining_kg -= used
            self.current_mass_kg = max(0.5, self.current_mass_kg - used)
            self.active_effect_type = "SPRAY"
            self.active_effect_timer = 0.7
            self.emit_gameplay_event("SPRAY")
            if tgt and dist <= 38.0:
                new_p = min(100.0, self.target_progress[tgt["name"]] + 50.0)
                self.target_progress[tgt["name"]] = new_p
                self.score += 120
                if new_p >= 100.0:
                    self._complete_target(tgt["name"], points=400)
                    self.log_event(f"ĐÃ DẬP TẮT HOÀN TOÀN {tgt['name']}! Nước còn: {self.spray_remaining_kg:.2f}kg.")
                else:
                    self.log_event(f"Đang phun dập {tgt['name']} ({new_p:.0f}%). Nước còn: {self.spray_remaining_kg:.2f}kg.")
            else:
                self.log_event(f"ĐÃ XẢ PHUN (-{used:.2f}kg nước). Nước còn: {self.spray_remaining_kg:.2f}kg.")
            return True, "Đã phun nước!"

        # Camera AI
        self.active_effect_type = "SCAN"
        self.active_effect_timer = 0.6
        self.emit_gameplay_event("SCAN")
        scan_r = max(self.scan_radius_m(), 24.0)
        if tgt and dist <= scan_r:
            new_p = min(100.0, self.target_progress[tgt["name"]] + 55.0)
            self.target_progress[tgt["name"]] = new_p
            self.score += 100
            if new_p >= 100.0:
                self._complete_target(tgt["name"], points=350)
            self.log_event(f"Camera AI quét {tgt['name']} ({new_p:.0f}% | r={scan_r:.0f}m).")
        else:
            self.log_event(f"Camera AI chụp ảnh vùng ({self.x:.0f}, {self.y:.0f}, r={scan_r:.0f}m).")
        return True, "Camera AI đã chụp quét!"

    def inject_motor_failure(self):
        """Giả lập sự cố hỏng 1 động cơ trên không."""
        if not self.armed or self.z < 1.0 or self.mode == "CRASHED":
            self.log_event("Chỉ có thể giả lập hỏng 1 motor khi UAV đang bay trên không.")
            return False
        if self.motor_failed:
            return False
        self.motor_failed = True
        if not self.frame["redundancy"] or (self.frame.get("style") == "vtol" and not getattr(self, "vtol_cruise", False)):
            self.mode = "CRASHED"
            self.crashed_reason = f"HỎNG 1 MOTOR TRÊN KHUNG {self.frame['id'].upper()} (Mất cân bằng moment khi bay treo)"
            self.throttle = 0.15
            self.log_event(f"KHẨN CẤP: {self.crashed_reason} -> Rơi tự do!")
            self._trigger_fail(self.crashed_reason)
            return True

        is_vtol_cruise = (self.frame.get("style") == "vtol" and getattr(self, "vtol_cruise", False))
        degraded_twr = self.sizing["twr_degraded"]
        if not is_vtol_cruise and degraded_twr < TWR_DEGRADED_MIN:
            self.mode = "CRASHED"
            self.crashed_reason = f"HỎNG 1 MOTOR & TWR_degraded={degraded_twr:.2f} < {TWR_DEGRADED_MIN}"
            self.throttle = 0.4
            self.log_event(f"KHẨN CẤP: {self.crashed_reason} -> Mất độ cao!")
            self._trigger_fail(self.crashed_reason)
            return True

        self.degraded_mode = True
        self.emit_gameplay_event("MOTOR_FAIL")
        if self.mode in ("POS_HOLD", "STABILIZE"):
            self.log_event("CẢNH BÁO ĐỎ: Mất 1 Motor! Chuyển DEGRADED SAFE MODE (Nghiêng ≤15°) — Tự lái về [H] hoặc bấm [H] để Smart RTL!")
        else:
            self.log_event("CẢNH BÁO ĐỎ: Mất 1 Motor! Chuyển DEGRADED SAFE MODE (Nghiêng ≤15°) & Smart RTL.")
            self.start_rtl(reason="Hỏng 1 Motor - Degraded Safe Mode")
        return True

    def _max_thrust_n(self):
        rho_ratio = max(0.70, 1.0 - AIR_DENSITY_ALT_COEFF * self.z)
        n = self.frame["num_motors"]
        eff_motors = (n - 1) * 0.85 if self.degraded_mode else n
        thrust_v_scale, _ = _bldc_voltage_scales(self.motor, self.battery["cells"])
        f_1_kgf = self.motor["base_thrust_kgf"] * self.prop["thrust_mult"] * thrust_v_scale * rho_ratio
        volt_scale = max(0.78, min(1.05, self.voltage_per_cell / 3.95))
        return eff_motors * f_1_kgf * GRAVITY * volt_scale

    def _compute_rssi(self):
        dist = math.hypot(self.x - self.home_x, self.y - self.home_y)
        rssi = 100.0 - (dist / 950.0) * 55.0
        blocked_by_hill = False
        for hill in self.mission["hills"]:
            if segment_intersects_circle(self.home_x, self.home_y, self.x, self.y, hill["x"], hill["y"], hill["r"] * 0.7):
                if self.z < hill["h"] + 5.0:
                    blocked_by_hill = True
                    break
        if blocked_by_hill:
            rssi -= 22.0
        return max(0.0, min(100.0, rssi))

    _RTL_SOC_CAP = 65.0

    def _required_rtl_soc(self):
        now_t = getattr(self, "sim_time", 0.0)
        cached = getattr(self, "_rtl_soc_cache", None)
        if cached is not None and (now_t - cached[0]) < 0.5 and math.hypot(self.x - cached[1], self.y - cached[2]) < 5.0:
            return cached[3]
        route = plan_astar_path((self.x, self.y), (self.home_x, self.home_y), self.mission["nfz_zones"])
        dist = path_length_m((self.x, self.y), route) if route else math.hypot(self.home_x - self.x, self.home_y - self.y)
        cruise_speed = 9.0 if self.degraded_mode else 12.0
        if dist > 1.0:
            ux = (self.home_x - self.x) / dist
            uy = (self.home_y - self.y) / dist
            headwind = -(self.wind_vx * ux + self.wind_vy * uy)
            eff_speed = max(4.5, cruise_speed - max(0.0, headwind))
        else:
            eff_speed = cruise_speed
        time_hr = (dist / eff_speed + 12.0) / 3600.0
        mah_needed = (self.sizing["i_hover_a"] * 1.25) * 1000.0 * time_hr
        res = min(self._RTL_SOC_CAP, (mah_needed / self.cap_mah) * 100.0 + 10.0)
        self._rtl_soc_cache = (now_t, self.x, self.y, res)
        return res

    def _apply_horiz_dynamics(self, cmd_vx, cmd_vy, dt, max_tilt, max_h_speed, kv=4.2):
        """Force-limited horizontal velocity controller obeying tilt saturation & aerodynamic wind drag."""
        wp = WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])
        drag_mult = float(wp.get("drag_mult", 1.0))
        rel_vx = self.vx - self.wind_vx
        rel_vy = self.vy - self.wind_vy
        air_spd = math.hypot(rel_vx, rel_vy)
        # Combined linear + quadratic parasitic drag deceleration (m/s^2)
        drag_coeff = (0.22 + 0.012 * air_spd) * drag_mult
        ax_drag = drag_coeff * rel_vx
        ay_drag = drag_coeff * rel_vy

        # Desired specific horizontal thrust force (outer velocity loop + drag feed-forward)
        ax_req = kv * (cmd_vx - self.vx) + ax_drag
        ay_req = kv * (cmd_vy - self.vy) + ay_drag

        # Physical tilt & thrust-to-weight saturation: level-flight max horiz accel = min(g*tan(max_tilt), sqrt((T_max/m)^2 - g^2))
        t_over_m = self._max_thrust_n() / max(0.1, self.current_mass_kg)
        a_thrust_lim = math.sqrt(max(0.25, t_over_m * t_over_m - GRAVITY * GRAVITY))
        a_tilt_lim = GRAVITY * math.tan(math.radians(max(5.0, min(65.0, max_tilt))))
        a_max = min(a_tilt_lim, a_thrust_lim)
        # VTOL rear pusher adds forward thrust authority when in cruise/fast transit
        if self.frame.get("style") == "vtol" and not self.degraded_mode:
            a_max = max(a_max, 9.2)

        req_mag = math.hypot(ax_req, ay_req)
        if req_mag > a_max and req_mag > 1e-6:
            s = a_max / req_mag
            ax_thr, ay_thr = ax_req * s, ay_req * s
        else:
            ax_thr, ay_thr = ax_req, ay_req

        ax_net = ax_thr - ax_drag
        ay_net = ay_thr - ay_drag
        new_vx = self.vx + ax_net * dt
        new_vy = self.vy + ay_net * dt
        # Clamp commanded groundspeed only when thrust isn't overpowered by wind
        spd = math.hypot(new_vx, new_vy)
        cap = max(max_h_speed * 1.15, math.hypot(self.wind_vx, self.wind_vy) + 4.0)
        if spd > cap and spd > 1e-6:
            sc = cap / spd
            new_vx, new_vy = new_vx * sc, new_vy * sc

        rad = math.radians(self.yaw_deg)
        fwd_x, fwd_y = math.sin(rad), -math.cos(rad)
        right_x, right_y = math.cos(rad), math.sin(rad)
        a_fwd = ax_thr * fwd_x + ay_thr * fwd_y
        a_right = ax_thr * right_x + ay_thr * right_y
        pitch_deg = _clamp(math.degrees(math.atan2(a_fwd, GRAVITY)), -max_tilt, max_tilt)
        roll_deg = _clamp(math.degrees(math.atan2(a_right, GRAVITY)), -max_tilt, max_tilt)
        tilt_deg = min(max_tilt, math.degrees(math.atan2(math.hypot(ax_thr, ay_thr), GRAVITY)))
        return new_vx, new_vy, tilt_deg, roll_deg, pitch_deg

    def _move_towards(self, tx, ty, speed_mps, dt):
        dx = tx - self.x
        dy = ty - self.y
        dist = math.hypot(dx, dy)
        max_tilt = MAX_TILT_DEGRADED_DEG if self.degraded_mode else float(self.frame.get("max_tilt_deg", MAX_TILT_NORMAL_DEG))
        if dist < 1e-3:
            vx, vy, tilt_req, roll_est, pitch_est = self._apply_horiz_dynamics(0.0, 0.0, dt, max_tilt, speed_mps)
            return vx, vy, tilt_req, dist, (roll_est, pitch_est)
        ux, uy = dx / dist, dy / dist
        # Braking distance curve so waypoint convergence is crisp without overshoot
        v_target = min(speed_mps, max(0.0, dist * 2.4))
        cmd_vx, cmd_vy = ux * v_target, uy * v_target
        if dist > 0.35:
            self.yaw_deg = math.degrees(math.atan2(dx, -dy)) % 360.0
        vx, vy, tilt_req, roll_est, pitch_est = self._apply_horiz_dynamics(cmd_vx, cmd_vy, dt, max_tilt, speed_mps, kv=4.2)
        return vx, vy, tilt_req, dist, (roll_est, pitch_est)

    def _stick_world_axes(self):
        """Chuyển hướng lái (stick_roll, stick_pitch) sang vector thế giới theo MAP hoặc FPV."""
        if self.heading_mode == "FPV":
            rad = math.radians(self.yaw_deg)
            fwd_x, fwd_y = math.sin(rad), -math.cos(rad)
            right_x, right_y = math.cos(rad), math.sin(rad)
        else:
            fwd_x, fwd_y = 0.0, -1.0
            right_x, right_y = 1.0, 0.0
        wx = self.stick_pitch * fwd_x + self.stick_roll * right_x
        wy = self.stick_pitch * fwd_y + self.stick_roll * right_y
        mag = math.hypot(wx, wy)
        if mag > 1.0:
            wx /= mag
            wy /= mag
        return wx, wy

    def scan_radius_m(self):
        """Bán kính quét Camera phụ thuộc trực tiếp vào độ cao z."""
        fov_rad = math.radians(self.payload["fov_deg"] / 2.0)
        return max(6.0, self.z * math.tan(fov_rad))

    def step(self, dt=None):
        """Tiến mô phỏng 1 bước thời gian dt (giây)."""
        now = time.perf_counter()
        dt = min(now - self._last_perf, 0.1) if dt is None else _clamp(dt, 1e-4, 0.1)
        self._last_perf = now
        if self.mission_state == "PAUSED":
            return

        if self.mission_state == "PLAYING" and self.armed:
            self.flight_time += dt
        self.sim_time += dt
        if self.active_effect_timer > 0.0:
            self.active_effect_timer = max(0.0, self.active_effect_timer - dt)
        if self.dropped_crate_state and not self.dropped_crate_state["on_ground"]:
            self.dropped_crate_state["z"] = max(0.0, self.dropped_crate_state["z"] - 3.5 * dt)
            if self.dropped_crate_state["z"] <= 0.0:
                self.dropped_crate_state["on_ground"] = True

        if self.mission_state in ("VICTORY", "FAILED"):
            if self.mode == "CRASHED" and self.z > 0.0:
                self.vz -= GRAVITY * 0.85 * dt
                self.z = max(0.0, self.z + self.vz * dt)
            return

        if self.mission_state == "PLAYING":
            if not self.testing and self.armed:
                self.time_remaining_s = max(0.0, self.time_remaining_s - dt)
            if self.time_remaining_s <= 0.0:
                self.log_event("HẾT GIỜ: Đã quá thời gian thực hiện nhiệm vụ!")
                self._trigger_fail("HẾT THỜI GIAN NHIỆM VỤ")
                return
            if self._victory_delay_s >= 0.0:
                self._victory_delay_s -= dt
                if self._victory_delay_s <= 0.0:
                    self._trigger_victory()
                    return

        if self.mode == "DISARMED":
            self.rotor_state=[]
            self.motor_forces=[]
            self.current_a = 0.4
            self.roll_deg = self.pitch_deg = self.tilt_deg = 0.0
            self.voltage_per_cell = self._ocv_per_cell()
            self.voltage_v = self.voltage_per_cell * self.battery["cells"]
            return

        if self.mode == "CRASHED":
            if self.z > 0.0:
                self.vz -= GRAVITY * 0.85 * dt
                self.z = max(0.0, self.z + self.vz * dt)
            self.current_a, self.roll_deg, self.pitch_deg = 0.2, 45.0, -25.0
            self._trigger_fail(self.crashed_reason or "UAV GẶP SỰ CỐ RƠI")
            return

        if self.combo_timer > 0.0:
            self.combo_timer = max(0.0, self.combo_timer - dt)
            if self.combo_timer <= 0.0:
                self.combo_count = 0
        if self.boost_active and self.armed and self.mode in ("POS_HOLD", "STABILIZE") and self.boost_pct > 0.0:
            self.boost_pct = max(0.0, self.boost_pct - 32.0 * dt)
            if self.boost_pct <= 0.0:
                self.boost_active = False
        else:
            self.boost_active = False
            self.boost_pct = min(100.0, self.boost_pct + 14.0 * dt)

        max_tilt = MAX_TILT_DEGRADED_DEG if self.degraded_mode else float(self.frame.get("max_tilt_deg", MAX_TILT_NORMAL_DEG))
        base_h_speed = 9.0 if self.degraded_mode else float(self.frame.get("max_speed_mps", 15.0))
        max_h_speed = base_h_speed * (1.42 if self.boost_active else 1.0)

        # Cập nhật thời tiết thực tế (gió giật chu kỳ + phễu lốc xoáy 3D di động)
        wp = WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])
        self._vortex_updraft = 0.0
        self.in_vortex = False
        if self._vortex_cooldown > 0.0:
            self._vortex_cooldown = max(0.0, self._vortex_cooldown - dt)
        if not self.testing and wp["gust_mps"] > 0.0 and self.z > 0.4:
            t_w = self.sim_time
            g_amp = wp["gust_mps"]
            self._gust_vx = g_amp * (0.62 * math.sin(t_w * 0.85) + 0.38 * math.sin(t_w * 2.13 + 1.1))
            self._gust_vy = g_amp * (0.58 * math.cos(t_w * 0.72 + 0.4) + 0.42 * math.sin(t_w * 1.91))
        else:
            self._gust_vx = 0.0
            self._gust_vy = 0.0
        self.wind_vx = self._base_wind_xy[0] * wp["wind_mult"] + self._gust_vx
        self.wind_vy = self._base_wind_xy[1] * wp["wind_mult"] + self._gust_vy

        swirl_vx = swirl_vy = 0.0
        if wp["tornado"]:
            t_w = self.sim_time
            tx = 300.0 + 135.0 * math.sin(t_w * 0.16)
            ty = 225.0 + 82.0 * math.sin(t_w * 0.32)
            self.tornado_xy = [tx, ty]
            if self.z > 0.4:
                dx_v = self.x - tx
                dy_v = self.y - ty
                dist_v = math.hypot(dx_v, dy_v)
                if dist_v < 68.0:
                    self.in_vortex = True
                    strength = 1.0 - dist_v / 68.0
                    inv_d = 1.0 / max(dist_v, 1.5)
                    # Tiếp tuyến xoáy + lực hút nhẹ vào tâm phễu
                    swirl_vx = (-dy_v * inv_d * 14.0 - dx_v * inv_d * 4.2) * strength
                    swirl_vy = (dx_v * inv_d * 14.0 - dy_v * inv_d * 4.2) * strength
                    self.wind_vx += swirl_vx * 0.65
                    self.wind_vy += swirl_vy * 0.65
                    self._vortex_updraft = (math.sin(t_w * 4.2) * 1.4 + 2.2) * strength
                    if self._vortex_cooldown <= 0.0:
                        self._vortex_cooldown = 3.5
                        self.emit_gameplay_event("VORTEX", strength=round(strength, 2))
                        self.log_event("CẢNH BÁO LỐC XOÁY: Drone bị cuốn vào rìa phễu xoáy!")

        # 1. Điều hướng ngang & góc nghiêng (+ lọc mượt quán tính cho MỌI chế độ bay!)
        if self._impact_cooldown_s > 0.0:
            self._impact_cooldown_s = max(0.0, self._impact_cooldown_s - dt)
        old_angles = self.roll_deg, self.pitch_deg
        desired_vx, desired_vy, req_tilt, aborted = self._step_horizontal_guidance(dt, max_tilt, max_h_speed)
        if aborted:
            return
        # Cascaded inertia-aware Roll/Pitch rate-loop damping across all manual/hold modes
        if self.mode in ("POS_HOLD", "STABILIZE", "LOITER", "RTL_CLIMB", "RTL_DESCEND", "LAND"):
            if not hasattr(self, "attitude_rates"):
                self.attitude_rates = [0.0, 0.0]
            bx, by = getattr(self, "_bounce_tilt", [0.0, 0.0])
            self._bounce_tilt = [bx * math.exp(-dt / 0.22), by * math.exp(-dt / 0.22)]
            # Rotational inertia scales realistically with airframe mass & arm span
            arm_l = ARM_LENGTHS.get(self.frame["num_motors"], 1.05)
            tau_inertia = _clamp(0.055 + 0.012 * self.current_mass_kg * (arm_l ** 2), 0.06, 0.14)
            angles = []
            for i, (old, cmd, pid_rp) in enumerate(zip(old_angles, (self.roll_deg + bx, self.pitch_deg + by), (self.pid_roll, self.pid_pitch))):
                error=cmd-old
                pid_rp.integral=_clamp(pid_rp.integral+error*dt,-pid_rp.i_limit,pid_rp.i_limit)
                demanded=_clamp(pid_rp.kp*error + pid_rp.ki*pid_rp.integral
                                -pid_rp.kd*self.attitude_rates[i],-130.,130.)
                self.attitude_rates[i] += (demanded - self.attitude_rates[i]) * (1.0 - math.exp(-dt / tau_inertia))
                angles.append(_clamp(old + self.attitude_rates[i] * dt, -max_tilt, max_tilt))
            self.roll_deg, self.pitch_deg = angles
            req_tilt = min(max_tilt, math.hypot(*angles))
        h_spd_now = math.hypot(desired_vx, desired_vy)
        # Track real horizontal jerk (Δa/Δt) to evaluate smooth throttle braking vs abrupt reversals
        accel_now = (h_spd_now - self._prev_h_spd) / max(dt, 1e-4)
        jerk = abs(accel_now - getattr(self, "_prev_accel", 0.0)) / max(dt, 1e-4)
        if self._prev_h_spd > 3.5 and jerk > 48.0 and self._impact_cooldown_s <= 0.0:
            self.brake_smooth_score = max(0.0, self.brake_smooth_score - min(1.8, (jerk - 48.0) * dt * 0.12))
        self._prev_accel = accel_now
        self._prev_h_spd = h_spd_now
        self.vtol_cruise = (self.frame.get("style") == "vtol") and (self.z > 2.5) and (h_spd_now >= 10.5)
        if self.vtol_cruise and self.mode in ("POS_HOLD", "STABILIZE") and abs(self.stick_yaw) < 0.05 and abs(self.stick_roll) > 0.05:
            # Coordinated bank-to-turn yaw coupling only when the pilot actively banks to turn (not wind crabbing)
            self.yaw_deg = (self.yaw_deg + self.roll_deg * 1.15 * dt) % 360.0

        # 2. Vị trí ngang, Geofence, NFZ & mục tiêu tự lái
        self.tilt_deg = req_tilt
        prev_x, prev_y, prev_z = self.x, self.y, self.z
        self.vx, self.vy = desired_vx, desired_vy
        drift_x = self._gust_vx * 0.14 if (wp["gust_mps"] > 0.0 and self.mode == "POS_HOLD" and self.z > 0.4) else 0.0
        drift_y = self._gust_vy * 0.14 if (wp["gust_mps"] > 0.0 and self.mode == "POS_HOLD" and self.z > 0.4) else 0.0
        if self.in_vortex:
            v_gain = 0.55 if self.mode == "STABILIZE" else 0.28
            drift_x += swirl_vx * v_gain
            drift_y += swirl_vy * v_gain
        self.x += (self.vx + drift_x) * dt
        self.y += (self.vy + drift_y) * dt
        self._step_geofence_and_targets(dt, prev_x, prev_y)

        # 3. Bộ điều khiển PID trục Z + va chạm tán cây
        max_thrust_n = self._max_thrust_n()
        if self._step_vertical_pid(dt, max_thrust_n, (prev_x, prev_y, prev_z)):
            return

        # 4. Pin LiPo, sóng RSSI, va chạm địa hình, Smart RTL & hoàn thành
        self._step_battery_and_failsafes(dt, max_thrust_n, (prev_x, prev_y, prev_z))

    def _step_horizontal_guidance(self, dt, max_tilt, max_h_speed):
        if self.mode == "IDLE_ARMED":
            self.target_alt = 0.0
            self.roll_deg = self.pitch_deg = 0.0
            if self.stick_thr > 0.2:
                self.mode = self.manual_flight_mode
                self.target_alt = max(2.0, self.z + 4.0)
                self.mission_state = "PLAYING"
                self.emit_gameplay_event("TAKEOFF", alt=self.target_alt)
            return 0.0, 0.0, 0.0, False

        if self.mode in ("POS_HOLD", "STABILIZE"):
            vx, vy, tilt = self._step_manual_guidance(dt, max_tilt, max_h_speed)
            return vx, vy, tilt, False

        if self.mode == "AUTO":
            return self._step_auto_guidance(dt, max_h_speed)

        if self.mode == "LOITER":
            vx, vy, req_tilt, r_e, p_e = self._apply_horiz_dynamics(0.0, 0.0, dt, max_tilt, max_h_speed, kv=3.6)
            self.roll_deg, self.pitch_deg = r_e, p_e
            return vx, vy, req_tilt, False

        if self.mode == "RTL_CLIMB":
            self.target_alt = max(self.target_alt, self.rtl_alt)
            vx, vy, req_tilt, r_e, p_e = self._apply_horiz_dynamics(0.0, 0.0, dt, min(max_tilt, 25.0), max_h_speed, kv=3.6)
            self.roll_deg, self.pitch_deg = r_e, p_e
            if self.z >= self.target_alt - 1.5:
                self.mode = "RTL_CRUISE"
                self.log_event(f"RTL Pha 2: Đã đạt {self.z:.1f}m -> Bay ngang theo Grid A* về HOME.")
            return vx, vy, req_tilt, False

        if self.mode == "RTL_CRUISE":
            self.target_alt = self.rtl_alt
            if self.rtl_idx < len(self.rtl_route):
                rx, ry = self.rtl_route[self.rtl_idx]
                vx, vy, req_tilt, dist, (r_e, p_e) = self._move_towards(rx, ry, max_h_speed, dt)
                self.roll_deg, self.pitch_deg = r_e, p_e
                at_final_leg = self.rtl_idx == len(self.rtl_route) - 1
                if dist < (0.04 if at_final_leg else 8.0):
                    self.rtl_idx += 1
                return vx, vy, req_tilt, False
            self.mode = "RTL_DESCEND"
            self.log_event("RTL Pha 3: Đã về đỉnh HOME -> Hạ cánh êm.")
            return 0.0, 0.0, 0.0, False

        if self.mode in ("RTL_DESCEND", "LAND"):
            desc_rate = 0.8 if self.z < 6.0 else 1.3
            self.target_alt = max(0.0, self.target_alt - desc_rate * dt)
            if self.mode == "RTL_DESCEND":
                dx_h, dy_h = self.home_x - self.x, self.home_y - self.y
                cmd_vx = _clamp(dx_h * 2.5, -3.0, 3.0)
                cmd_vy = _clamp(dy_h * 2.5, -3.0, 3.0)
            else:
                cmd_vx = cmd_vy = 0.0
            vx, vy, req_tilt, r_e, p_e = self._apply_horiz_dynamics(cmd_vx, cmd_vy, dt, min(max_tilt, 20.0), max_h_speed, kv=4.0)
            self.roll_deg, self.pitch_deg = r_e, p_e
            return vx, vy, req_tilt, False

        return self.vx, self.vy, 0.0, False

    def _step_manual_guidance(self, dt, max_tilt, max_h_speed):
        # Smooth RC low-pass stick shaping so tapping keyboard keys never snaps or jerks the UAV
        raw = (self.stick_pitch, self.stick_roll, self.stick_thr, self.stick_yaw)
        if not hasattr(self, "_smooth_sticks"):
            self._smooth_sticks = list(raw)
        for i, rv in enumerate(raw):
            tau = 0.045 if abs(rv) > abs(self._smooth_sticks[i]) else 0.14
            self._smooth_sticks[i] += (rv - self._smooth_sticks[i]) * (1.0 - math.exp(-dt / tau))
            if abs(self._smooth_sticks[i]) < 0.002 and rv == 0.0:
                self._smooth_sticks[i] = 0.0
        sp, sr, st, sy = self._smooth_sticks

        if abs(sy) > 0.01:
            self.yaw_deg = (self.yaw_deg + sy * 88.0 * dt) % 360.0
        # Giữ sàn an toàn 1.5m khi bay tay; hạ cánh hẳn bằng phím L/H.
        self.target_alt = _clamp(self.target_alt + st * 8.2 * dt, 1.5, 100.0)

        # Build world direction using smoothed sticks
        if self.heading_mode == "FPV":
            rad = math.radians(self.yaw_deg)
            fwd_x, fwd_y = math.sin(rad), -math.cos(rad)
            right_x, right_y = math.cos(rad), math.sin(rad)
        else:
            fwd_x, fwd_y = 0.0, -1.0
            right_x, right_y = 1.0, 0.0
        wx = sp * fwd_x + sr * right_x
        wy = sp * fwd_y + sr * right_y
        mag = math.hypot(wx, wy)
        if mag > 1.0:
            wx /= mag
            wy /= mag

        if self.mode == "POS_HOLD":
            braking = (mag < 0.04 and math.hypot(self.vx, self.vy) > 0.8)
            cmd_vx = 0.0 if braking else wx * max_h_speed
            cmd_vy = 0.0 if braking else wy * max_h_speed
            if self.heading_mode == "MAP" and abs(sy) < 0.05 and math.hypot(wx, wy) > 0.15:
                target_yaw = math.degrees(math.atan2(wx, -wy)) % 360.0
                diff = (target_yaw - self.yaw_deg + 180.0) % 360.0 - 180.0
                self.yaw_deg = (self.yaw_deg + diff * (1.0 - math.exp(-3.6 * dt))) % 360.0
            kv = 2.8 if braking else 4.8
            desired_vx, desired_vy, tilt_deg, roll_deg, pitch_deg = self._apply_horiz_dynamics(
                cmd_vx, cmd_vy, dt, max_tilt, max_h_speed, kv=kv
            )
            self.roll_deg = roll_deg
            self.pitch_deg = pitch_deg
            return desired_vx, desired_vy, tilt_deg

        # STABILIZE: nghiêng thân trực tiếp -> trôi theo quán tính & gió
        # Both FPV and MAP commands have already been normalized in world
        # space. Project them onto the current body axes for attitude and thrust.
        yaw = math.radians(self.yaw_deg)
        sn, cs = math.sin(yaw), math.cos(yaw)
        self.pitch_deg = (wx*sn - wy*cs) * max_tilt
        self.roll_deg = (wx*cs + wy*sn) * max_tilt
        req_tilt = min(max_tilt, math.hypot(self.pitch_deg, self.roll_deg))

        f_horiz = self._max_thrust_n() * max(0.35, self.throttle) * math.sin(math.radians(req_tilt))
        dir_mag = math.hypot(wx, wy)
        fx = f_horiz * (wx / dir_mag) if dir_mag > 1e-4 else 0.0
        fy = f_horiz * (wy / dir_mag) if dir_mag > 1e-4 else 0.0
        drag_k = 0.55 * WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])["drag_mult"]
        ax = (fx / self.current_mass_kg) - drag_k * (self.vx - self.wind_vx)
        ay = (fy / self.current_mass_kg) - drag_k * (self.vy - self.wind_vy)
        desired_vx, desired_vy = self.vx + ax * dt, self.vy + ay * dt
        spd = math.hypot(desired_vx, desired_vy)
        if spd > max_h_speed * 1.2:
            scale = (max_h_speed * 1.2) / spd
            desired_vx, desired_vy = desired_vx * scale, desired_vy * scale
        return desired_vx, desired_vy, req_tilt

    def _step_auto_guidance(self, dt, max_h_speed):
        if self.wp_index >= len(self.waypoints):
            self.log_event("Hoàn tất toàn bộ Waypoints -> Tự kích hoạt Smart RTL về căn cứ.")
            self.start_rtl(reason="Hoàn thành lộ trình")
            return 0.0, 0.0, 0.0, False

        wp = self.waypoints[self.wp_index]
        self.target_alt = wp["alt"]
        if self.wp_dwell_s > 0.0:
            self.wp_dwell_s -= dt
            req_tilt = min(15.0, math.hypot(self.wind_vx, self.wind_vy) * 1.6)
            self.roll_deg, self.pitch_deg = req_tilt * 0.5, 0.0
            if wp["action"] == "PHUN NƯỚC" and self.spray_remaining_kg > 0.05 and self.z <= 12.5:
                spray_amt = min(self.spray_remaining_kg, self.payload.get("spray_rate_kg_s", 0.25) * dt)
                self.spray_remaining_kg -= spray_amt
                self.active_effect_type = "SPRAY"
                self.active_effect_timer = 0.15
                self.current_mass_kg = max(0.5, self.current_mass_kg - spray_amt)
                if wp["target_name"] in self.target_progress:
                    self.target_progress[wp["target_name"]] = min(100.0, self.target_progress[wp["target_name"]] + 34.0 * dt)
                    if self.target_progress[wp["target_name"]] >= 100.0:
                        self._complete_target(wp["target_name"], points=400)
            if self.wp_dwell_s <= 0.0:
                self.wp_index += 1
            return 0.0, 0.0, req_tilt, False

        if wp["action"] == "VƯỢT CỔNG":
            gates = self.mission["targets"]
            idx = self.next_gate_idx
            if idx >= len(gates) or wp["target_name"] in self.completed_targets:
                self.wp_index += 1
                return 0.,0.,0.,False
            g = gates[idx]
            ax, ay = self.mission["home"] if not idx else (gates[idx-1]["x"],gates[idx-1]["y"])
            nx, ny = g["x"]-ax, g["y"]-ay
            scale = (3 if wp.get("entering") else -3) / max(.001,math.hypot(nx,ny))
            vx,vy,tilt,d,angles = self._move_towards(g["x"]+nx*scale,g["y"]+ny*scale,max_h_speed,dt)
            if d < .6:
                wp["entering"] = not wp.get("entering") and abs(self.z-g["alt"]) < 1.5
            self.roll_deg,self.pitch_deg = angles
            return vx,vy,tilt,False

        desired_vx, desired_vy, req_tilt, dist, (r_e, p_e) = self._move_towards(wp["x"], wp["y"], max_h_speed, dt)
        self.roll_deg, self.pitch_deg = r_e, p_e
        arrival_radius = 0.6 if self.testing or wp["action"] in ("PHUN NƯỚC","VƯỢT CỔNG") else 8.0
        if dist < arrival_radius and abs(self.z - wp["alt"]) < 1.5 and abs(self.vz) < 2.2:
            act, tname = wp["action"], wp["target_name"]
            if act == "THẢ HÀNG":
                self.trigger_payload()
                self.wp_dwell_s = 3.5
            elif act == "PHUN NƯỚC":
                if self.spray_remaining_kg <= 0.05:
                    self.start_rtl(reason="Hết nước")
                    return desired_vx, desired_vy, req_tilt, True
                self.log_event(f"Đang phun nước dập {tname}!")
                self.wp_dwell_s = 3.0
            elif act in ("QUÉT CAMERA", "QUAY 4K"):
                if tname not in self.completed_targets:
                    self._complete_target(tname, points=350)
                    self.log_event(f"Camera AI quét hoàn tất {tname} (Bán kính {self.scan_radius_m():.1f}m).")
                self.wp_index += 1
            else:
                self._complete_target(tname, points=300)
                self.wp_index += 1
        return desired_vx, desired_vy, req_tilt, False

    def crossed_gate(self, idx, px, py):
        targets = self.mission["targets"]
        g = targets[idx]
        ax, ay = self.mission["home"] if not idx else (targets[idx-1]["x"], targets[idx-1]["y"])
        nx, ny = g["x"]-ax, g["y"]-ay
        d0 = (px-g["x"])*nx + (py-g["y"])*ny
        d1 = (self.x-g["x"])*nx + (self.y-g["y"])*ny
        if not d0 < 0 <= d1:
            return False
        t = -d0/(d1-d0)
        return math.dist((px+t*(self.x-px),py+t*(self.y-py),self.z),
                         (g["x"],g["y"],g["alt"])) <= 5.8

    def _step_geofence_and_targets(self, dt, prev_x, prev_y):
        gx1, gy1, gx2, gy2 = self.mission["geofence"]
        if not (gx1 <= self.x <= gx2 and gy1 <= self.y <= gy2):
            self.x, self.y = _clamp(self.x, gx1, gx2), _clamp(self.y, gy1, gy2)
            if self.mode == "AUTO":
                self.log_event("GEOFENCE CẢNH BÁO: Chạm rào ảo -> Chuyển LOITER!")
                self.set_loiter()
        self.distance_traveled_m += math.hypot(self.x - prev_x, self.y - prev_y)

        inside_nfz = any(
            math.hypot(self.x - z["x"], self.y - z["y"]) <= z["r"] for z in self.mission["nfz_zones"]
        ) and self.z > 0.5
        self.in_nfz_warning = inside_nfz
        if inside_nfz and not self._nfz_logged:
            self._nfz_logged = True
            self.nfz_penalties += 1
            self.score = max(0, self.score - 100)
            self.emit_gameplay_event("NFZ_WARN")
            self.log_event("CẢNH BÁO ĐỎ: UAV đang xâm nhập VÙNG CẤM BAY (NFZ)! (-100đ) Hãy lái thoát ra ngay!")
        elif not inside_nfz:
            self._nfz_logged = False

        if self.z > 2.0 and self.mode in ("POS_HOLD", "STABILIZE", "AUTO"):
            scan_r = self.scan_radius_m()
            for idx_t, tgt in enumerate(self.mission["targets"]):
                tname = tgt["name"]
                if self.target_progress.get(tname, 0.0) >= 100.0:
                    continue
                d_tgt = math.hypot(self.x - tgt["x"], self.y - tgt["y"])
                act = tgt.get("action", "")
                if self.mode == "AUTO" and act != "VƯỢT CỔNG":
                    continue
                if act == "BAY QUA" and d_tgt <= 36.0:
                    self._complete_target(tname, points=350)
                    self.log_event(f"ĐÃ VƯỢT MỤC TIÊU {tname} (+350đ)!")
                elif act == "VƯỢT CỔNG":
                    if idx_t == self.next_gate_idx and self.crossed_gate(idx_t, prev_x, prev_y):
                        self.combo_count += 1
                        self.combo_timer = 14.0
                        pts = 300 + self.combo_count * 60
                        self._complete_target(tname, points=pts)
                        self.emit_gameplay_event("GATE_PASS", name=tname, combo=self.combo_count, points=300 + self.combo_count * 60)
                        self.log_event(f"VƯỢT CỔNG {tname}! Combo x{self.combo_count} (+{pts}đ)")
                elif act in ("QUÉT CAMERA", "QUAY 4K") and self.payload["type"] in ("camera", "cinema_cam") and d_tgt <= scan_r:
                    new_p = min(100.0, self.target_progress[tname] + 45.0 * dt)
                    self.target_progress[tname] = new_p
                    if new_p >= 100.0:
                        self._complete_target(tname, points=350)
                        self.log_event(f"HOÀN THÀNH QUAY/QUÉT {tname}!")

    def _step_vertical_pid(self, dt, max_thrust_n, prev_pos):
        cos_tilt = max(0.65, math.cos(math.radians(self.tilt_deg)))
        if self.mode == "IDLE_ARMED":
            self.throttle, self.vz = 0.08, 0.0
            return False

        actual_hover_base = (self.current_mass_kg * GRAVITY) / max(max_thrust_n, 1.0)
        self.est_hover_throttle += (actual_hover_base - self.est_hover_throttle) * min(1.0, dt * 0.25)
        if getattr(self, "closed_loop_sensors", False) and hasattr(self, "sensors"):
            # True 2-state complementary altitude/velocity estimator using measured IMU + Baro ONLY (zero ground-truth vz)
            sr = self.sensors.last_reading
            baro_z = float(sr.get("baro", {}).get("alt_m", self._est_z))
            imu = sr.get("imu", {})
            ax_b = float(imu.get("ax_mps2", 0.0))
            ay_b = float(imu.get("ay_mps2", 0.0))
            az_b = float(imu.get("az_mps2", GRAVITY))
            pr = math.radians(float(self.pitch_deg))
            rr = math.radians(float(self.roll_deg))
            cp, sp = math.cos(pr), math.sin(pr)
            cr, sr_a = math.cos(rr), math.sin(rr)
            az_world = (-sp * ax_b + cp * sr_a * ay_b + cp * cr * az_b) - GRAVITY
            est_z = self._est_z + self._est_vz * dt + 0.5 * az_world * dt * dt
            est_vz = self._est_vz + az_world * dt
            innov = baro_z - est_z
            self._est_z = max(0.0, est_z + 3.2 * innov * dt)
            self._est_vz = _clamp(est_vz + 2.6 * innov * dt, -8.0, 9.0)
            measured_z = self._est_z
        else:
            measured_z = max(0.0, self.z + random.uniform(-0.004, 0.004))
            self._est_z = self.z
            self._est_vz = self.vz
        raw_throttle = self.pid_z.compute(self.target_alt, measured_z, self.est_hover_throttle, dt=dt)
        self.throttle = min(1.0, raw_throttle / max(cos_tilt, 0.72))

        wp = WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])
        downdraft = wp["downdraft_mps"] if self.z > 0.6 else 0.0
        # Educational model: distribute the requested thrust among individual motors.
        n = self.frame["num_motors"]
        active = n - int(self.degraded_mode)
        weights = []
        for i in range(n):
            a = math.tau*(i+.5)/n
            tilt = self.roll_deg*math.sin(a) + self.pitch_deg*math.cos(a)
            weights.append(0. if self.degraded_mode and i == 0 else 1. + .004*tilt)
        total = sum(weights)
        command = [max_thrust_n*min(1/active, self.throttle*w/total) for w in weights]
        # First-order ESC/rotor response, illustrative 35 ms time constant.
        if len(self.rotor_state)!=n:
            self.rotor_state=[0.]*n
        gain=1.-math.exp(-dt/.035)
        self.motor_forces=[0. if not target and self.degraded_mode and i==0
                           else old+gain*(target-old)
                           for i,(old,target) in enumerate(zip(self.rotor_state,command))]
        self.rotor_state=self.motor_forces.copy()
        vertical_thrust_n = sum(self.motor_forces)*cos_tilt
        if self.frame.get("style") == "vtol":
            # Illustrative wing area 0.32 m², smooth transition and lift loss at high incidence.
            v = math.hypot(self.vx-self.wind_vx,self.vy-self.wind_vy)
            qS = .5*1.225*v*v*.32
            alpha = 5 - math.degrees(math.atan2(self.vz,max(v,.1)))
            cl = max(-1.,min(1.1, .085*alpha))*max(0.,min(1.,(30-abs(alpha))/15))
            blend = max(0.,min(1.,(v-7)/8))*min(1.,max(0.,self.z/3))
            self.wing_lift = min(.85*self.current_mass_kg*GRAVITY,qS*max(0.,cl)*blend)
            self.drag_n = qS*(.038+.055*cl**2)*blend
            relief = min(.92,self.wing_lift/max(vertical_thrust_n,.01))
            self.motor_forces = [f*(1-relief) for f in self.motor_forces]
            vertical_thrust_n = vertical_thrust_n*(1-relief)+self.wing_lift
        # Cheeseman-Bennett Ground Effect cushion near the ground (0.15m < z < 1.5m)
        if 0.15 < self.z < 1.5 and self.armed:
            r_prop_m = max(0.06, self.prop["diameter_in"] * 0.0127)
            ratio = min(0.32, r_prop_m / (4.0 * max(self.z, 0.15)))
            ge_mult = min(1.12, 1.0 / max(0.88, 1.0 - ratio * ratio))
            vertical_thrust_n *= ge_mult
        az = (vertical_thrust_n - self.current_mass_kg * GRAVITY) / self.current_mass_kg - 0.85 * self.vz - downdraft + getattr(self, "_vortex_updraft", 0.0)
        self.vz = _clamp(self.vz + az * dt, -7.0, 8.0)
        self.z += self.vz * dt

        if self._tree_impact(prev_pos):
            return True
        if self.z <= 0.0:
            td_vs = abs(self.vz)
            if self.sim_time > 1.0 and self.mode in ("RTL_DESCEND", "LAND", "POS_HOLD", "STABILIZE"):
                self.touchdown_vs_mps = round(td_vs, 2)
                if td_vs > MAX_SAFE_LAND_VS_MPS:
                    self.hard_landing = True
                    self.landing_quality = "HARD LANDING"
                    self.landing_bonus = -80
                    self.hull_hp = max(0.0, self.hull_hp - 25.0)
                    self.log_event(f"CẢNH BÁO: HARD LANDING ({td_vs:.1f}m/s > 2.5m/s | -80đ | vỏ {self.hull_hp:.0f}% HP)!")
                elif td_vs <= 0.8:
                    self.landing_quality = "ĐÁP MƯỢT"
                    self.landing_bonus = 200
                    self.log_event(f"ĐÁP CÁNH MƯỢT ({td_vs:.2f}m/s)! Thưởng +200đ.")
                elif td_vs <= 1.8:
                    self.landing_quality = "ĐÁP CHUẨN"
                    self.landing_bonus = 100
                    self.log_event(f"ĐÁP CÁNH CHUẨN ({td_vs:.2f}m/s)! Thưởng +100đ.")
                else:
                    self.landing_quality = "HƠI MẠNH"
                    self.landing_bonus = 0
            self.z = self.vz = 0.0
            if self.mode in ("RTL_DESCEND", "LAND"):
                self.armed, self.mode, self.throttle = False, "DISARMED", 0.0
                self.log_event("Đã hạ cánh chạm đất -> Tự động DISARM.")
                if self.testing:
                    self.mission_state = "READY"
                d_home = math.hypot(self.x - self.home_x, self.y - self.home_y)
                if len(self.completed_targets) >= len(self.mission["targets"]) and self.mission["targets"]:
                    if d_home <= 14.0:
                        self._trigger_victory()
                    else:
                        self.return_home_required = True
                        self.log_event(f"Chưa về bãi đáp H (cách {d_home:.0f}m)! Hãy cất cánh bay về H để hoàn thành nhiệm vụ.")
        return False

    def _step_battery_and_failsafes(self, dt, max_thrust_n, prev_pos=None):
        v_ocv_total = self._ocv_per_cell() * self.battery["cells"]
        load_ratio = min(2.1, self.throttle / max(0.1, (self.current_mass_kg * GRAVITY) / max(max_thrust_n, 1.0)))
        wp = WEATHER_PRESETS.get(self.weather_id, WEATHER_PRESETS["clear"])
        air_spd = math.hypot(self.vx - self.wind_vx, self.vy - self.wind_vy)
        drag_w = 0.018 * (air_spd ** 2) * wp["drag_mult"]
        climb_w = self.current_mass_kg * GRAVITY * max(0.0, self.vz) * 1.35
        vtol_eff = max(.3, 1.-.68*self.wing_lift/max(.1,self.current_mass_kg*GRAVITY)) + self.drag_n*math.hypot(self.vx,self.vy)/max(1., self.sizing.get("p_hover_w", 500.))
        p_hover_base = _actuator_hover_power_w(self.current_mass_kg, self.frame["num_motors"], self.prop["diameter_in"])
        p_elec = 18.0 if self.mode == "IDLE_ARMED" else (
            ((p_hover_base * max(0.25, load_ratio ** 1.15) * vtol_eff)
             + drag_w + climb_w + self.payload["power_w"] + 12.0) * (1.0 + 0.45 * (wp["power_mult"] - 1.0))
        )
        self.current_a = p_elec / max(v_ocv_total, 8.0)
        self.rem_mah = max(0.0, self.rem_mah - self.current_a * 1000.0 * (dt / 3600.0))
        self.soc_pct = (self.rem_mah / self.cap_mah) * 100.0
        self.energy_used_wh += (p_elec * dt) / 3600.0

        self.voltage_v = max(0.0, v_ocv_total - self.current_a * self.battery["r_int_ohm"])
        self.voltage_per_cell = self.voltage_v / self.battery["cells"]

        if self.voltage_per_cell < CELL_LOW_V and not self.low_volt_warned:
            self.low_volt_warned = True
            self.log_event(f"CẢNH BÁO PIN YẾU: Sụt áp {self.voltage_per_cell:.2f}V/cell (<3.50V)!")
        if self.voltage_per_cell < CELL_CUTOFF_V and self.z > 0.3:
            self.mode = "CRASHED"
            self.crashed_reason = f"SẬP ÁP PIN LiPo ({self.voltage_per_cell:.2f}V/cell < 3.30V)"
            self.log_event(f"KHẨN CẤP: {self.crashed_reason} -> Mất nguồn trên không!")
            self._trigger_fail(self.crashed_reason)
            return

        self.rssi_pct = self._compute_rssi()
        if self.rssi_pct <= 0.5 and self.mode not in ("RTL_CLIMB", "RTL_CRUISE", "RTL_DESCEND", "LAND", "DISARMED"):
            self.start_rtl(reason="Mất sóng điều khiển RSSI=0%")

        hill_style = MAPS.get(self.map_id, MAPS["pine_valley"]).get("hill_style", "mountain")
        p0_h = prev_pos if prev_pos is not None else (self.x, self.y, self.z)
        h_samples = max(1, math.ceil(math.hypot(self.x - p0_h[0], self.y - p0_h[1], self.z - p0_h[2]) / 0.8))
        for hill in self.mission["hills"]:
            for s_i in range(h_samples + 1):
                tf = s_i / float(h_samples)
                sx = p0_h[0] + (self.x - p0_h[0]) * tf
                sy = p0_h[1] + (self.y - p0_h[1]) * tf
                sz = p0_h[2] + (self.z - p0_h[2]) * tf
                h_slope = hill_height_at(hill, sx, sy, hill_style=hill_style)
                if h_slope is not None and sz < h_slope:
                    self.x, self.y, self.z = sx, sy, sz
                    self.hull_hp = 0.0
                    self.mode = "CRASHED"
                    self.crashed_reason = f"VA CHẠM ĐỊA HÌNH/ĐÁ ({hill['name']}, z={self.z:.1f}m < {h_slope:.0f}m)"
                    self.log_event(f"SỰ CỐ: {self.crashed_reason}!")
                    self._trigger_fail(self.crashed_reason)
                    return

        if (self.z > 1.0 and not self.smart_rtl_triggered
                and self.mode in ("AUTO", "LOITER")
                # Above the hard cap, even the longest detour cannot trigger RTL.
                and self.soc_pct <= self._RTL_SOC_CAP
                and self.soc_pct <= self._required_rtl_soc()):
            self.smart_rtl_triggered = True
            self.start_rtl(reason=f"Smart Battery ({self.soc_pct:.0f}% vừa đủ về nhà)")

        if (self.mission_state == "PLAYING"
                and self.mode in ("POS_HOLD", "STABILIZE", "LOITER")
                and len(self.completed_targets) >= len(self.mission["targets"])
                and self.mission["targets"]):
            self.return_home_required = True
            if not getattr(self, "_return_home_notified", False):
                self._return_home_notified = True
                self.log_event("Đã xong mọi mục tiêu! Hãy bay về bãi đáp H rồi hạ cánh [L] hoặc [H] để hoàn thành.")

        if self.armed and self.mission_state == "PLAYING" and self.target_alt >= 0.5:
            err = self.target_alt - self.z
            self._alt_err_sq_sum += err * err
            self._alt_err_n += 1
        if hasattr(self, "sensors"):
            self.sensors.update(self, dt)
            if not self.alt_trace or self.sim_time-self.alt_trace[-1][0]>=.09999:
                sr=self.sensors.last_reading
                self.alt_trace.append((self.sim_time,self.target_alt,self.z,self.target_alt-self.z,
                                       sr["baro"]["alt_m"],sr["gps"]["alt_m"],int(self.vtol_cruise)))

        d_trail = math.hypot(self.x - self.trail[-1][0], self.y - self.trail[-1][1])
        if d_trail > 18.0:
            # Reset trail on teleport/reposition to avoid stray cross-map laser lines
            self.trail = [(self.x, self.y, self.z)]
        elif d_trail >= 2.5 or len(self.trail) < 2:
            self.trail.append((self.x, self.y, self.z))
            if len(self.trail) > 600:
                self.trail.pop(0)

    def performance_metrics(self) -> dict:
        """Engineering flight KPIs replacing arcade score emphasis."""
        dist_km = max(0.0, self.distance_traveled_m / 1000.0)
        from flight_metrics import efficiency
        wh_km = efficiency(self.energy_used_wh,self.distance_traveled_m)
        rmse = math.sqrt(self._alt_err_sq_sum / self._alt_err_n) if self._alt_err_n > 0 else 0.0
        avg_spd = self.distance_traveled_m / self.flight_time if self.flight_time >= 0.5 else 0.0
        n_tgt = len(self.mission.get("targets", []))
        m_pct = (len(self.completed_targets) / n_tgt * 100.0) if n_tgt > 0 else (100.0 if self.testing and self.flight_time > 1.0 else 0.0)
        if self.flight_time<=0:
            rating="CHƯA BAY"
        elif self.crashed_reason:
            rating = "LỖI"
        elif rmse <= 0.35 and self.voltage_per_cell >= CELL_LOW_V and self.flight_time >= 2.0:
            rating = "RMSE ≤ 0,35 m"
        elif rmse <= 1.2 and self.voltage_per_cell >= CELL_LOW_V:
            rating = "ỔN ĐỊNH"
        elif self.flight_time >= 0.5:
            rating = "CẦN CHỈNH"
        else:
            rating = "CHỜ BAY"
        return {
            "flight_time_s": round(self.flight_time, 1),
            "distance_m": round(self.distance_traveled_m, 1),
            "wh_per_km": wh_km,
            "alt_rmse_m": round(rmse, 2),
            "avg_speed_mps": round(avg_spd, 1),
            "energy_wh": round(self.energy_used_wh, 2),
            "mission_pct": round(m_pct, 0),
            "twr": round(self.sizing.get("twr", 0.0), 2),
            "hull_hp": round(getattr(self, "hull_hp", 100.0), 0),
            "brake_smooth_score": round(getattr(self, "brake_smooth_score", 100.0), 0),
            "landing_quality": getattr(self, "landing_quality", ""),
            "touchdown_vs_mps": round(getattr(self, "touchdown_vs_mps", 0.0), 2),
            "return_home_required": bool(getattr(self, "return_home_required", False)),
            "rating": rating,
        }

    def _ocv_per_cell(self):
        s = max(0.0, min(1.0, self.soc_pct / 100.0))
        return 3.42 + 0.78 * (s ** 0.75)
