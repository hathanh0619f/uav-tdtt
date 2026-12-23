# -*- coding: utf-8 -*-
"""
blackbox.py — Ghi nhật ký Hộp đen mở rộng (.csv) và phân tích hiệu suất kỹ thuật.
"""

import csv, math, json, logging
import os
import tempfile
from flight_metrics import efficiency, pid_windows
from datetime import datetime
from catalog import CELL_LOW_V

_log = logging.getLogger(__name__)

CSV_COLUMNS = [
    "time_s",
    "mode",
    "x_m",
    "y_m",
    "alt_m",
    "target_alt_m",
    "tilt_deg",
    "current_a",
    "voltage_v",
    "soc_pct",
    "mass_kg", "roll_deg", "pitch_deg", "yaw_deg", "vx", "vy", "vz",
    "throttle", "motor_forces_n", "distance_m", "energy_wh", "kp", "ki", "kd",
]


class BlackboxRecorder:
    """Lưu trữ dữ liệu bay theo thời gian thực và xuất file CSV."""

    def __init__(self, sample_interval_s=0.1, max_records=36000):
        self.sample_interval_s = sample_interval_s
        self._effective_interval = sample_interval_s
        self.max_records = max(1000, int(max_records))
        self.records = []
        self._last_record_t = -1.0

    def reset(self):
        self.context = {}
        self.records.clear()
        self._effective_interval = self.sample_interval_s
        self._last_record_t = -1.0

    def record_if_due(self, sim):
        t = sim.flight_time
        if t <= 0 or sim.mission_state == "PAUSED" or t <= self._last_record_t:
            return
        if not self.records:
            self.context = dict(build=dict(sim.build_names),mission=sim.mission_name,
                                map=sim.map_id,weather=sim.weather_id,cells=sim.battery["cells"],
                                testing=sim.testing,world={k:sim.mission[k] for k in ("home","geofence","targets","hills","nfz_zones")})
        elif sim.armed and sim.mission_state == "PLAYING" and t-self._last_record_t < self._effective_interval-1e-8:
            return
        if len(self.records) >= self.max_records:
            # Adaptive 2x decimation preserves full flight timeline from t=0 with bounded O(1) RAM
            last_rec = self.records[-1]
            self.records = self.records[::2]
            if self.records[-1] is not last_rec:
                self.records.append(last_rec)
            self._effective_interval *= 2.0
        self._last_record_t = t
        self.records.append({
            "time_s": round(t, 4),
            **{key:round(getattr(sim,key),5) for key in ("roll_deg","pitch_deg","yaw_deg","vx","vy","vz","throttle")},
            **{key:getattr(sim.pid_z,key) for key in ("kp","ki","kd")},
            "motor_forces_n":json.dumps([round(f,3) for f in sim.motor_forces]),
            "distance_m":round(sim.distance_traveled_m,3),
            "energy_wh":round(sim.energy_used_wh,5),
            "mode": sim.mode,
            "x_m": round(sim.x, 2),
            "y_m": round(sim.y, 2),
            "alt_m": round(sim.z, 2),
            "target_alt_m": round(sim.target_alt, 2),
            "tilt_deg": round(sim.tilt_deg, 1),
            "current_a": round(sim.current_a, 2),
            "voltage_v": round(sim.voltage_v, 2),
            "soc_pct": round(sim.soc_pct, 1),
            "mass_kg": round(sim.current_mass_kg, 3),
        })

    def export_csv(self, folder_path):
        return save_log(folder_path,self.records,getattr(self,"context",{}))

    def analyze_flight(self, sim):
        metrics=analyze_records(self.records,getattr(self,"context",{}))
        if self.records:
            if sim.crashed_reason:
                metrics["advice"].insert(0,sim.crashed_reason)
            if sim.hard_landing:
                metrics["advice"].insert(0,"Phát hiện hạ cánh mạnh.")
            if sim.sizing["twr"]<1.8:
                metrics["advice"].append("TWR dưới 1,8. Kiểm tra lực đẩy và tải.")
        return metrics


def save_log(folder,records,context):
    if not records:
        raise ValueError("Không có dữ liệu để lưu.")
    os.makedirs(folder,exist_ok=True)
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dest=os.path.join(folder,"flight_log_"+stamp)
    # Publish CSV last. Incomplete pairs never appear in the history index.
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        temp=os.path.join(staging,"log")
        with open(temp+".csv","w",newline="",encoding="utf-8-sig") as f:
            writer=csv.DictWriter(f,fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(records)
        with open(temp+".json","w",encoding="utf8") as f:
            json.dump(context,f,ensure_ascii=False,allow_nan=False,indent=2)
        load_log(temp+".csv")
        os.replace(temp+".json",dest+".json")
        os.replace(temp+".csv",dest+".csv")
    return dest+".csv"


def analyze_records(records, context=None):
    """Pure-data Blackbox analyzer usable on BOTH live flights and archived CSV+JSON logs."""
    ctx = context or {}
    if not records:
        return {
            "duration_s": 0.0,
            "rmse_m": 0.0,
            "pid_metrics": {"rise_time_s": None, "overshoot_pct": None, "settling_time_s": None, "steady_err_m": None, "oscillations": 0, "rmse_m": 0.0},
            "distance_km": 0.0,
            "wh_per_km": None, "mean_power_w":None, "segments":[],
            "peak_current_a": 0.0,
            "min_v_cell": 4.2,
            "max_alt_err_m": 0.0,
            "end_soc_pct": 100.0,
            "advice": ["Chưa có dữ liệu bay."],
        }
    cells = max(1, int(ctx.get("cells", 4)))
    peak_i = max(r["current_a"] for r in records)
    min_v_cell = min(r["voltage_v"] / cells for r in records)
    max_err = max(abs(r["target_alt_m"] - r["alt_m"]) for r in records)
    dist_m = float(records[-1].get("distance_m", 0.0) or 0.0)
    energy_wh = float(records[-1].get("energy_wh", 0.0) or 0.0)
    wh_per_km = efficiency(energy_wh,dist_m)
    duration=records[-1]["time_s"]
    mean_power=3600*energy_wh/duration if duration>0 else None
    errors = [r["target_alt_m"] - r["alt_m"] for r in records]
    rmse = math.sqrt(sum(e * e for e in errors) / len(errors))

    advice = []
    if min_v_cell < CELL_LOW_V:
        advice.append(f"Điện áp từng sụt xuống {min_v_cell:.2f}V/cell (<3.50V) -> Đổi pin C-Rating cao hơn hoặc giảm tải.")

    segments=pid_windows(records)
    pid_metrics=dict(rise_time_s=None,overshoot_pct=None,settling_time_s=None,
                     steady_err_m=None,oscillations=0,rmse_m=round(rmse,3))
    if segments:
        pid_metrics=segments[-1]
        ov=pid_metrics["overshoot_pct"]
        label="—" if ov is None else f"{ov:.1f}%"
        advice.append(f"Đoạn cuối {pid_metrics['direction']} đến {pid_metrics['target_m']:.1f} m • Vượt {label} • Sai số cuối {pid_metrics['steady_err_m']:.2f} m")
    else:
        advice.append("Chưa đủ 2 s giữ độ cao đặt để đánh giá PID.")
    advice.append(f"RMSE độ cao toàn chuyến {rmse:.2f} m")
    return {
        "duration_s": round(records[-1]["time_s"], 2),
        "rmse_m": round(rmse, 3),
        "pid_metrics": pid_metrics,
        "distance_km": round(dist_m / 1000.0, 3),
        "wh_per_km": wh_per_km, "mean_power_w":mean_power, "segments":segments,
        "peak_current_a": round(peak_i, 1),
        "min_v_cell": round(min_v_cell, 2),
        "max_alt_err_m": round(max_err, 1),
        "end_soc_pct": round(records[-1].get("soc_pct", 0.0), 1),
        "advice": advice,
    }


def list_saved_logs(folder_path):
    """Return sorted list of (csv_path, summary_label) for auto-saved flights."""
    if not os.path.isdir(folder_path):
        return []
    out = []
    for fn in sorted(os.listdir(folder_path), reverse=True):
        if not (fn.startswith("flight_log_") and fn.endswith(".csv")):
            continue
        p = os.path.join(folder_path, fn)
        meta_p = p[:-4] + ".json"
        label = fn.replace("flight_log_", "").replace(".csv", "")
        if os.path.exists(meta_p):
            try:
                with open(meta_p, "r", encoding="utf-8") as f:
                    ctx = json.load(f)
                tag = "Bãi thử" if ctx.get("testing") else ctx.get("map", "")
                label = f"{label}  •  {tag}  •  {ctx.get('build', {}).get('frame', '').split('(')[0].strip()}"
            except Exception as err:
                _log.debug("list_saved_logs meta error %s: %s", meta_p, err)
        out.append((p, label))
    return out


def load_log(csv_path):
    """Load saved CSV records + optional JSON metadata."""
    records = []
    with open(csv_path,"r",encoding="utf-8-sig") as f:
        reader=csv.DictReader(f)
        if not set(CSV_COLUMNS[:11]).issubset(reader.fieldnames or []):
            raise ValueError("Thiếu cột nhật ký bắt buộc.")
        for line,row in enumerate(reader,2):
            rec={"mode":row["mode"],"motor_forces_n":row.get("motor_forces_n") or "[]"}
            for k in CSV_COLUMNS:
                if k not in rec:
                    value=float(row[k]) if k in row else 0.
                    if not math.isfinite(value):
                        raise ValueError(f"Dòng {line} không hữu hạn.")
                    rec[k]=value
            if records and rec["time_s"]<records[-1]["time_s"]:
                raise ValueError(f"Thời gian đảo chiều ở dòng {line}.")
            records.append(rec)
    if not records:
        raise ValueError("Nhật ký rỗng.")
    ctx={}
    meta_p=os.path.splitext(csv_path)[0]+".json"
    if os.path.exists(meta_p):
        with open(meta_p,encoding="utf8") as f:
            ctx=json.load(f)
        if not isinstance(ctx,dict) or not isinstance(ctx.get("build",{}),dict) or int(ctx.get("cells",4))<1:
            raise ValueError("Thông tin chuyến bay không hợp lệ.")
    return records,ctx
