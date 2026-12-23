"""Read-only views. No references to the live simulator or input devices."""
import json
from PyQt6.QtWidgets import QDialog,QVBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QSlider
from PyQt6.QtCore import Qt
from catalog import MISSIONS,MAPS
from uav_core import UAVSimulator
from uav_link import UAVLinkAdapter
from flight_metrics import pid_windows


def recorded_world(ctx):
    if ctx.get("world"):
        return dict(ctx["world"],map_id=ctx.get("map"),testing=ctx.get("testing",False))
    if ctx.get("testing"):
        return dict(home=(300,225),targets=[],hills=[],nfz_zones=[],geofence=(20,20,580,430))
    if ctx.get("mission") in MISSIONS and ctx.get("map") in MAPS:
        from catalog import resolve_mission_for_map
        return resolve_mission_for_map(ctx["mission"],ctx["map"])
    return {}


class Playback(QDialog):
    def __init__(self,parent,rows,ctx,index):
        from gl_renderer_3d import FlightGLWidget
        super().__init__(parent)
        self.resize(940,650)
        self.setWindowTitle("REPLAY • Mô phỏng 3D chỉ đọc")
        layout=QVBoxLayout(self)
        self.caption=QLabel()
        layout.addWidget(self.caption)
        self.rows=rows
        self.sim=UAVSimulator(ctx["build"],ctx["mission"] if ctx["mission"] in MISSIONS else next(iter(MISSIONS)))
        self.sim.set_map(ctx["map"])
        if ctx.get("testing"):
            self.sim.enter_range()
        self.sim.mission.update(recorded_world(ctx))
        self.sim.home_x,self.sim.home_y=self.sim.mission["home"]
        self.sim.set_weather(ctx.get("weather","clear"))
        self.adapter=UAVLinkAdapter(self.sim)
        self.scene=FlightGLWidget()
        self.scene.show_title_screen=False
        self.scene.set_weather(self.sim.weather_id)
        layout.addWidget(self.scene,1)
        self.scene.hud.hide()
        self.slider=QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0,len(rows)-1)
        layout.addWidget(self.slider)
        self.slider.setValue(index)
        self.slider.valueChanged.connect(self.seek)
        self.seek(index)

    def seek(self,index):
        row=self.rows[index]
        s=self.sim
        for key,column in (("x","x_m"),("y","y_m"),("z","alt_m"),("target_alt","target_alt_m"),
                           ("roll_deg","roll_deg"),("pitch_deg","pitch_deg"),("yaw_deg","yaw_deg"),
                           ("vx","vx"),("vy","vy"),("vz","vz"),("throttle","throttle"),
                           ("current_a","current_a"),("voltage_v","voltage_v"),("soc_pct","soc_pct")):
            setattr(s,key,row.get(column,0.))
        s.mode=row["mode"]
        s.armed=s.mode not in ("DISARMED","CRASHED")
        s.sim_time=s.flight_time=row["time_s"]
        s.trail=[(r["x_m"],r["y_m"],r["alt_m"]) for r in self.rows[max(0,index-120):index+1]]
        s.motor_forces=json.loads(row.get("motor_forces_n") or "[]")
        self.caption.setText(f"REPLAY   /   {s.sim_time:.2f} s     {s.mode}     Z {s.z:.1f} m     Pin {s.soc_pct:.1f}%    •    Kéo thanh để xem vị trí")
        self.scene.set_telemetry(self.adapter.read_telemetry(),dt=.016)
        self.scene.gl._cam_pos,self.scene.gl._cam_target=self.scene.gl._compute_camera(
            self.scene.tel["GLOBAL_POSITION"],self.scene.tel["ATTITUDE"],self.scene.tel["WORLD_3D"])
        self.scene.gl.update()

    def closeEvent(self, event):
        if hasattr(self.scene, "cleanup_gl"):
            self.scene.cleanup_gl()
        super().closeEvent(event)


class Steps(QDialog):
    def __init__(self,parent,records):
        super().__init__(parent)
        en = (getattr(parent, "settings", {}).get("language") == "en")
        self.setWindowTitle("PID • Step-Response Analysis" if en else "PID • Phân tích theo giá trị đặt")
        self.resize(910,400)
        layout=QVBoxLayout(self)
        segments=pid_windows(records)
        layout.addWidget(QLabel(
            ("Select a row to inspect setpoint hold ≥ 2 s. Settling band ±5% held ≥ 0.5 s." if segments else "No altitude setpoint hold ≥ 2 s found.")
            if en else
            ("Chọn một hàng để xem đoạn giữ giá trị đặt ≥ 2 s. Xác lập trong dải ±5% ít nhất 0,5 s." if segments else "Chưa có đoạn giữ giá trị đặt đủ 2 giây.")
        ))
        cols=(
            ["Start (s)","End (s)","Target Z (m)","Dir","10–90% (s)","OV (%)","Settle (s)","SS Err (m)","RMSE (m)"]
            if en else
            ["Từ (s)","Đến (s)","Z đặt (m)","Hướng","10–90% (s)","Vượt (%)","Xác lập (s)","Sai số (m)","RMSE (m)"]
        )
        table=QTableWidget(len(segments),len(cols))
        table.setHorizontalHeaderLabels(cols)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(table)
        for i,segment in enumerate(segments):
            for j,k in enumerate(("start_s","end_s","target_m","direction","rise_time_s","overshoot_pct","settling_time_s","steady_err_m","rmse_m")):
                value=segment[k]
                table.setItem(i,j,QTableWidgetItem(str(value) if value is not None else "—"))
        table.resizeColumnsToContents()
        detail=QLabel()
        layout.addWidget(detail)
        def select(i,*_):
            entry=segments[i]
            data=[r for r in records if entry["start_s"]<=r["time_s"]<=entry["end_s"]]
            detail.setText(f"{len(data)} mẫu   •   Z thấp nhất {min(r['alt_m'] for r in data):.2f} m   •   Z cao nhất {max(r['alt_m'] for r in data):.2f} m   •   Đổi dấu sai số {entry['oscillations']} lần")
        table.currentCellChanged.connect(select)
        if segments:
            table.selectRow(0)
