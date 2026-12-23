"""Local project snapshots and simulator training tools."""
import json
import time
from pathlib import Path
from PyQt6.QtCore import QSaveFile,QIODevice
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QTextBrowser,QFileDialog,
                            QMessageBox,QPushButton)
from catalog import (FRAMES,MOTORS,PROPS,BATTERIES,PAYLOADS,LIVERIES,FACE_STYLES,
                     MISSIONS,MAPS,WEATHER_PRESETS)
PARTS=dict(frame=FRAMES,motor=MOTORS,prop=PROPS,battery=BATTERIES,payload=PAYLOADS,
           livery=LIVERIES,face_style=FACE_STYLES)

def validate(data):
    if not isinstance(data,dict) or data.get("version")!=1:
        raise ValueError("Sai phiên bản dự án.")
    build=data.get("build")
    if not isinstance(build,dict):
        raise ValueError("Thiếu cấu hình UAV.")
    for values,options in ((build,PARTS),(data,dict(mission=MISSIONS,map=MAPS,weather=WEATHER_PRESETS))):
        for key,allowed in options.items():
            if not isinstance(values.get(key),str) or values[key] not in allowed:
                raise ValueError(f"Không tìm thấy lựa chọn {key} trong danh mục hiện tại.")
    if type(data.get("range")) is not bool:
        raise ValueError("Thiếu chế độ bay.")
    return {k:build[k] for k in PARTS}

def snapshot(w):
    b=dict(w.build_names)
    b.setdefault("livery","Stealth Carbon")
    b.setdefault("face_style",FACE_STYLES[0])
    data=dict(version=1,build=b,mission=w.mission_name,map=w.map_id,
              weather=w.weather_id,range=w.testing)
    data["build"]=validate(data)
    return data

def write_project(path,data):
    validate(data)
    raw=json.dumps(data,ensure_ascii=False,indent=2).encode()
    file=QSaveFile(str(path))
    if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(raw)!=len(raw) or not file.commit():
        raise OSError(file.errorString())

def read_project(path):
    with open(path,"rb") as f:
        raw=f.read(65537)
    if len(raw)>65536:
        raise ValueError("Dự án vượt giới hạn 64 KiB.")
    data=json.loads(raw.decode("utf-8-sig"))
    data["build"]=validate(data)
    return data

def restore(w,data):
    build=validate(data)
    if w.sim.armed:
        raise ValueError("Hãy hạ cánh trước khi mở dự án.")
    if not w._archive():
        return False
    w.testing=data["range"]
    w.map_id,w.weather_id=data["map"],data["weather"]
    w.mission_name=data["mission"]
    w.cmb_mission.blockSignals(True)
    w.cmb_mission.setCurrentText(w.mission_name)
    w.cmb_mission.blockSignals(False)
    w._pick_mission_drone(build,build["livery"])
    w.face_picker.set_face(build["face_style"])
    w.hangar_gl.set_map(w.map_id)
    w.hangar_gl.set_weather(w.weather_id)
    w._refresh_mission_cards()
    w._refresh_weather_cards()
    w._refresh_map_cards()
    if w._reset_flight() is False:
        return False
    w.flight_gl.show_title_screen=False
    w.switch_tab(0)
    return True

GUIDE="""<h2>Thực hành điều khiển UAV</h2>
<p><b>F1</b> hướng dẫn · <b>F2</b> kiểm tra thiết bị · <b>F7</b> phòng lập trình khi vào màn hình bay.
<b>Ctrl+S / Ctrl+O</b> lưu và mở cấu hình. Tệp dự án lưu linh kiện, màu, kiểu mặt,
tên nhiệm vụ, bản đồ, thời tiết và chế độ bãi thử. Lưu mã Python và nhật ký riêng.
Nhiệm vụ tự tạo cần có sẵn trong danh mục trên máy đích.</p>
<h3>1. Cất cánh và giữ vị trí</h3>
<p>Chọn Bãi thử. Nhấn T, chờ độ cao ổn định, thả cần 10 giây.
So sánh độ cao thực với số đo khí áp ở F2. Nhấn L để hạ cánh.
Ghi sai lệch lớn nhất trong thời gian giữ vị trí.</p>
<h3>2. Bay theo tọa độ</h3>
<p>Trong Bãi thử mở F7. Chạy từng bước để đọc lệnh trước khi thực thi.</p>
<pre>takeoff()
goto(330,225,22)
goto(330,255,30)
home()</pre>
<p>Vị trí đầu là (300,225). Hai chặng ngang dài 30 m. Đối chiếu đường bay
với bản đồ, kiểm tra UAV về điểm xuất phát và hạ cánh.</p>
<h3>3. So sánh PID</h3>
<p>Trong F7 chọn PID. Chạy thử cấu hình hiện tại rồi thay đổi riêng Kp 10%.
So sánh độ vượt mức, thời gian ổn định và sai số RMSE. Khôi phục thông số ban đầu.
Chọn chuyến trong Lịch sử rồi xuất PDF để nộp.</p>
<h3>Phím khi bay</h3>
<p>WASD di chuyển · Q/E xoay · Space/Shift lên/xuống · 1–5 camera · G tự động ·
H về nhà · F thao tác tải · F9 cửa sổ nhẹ · F11 toàn màn hình.</p>
<p>Tay cầm XInput ở chế độ 2 dùng cần trái cho ga và xoay, cần phải để bay ngang.
Cầu nối SITL cục bộ nhận UDP 14551, gửi MAVLink 14550 và JSON 14552.
Chỉ kiểm tra với ứng dụng mô phỏng trên máy.</p>"""

GUIDE_EN="""<h2>UAV Flight Control Lab Guide</h2>
<p><b>F1</b> guide · <b>F2</b> device diagnostics · <b>F7</b> scripting &amp; PID lab in Flight view.
<b>Ctrl+S / Ctrl+O</b> save and load configurations. Project files store airframe parts, livery, face style,
mission name, map, weather, and Test Range mode. Save Python scripts and flight logs separately.
Custom missions must exist in the target machine's catalog.</p>
<h3>1. Takeoff &amp; Position Hold</h3>
<p>Select Test Range. Press T, wait for altitude to stabilize, release sticks for 10 seconds.
Compare true altitude with Baro reading in F2. Press L to land.
Record max altitude error during hover.</p>
<h3>2. Coordinate Waypoint Flight</h3>
<p>Open F7 inside Test Range. Use Step to inspect commands and variables before running.</p>
<pre>takeoff()
goto(330,225,22)
goto(330,255,30)
home()</pre>
<p>Home is (300,225). Two horizontal legs span 30 m each. Cross-check the flight trace
against the 2D map and verify safe return and landing at Home.</p>
<h3>3. PID Tuning &amp; Comparison</h3>
<p>Open the Altitude PID tab in F7. Run the baseline gains, then adjust Kp by 10%.
Compare overshoot, ±5% settling time, and RMSE. Restore baseline gains, pick a flight in
History, and export a vector PDF report.</p>
<h3>Flight Keys</h3>
<p>WASD move · Q/E yaw · Space/Shift altitude · 1–5 camera · G AUTO ·
H Return Home · F payload · F9 compact window · F11 fullscreen.</p>
<p>XInput Mode 2 controllers map left stick to throttle/yaw and right stick to pitch/roll.
Local SITL bridge receives UDP 14551 (MAVLink v1/v2 or JSON) and streams MAVLink 14550 / JSON 14552.
Intended for local offline simulation only.</p>"""

def command(w,action):
    active=w.timer.isActive()
    w.timer.stop()
    w._release_controls()
    en = (getattr(w, "settings", {}).get("language") == "en")
    try:
        if action=="save":
            path,_=QFileDialog.getSaveFileName(w,"Save Configuration" if en else "Lưu cấu hình","UAV.config.json","CODE UAV TO PASS (*.json)")
            if path:
                write_project(path,snapshot(w))
            return
        if action=="open":
            if w.sim.armed:
                raise ValueError("Land and disarm before opening a project." if en else "Hãy hạ cánh trước khi mở dự án.")
            path,_=QFileDialog.getOpenFileName(w,"Open Configuration" if en else "Mở cấu hình","","CODE UAV TO PASS (*.json)")
            if path:
                restore(w,read_project(path))
            return
        dlg=QDialog(w)
        dlg.setWindowTitle("CODE UAV TO PASS • F1 Guide   /   F2 Diagnostics" if en else "CODE UAV TO PASS • F1 Hướng dẫn   /   F2 Chẩn đoán")
        dlg.resize(710,550)
        box=QVBoxLayout(dlg)
        view=QTextBrowser()
        box.addWidget(view)
        if action=="guide":
            view.setHtml(GUIDE_EN if en else GUIDE)
        else:
            def refresh():
                b=w.sitl
                if en:
                    info={"Sim Altitude (m)":round(w.sim.z,3),
                          "Simulated Sensors":w.sim.sensors.last_reading,
                          "XInput":w.gamepad.poll(),
                          "SITL":{"enabled":b.enabled,"tx_packets":b.tx_packets,"rx_commands":b.rx_commands,
                                  "error":b.last_error or "—"}}
                    hdr="Simulation paused. Sensor snapshot at open time.\n"
                else:
                    info={"Độ cao mô phỏng (m)":round(w.sim.z,3),
                          "Cảm biến mô phỏng":w.sim.sensors.last_reading,
                          "XInput":w.gamepad.poll(),
                          "SITL":{"bật":b.enabled,"gửi":b.tx_packets,"lệnh nhận":b.rx_commands,
                                  "lỗi":b.last_error or "—"}}
                    hdr="Mô phỏng tạm dừng. Dữ liệu cảm biến tại lúc mở.\n"
                view.setPlainText(hdr+json.dumps(info,indent=2,ensure_ascii=False))
            refresh()
            btn=QPushButton("Re-poll Gamepad" if en else "Đọc lại tay cầm")
            btn.clicked.connect(refresh)
            box.addWidget(btn)
        dlg.exec()
        dlg.deleteLater()
    except (ValueError,OSError,RecursionError) as exc:
        QMessageBox.warning(w,"CODE UAV TO PASS",str(exc))
    finally:
        w.last_frame=time.perf_counter()
        if active:
            w.timer.start(16)
