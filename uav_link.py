# -*- coding: utf-8 -*-
"""
uav_link.py — Lớp cầu nối truyền thông chuẩn hóa UAVLinkAdapter (kiểu MAVLink).
Tách biệt hoàn toàn giao diện (main_app.py + WebGL 3D) khỏi bộ mô phỏng (uav_core.py).
"""


class UAVLinkAdapter:
    """Đóng gói bản tin Telemetry, trạng thái mô hình 3D và tiếp nhận lệnh điều khiển."""

    def __init__(self, simulator):
        self.sim = simulator

    def send_command(self, cmd_name, **kwargs):
        """Gửi gói lệnh COMMAND_LONG / MANUAL_CONTROL tới UAV."""
        if self.sim.mission_state=="PAUSED":
            return False,"Đang tạm dừng"
        if cmd_name == "ARM":
            return self.sim.arm(require_waypoints=kwargs.get("require_waypoints", False))
        if cmd_name == "QUICK_TAKEOFF":
            return self.sim.quick_takeoff(takeoff_alt=kwargs.get("alt", 22.0))
        if cmd_name == "DISARM":
            return self.sim.disarm()
        if cmd_name == "AUTO":
            return self.sim.start_auto()
        if cmd_name == "LOITER":
            return self.sim.set_loiter()
        if cmd_name == "SET_MANUAL_MODE":
            return self.sim.set_manual_mode(kwargs.get("mode"))
        if cmd_name == "TOGGLE_HEADING_MODE":
            return True, self.sim.toggle_heading_mode()
        if cmd_name == "SET_STICKS":
            self.sim.set_sticks(
                pitch=kwargs.get("pitch"),
                roll=kwargs.get("roll"),
                thr=kwargs.get("thr"),
                yaw=kwargs.get("yaw"),
            )
            return True, "OK"
        if cmd_name == "RTL":
            return self.sim.start_rtl(reason=kwargs.get("reason", "Lệnh Phi công"))
        if cmd_name == "LAND":
            return self.sim.start_land()
        if cmd_name == "NUDGE":
            return self.sim.nudge(
                dx=kwargs.get("dx", 0.0),
                dy=kwargs.get("dy", 0.0),
                dz=kwargs.get("dz", 0.0),
            )
        if cmd_name == "PAYLOAD_TRIGGER":
            return self.sim.trigger_payload()
        if cmd_name == "INJECT_MOTOR_FAIL":
            return self.sim.inject_motor_failure()
        if cmd_name == "TOGGLE_PAUSE":
            return True, self.sim.toggle_pause()
        if cmd_name == "MANUAL_TAKEOVER":
            return self.sim.takeover_manual(), "MANUAL"
        if cmd_name == "SET_BOOST":
            self.sim.set_boost(kwargs.get("active", False))
            return True, "BOOST"
        if cmd_name == "SET_FACE_STYLE":
            self.sim.face_style = str(kwargs.get("face_style", kwargs.get("style", "Mắt Cười")))
            return True, "FACE_STYLE"
        if cmd_name == "SET_WEATHER":
            wp = self.sim.set_weather(kwargs.get("weather_id", "clear"))
            return True, wp["label"]
        if cmd_name == "SET_MAP":
            self.sim.set_map(kwargs.get("map_id", "pine_valley"))
            return True, self.sim.map_id
        if cmd_name == "STEER_YAW":
            self.sim.steer_yaw(kwargs.get("delta_deg", 0.0))
            return True, "YAW"
        if cmd_name == "RUN_BLOCKS":
            return self.sim.compile_and_run_blocks(kwargs.get("blocks", []))
        return False, f"Lệnh không hợp lệ: {cmd_name}"

    def consume_gameplay_events(self):
        return self.sim.consume_gameplay_events()

    def read_telemetry(self):
        """Đọc tập hợp các bản tin chuẩn hóa từ UAV kèm dữ liệu mô hình & thế giới 3D."""
        s = self.sim
        spray_ratio = (
            round(s.spray_remaining_kg / s.spray_capacity_kg, 3)
            if getattr(s, "spray_capacity_kg", 0.0) > 0.0
            else 0.0
        )
        return {
            "HEARTBEAT": {
                "armed": s.armed,
                "mode": s.mode,
                "manual_flight_mode": s.manual_flight_mode,
                "heading_mode": s.heading_mode,
                "degraded": s.degraded_mode,
                "motor_failed": s.motor_failed,
                "crashed_reason": s.crashed_reason,
                "in_nfz_warning": s.in_nfz_warning,
            },
            "SYS_STATUS": {
                "voltage_v": round(s.voltage_v, 2),
                "voltage_per_cell": round(s.voltage_per_cell, 2),
                "current_a": round(s.current_a, 1),
                "soc_pct": round(s.soc_pct, 1),
                "hull_hp": round(getattr(s, "hull_hp", 100.0), 0),
                "rssi_pct": round(s.rssi_pct, 0),
                "mass_kg": round(s.current_mass_kg, 2),
                "twr_design": s.sizing["twr"],
                "hover_throttle_pct": s.sizing.get("hover_throttle_pct", 45.0),
                "disk_loading_g_dm2": s.sizing.get("disk_loading_g_dm2", 30.0),
            },
            "ATTITUDE": {
                "roll_deg": round(s.roll_deg, 1),
                "pitch_deg": round(s.pitch_deg, 1),
                "tilt_deg": round(s.tilt_deg, 1),
                "yaw_deg": round(s.yaw_deg, 1) % 360.,
                "throttle_pct": round(s.throttle * 100.0, 0),
                "sticks": {
                    "pitch": round(s.stick_pitch, 2),
                    "roll": round(s.stick_roll, 2),
                    "thr": round(s.stick_thr, 2),
                    "yaw": round(s.stick_yaw, 2),
                },
            },
            "GLOBAL_POSITION": {
                "x_m": round(s.x, 1),
                "y_m": round(s.y, 1),
                "alt_m": round(s.z, 1),
                "target_alt_m": round(s.target_alt, 1),
                "vz_mps": round(s.vz, 2),
                "vx_mps": round(s.vx, 2),
                "vy_mps": round(s.vy, 2),
                "speed_mps": round((s.vx ** 2 + s.vy ** 2) ** 0.5, 1),
                "scan_radius_m": round(s.scan_radius_m(), 1),
            },
            "MISSION_STATUS": {
                "mission_name": s.mission_name,
                "mission_brief": s.mission["brief"],
                "sim_time_s": round(s.sim_time, 1),
                "wp_index": s.wp_index,
                "wp_total": len(s.waypoints),
                "completed_targets": sorted(list(s.completed_targets)),
                "total_targets": len(s.mission["targets"]),
                "target_progress": {k: round(v, 1) for k, v in s.target_progress.items()},
                "required_rtl_soc": round(s._required_rtl_soc(), 0),
                "wind_vx": round(s.wind_vx, 1),
                "wind_vy": round(s.wind_vy, 1),
                "weather_id": getattr(s, "weather_id", "clear"),
                "gust_vx": round(getattr(s, "_gust_vx", 0.0), 1),
                "gust_vy": round(getattr(s, "_gust_vy", 0.0), 1),
                "in_vortex": bool(getattr(s, "in_vortex", False)),
                "next_gate_idx": int(getattr(s, "next_gate_idx", 0)),
                "return_home_required": bool(getattr(s, "return_home_required", False)),
                "rtl_alt": round(s.rtl_alt, 0),
            },
            "MODEL_3D": {
                "frame_id": s.frame["id"],
                "nickname": s.frame.get("nickname", ""),
                "category": s.frame.get("category", "UAV"),
                "frame_style": s.frame.get("style", "multirotor"),
                "livery": getattr(s, "livery", "Stealth Carbon"),
                "face_style": getattr(s, "face_style", "Mắt Cười"),
                "num_motors": s.frame["num_motors"],
                "max_prop_in": s.frame["max_prop_in"],
                "motor_id": s.motor["id"],
                "motor_kv": s.motor["kv"],
                "prop_diam_in": s.prop["diameter_in"],
                "battery_id": s.battery["id"],
                "battery_cells": s.battery["cells"],
                "payload_type": s.payload["type"],
                "cargo_dropped": s.cargo_dropped,
                "dropped_crate": dict(s.dropped_crate_state) if s.dropped_crate_state else None,
                "spray_ratio": spray_ratio,
                "active_effect_type": s.active_effect_type,
                "active_effect_timer": round(s.active_effect_timer, 2),
                "vtol_cruise": bool(getattr(s, "vtol_cruise", False)),
                "can_fly": s.sizing["can_fly"],
            },
            "WORLD_3D": {
                "testing": s.testing,
                "map_id": getattr(s, "map_id", s.mission.get("default_map", "pine_valley")),
                "home": list(s.mission["home"]),
                "geofence": list(s.mission["geofence"]),
                "hills": s.mission["hills"],
                "nfz_zones": s.mission["nfz_zones"],
                "targets": s.mission["targets"],
                "waypoints": s.waypoints,
                "rtl_route": s.rtl_route if s.mode.startswith("RTL_") else [],
                "trail": s.trail[-120:],
                "tornado_xy": list(getattr(s, "tornado_xy", [300.0, 225.0])),
            },
            "GAMEPLAY": {
                "mission_state": s.mission_state,
                "time_limit_s": round(s.time_limit_s, 1),
                "time_remaining_s": round(s.time_remaining_s, 1),
                "score": int(s.score),
                "grade": s.grade,
                "nfz_penalties": int(s.nfz_penalties),
                "fail_reason": s.fail_reason,
                "boost_pct": round(getattr(s, "boost_pct", 100.0), 1),
                "boost_active": bool(getattr(s, "boost_active", False)),
                "combo_count": int(getattr(s, "combo_count", 0)),
                "combo_timer": round(getattr(s, "combo_timer", 0.0), 1),
                "active_blocks": list(getattr(s, "active_blocks", [])),
            },
            "PERFORMANCE": s.performance_metrics() if hasattr(s, "performance_metrics") else {},
            "SENSOR_SUITE": dict(s.sensors.last_reading) if hasattr(s, "sensors") else {},
            "MOTOR_FORCES": [round(float(f), 3) for f in getattr(s, "motor_forces", [])],
            "EVENTS": s.events[-12:],
        }
