# -*- coding: utf-8 -*-
"""
sensors.py — Realistic noisy UAV sensor suite (IMU, Gyro, Barometer, GPS, Magnetometer).
Separated from ground-truth dynamics so automated flight control tests remain deterministic
while telemetry, Blackbox logs, HUD, and SITL bridges expose true measured sensor values.
"""

import math
import random

# Reference datum (central Da Nang coastal coordinates for realistic GPS display)
REF_LAT_DEG = 16.047079
REF_LON_DEG = 108.206230
METERS_PER_DEG_LAT = 111132.0
METERS_PER_DEG_LON = 111320.0 * math.cos(math.radians(REF_LAT_DEG))


class SensorSuite:
    """Simulates sensor noise, slow random-walk bias and GPS HDOP."""

    def __init__(self, seed: int = 2026, noise_enabled: bool = True):
        self.noise_enabled = bool(noise_enabled)
        self._rng = random.Random(seed)
        self._baro_bias_m = 0.0
        self._imu_bias = [0.0, 0.0, 0.0]
        self._mag_bias_deg = 0.0
        self._prev_v = (0.0, 0.0, 0.0)
        self._gps_sats = 14
        self._gps_hdop = 0.8
        self._prev_angles = None
        self.last_reading = self._empty()

    def _empty(self):
        return {
            "noise_enabled": self.noise_enabled,
            "imu": {"ax_mps2": 0.0, "ay_mps2": 0.0, "az_mps2": 9.81, "gx_dps": 0.0, "gy_dps": 0.0, "gz_dps": 0.0},
            "baro": {"alt_m": 0.0, "pressure_hpa": 1013.25, "temp_c": 26.0},
            "gps": {"lat": REF_LAT_DEG, "lon": REF_LON_DEG, "alt_m": 0.0, "hdop": 0.8, "sats": 14, "fix": 3},
            "mag": {"heading_deg": 0.0},
        }

    def reset(self, seed: int = 2026):
        self._rng.seed(seed)
        self._baro_bias_m = 0.0
        self._imu_bias = [0.0, 0.0, 0.0]
        self._mag_bias_deg = 0.0
        self._prev_v = (0.0, 0.0, 0.0)
        self._prev_angles = None
        self.last_reading = self._empty()

    def _gauss(self, sigma: float) -> float:
        return self._rng.gauss(0.0, sigma) if (self.noise_enabled and sigma > 0.0) else 0.0

    def update(self, sim, dt: float = 0.01):
        """Sample sensors from ground-truth simulator state."""
        dt = max(1e-4, float(dt))
        vx, vy, vz = float(sim.vx), float(sim.vy), float(sim.vz)
        ax_true = (vx - self._prev_v[0]) / dt
        ay_true = (vy - self._prev_v[1]) / dt
        az_true = (vz - self._prev_v[2]) / dt + 9.81
        self._prev_v = (vx, vy, vz)

        # Weather degrades GPS/baro noise modestly (storm rain/tornado turbulence)
        wid = getattr(sim, "weather_id", "clear")
        w_mult = {"clear": 1.0, "windy": 1.25, "storm": 1.65, "tornado": 2.2}.get(wid, 1.0)

        if self.noise_enabled:
            # Slow bias random walks scaled by sqrt(dt)
            s_dt = math.sqrt(dt)
            self._baro_bias_m = max(-1.2, min(1.2, self._baro_bias_m + self._rng.gauss(0.0, 0.08 * w_mult * s_dt)))
            self._mag_bias_deg = max(-4.0, min(4.0, self._mag_bias_deg + self._rng.gauss(0.0, 0.2 * w_mult * s_dt)))
            for i in range(3):
                self._imu_bias[i] = max(-0.25, min(0.25, self._imu_bias[i] + self._rng.gauss(0.0, 0.02 * w_mult * s_dt)))
            self._gps_sats = max(6, min(18, int(round(15 - (w_mult - 1.0) * 4.5 + self._rng.gauss(0.0, 0.4)))))
            self._gps_hdop = round(max(0.6, min(3.8, 0.72 * w_mult + abs(self._rng.gauss(0.0, 0.06)))), 2)
        else:
            self._baro_bias_m = 0.0
            self._mag_bias_deg = 0.0
            self._imu_bias = [0.0, 0.0, 0.0]
            self._gps_sats = 16
            self._gps_hdop = 0.7

        alt_true = max(0.0, float(sim.z))
        # Map axes are east, south, up. The local IMU uses forward, left, up.
        # Positive simulation pitch is nose down and heading increases clockwise.
        yaw = math.radians(sim.yaw_deg)
        cy, sy = math.cos(yaw), math.sin(yaw)
        ax_true, ay_true = sy*ax_true-cy*ay_true, -cy*ax_true-sy*ay_true
        pr = math.radians(float(getattr(sim, "pitch_deg", 0.0)))
        rr = math.radians(float(getattr(sim, "roll_deg", 0.0)))
        cp, sp = math.cos(pr), math.sin(pr)
        cr, sr = math.cos(rr), math.sin(rr)
        ax_b = ax_true * cp - az_true * sp
        ay_b = ax_true * sp * sr + ay_true * cr + az_true * cp * sr
        az_b = ax_true * sp * cr - ay_true * sr + az_true * cp * cr

        # Throttle vibration amplifies accelerometer noise slightly
        vib = 1.0 + 0.8 * float(getattr(sim, "throttle", 0.0))
        ax_m = ax_b + self._imu_bias[0] + self._gauss(0.08 * vib * w_mult)
        ay_m = ay_b + self._imu_bias[1] + self._gauss(0.08 * vib * w_mult)
        az_m = az_b + self._imu_bias[2] + self._gauss(0.11 * vib * w_mult)

        angles = (math.degrees(rr), math.degrees(pr), -float(sim.yaw_deg))
        previous = self._prev_angles or angles
        self._prev_angles = angles
        dr, dp, dy = (((a-b+180.) % 360.-180.)/dt for a,b in zip(angles,previous))
        gx_dps = dr - dy*sp
        gy_dps = dp*cr + dy*sr*cp
        gz_dps = dy*cr*cp - dp*sr

        baro_alt = max(0.0, alt_true + self._baro_bias_m + self._gauss(0.14 * w_mult))
        pressure_hpa = 1013.25 * math.pow(max(0.1, 1.0 - 2.25577e-5 * baro_alt), 5.25588)
        temp_c = 26.5 - 0.0065 * alt_true + self._gauss(0.04)

        gps_err = 0.45 * w_mult
        gx_m = float(sim.x) + self._gauss(gps_err)
        gy_m = float(sim.y) + self._gauss(gps_err)
        gz_m = max(0.0, alt_true + self._gauss(0.75 * w_mult))
        lat = REF_LAT_DEG - (gy_m - 225.0) / METERS_PER_DEG_LAT
        lon = REF_LON_DEG + (gx_m - 300.0) / METERS_PER_DEG_LON
        heading = (float(sim.yaw_deg) + self._mag_bias_deg + self._gauss(0.55 * w_mult)) % 360.0

        self.last_reading = {
            "noise_enabled": self.noise_enabled,
            "imu": {
                "ax_mps2": round(ax_m, 2),
                "ay_mps2": round(ay_m, 2),
                "az_mps2": round(az_m, 2),
                "gx_dps": round(gx_dps + self._gauss(0.35 * vib), 2),
                "gy_dps": round(gy_dps + self._gauss(0.35 * vib), 2),
                "gz_dps": round(gz_dps + self._gauss(0.45 * vib), 2),
            },
            "baro": {
                "alt_m": round(baro_alt, 2),
                "pressure_hpa": round(pressure_hpa, 2),
                "temp_c": round(temp_c, 1),
            },
            "gps": {
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "alt_m": round(gz_m, 2),
                "x_m": round(gx_m, 2),
                "y_m": round(gy_m, 2),
                "hdop": self._gps_hdop,
                "sats": self._gps_sats,
                "fix": 3 if self._gps_sats >= 7 else 2,
            },
            "mag": {
                "heading_deg": round(heading, 1) % 360.,
            },
        }
        return self.last_reading
