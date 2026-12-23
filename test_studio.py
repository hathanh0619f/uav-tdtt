import unittest
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox
from blackbox import BlackboxRecorder,analyze_records,load_log,save_log
from catalog import MISSIONS,PRESET_BUILDS
from uav_core import UAVSimulator


class MetricsTests(unittest.TestCase):
    def test_group_culling(self):
        from gl_renderer_3d import GLMeshLibrary
        import numpy as np
        lib=GLMeshLibrary()
        lib.planes=np.array([(1,0,0,1),(-1,0,0,1),(0,1,0,1),(0,-1,0,1),
                             (0,0,1,1),(0,0,-1,1)],dtype=float)
        lib.abs_planes=np.abs(lib.planes[:,:3])
        lib.clip_bounds=[(a,b,c,d,abs(a),abs(b),abs(c)) for a,b,c,d in lib.planes.tolist()]
        for x in (-5,-2,-1,0,1,2,5):
            for extent in (0,1,4):
                visible=lib.visible_boxes(np.array([[x,0,0]]),np.array([[extent,1,1]]))
                self.assertEqual(lib.in_view(x,0,0,extent,1,1),bool(visible[0]))
        self.assertTrue(lib.in_view(2,0,0,1,1,1))
        self.assertFalse(lib.in_view(2,0,0,.5,1,1))

    def test_hud_changes(self):
        from hud_texture import changed_regions
        from PyQt6.QtGui import QImage
        frame=QImage(1490,1052,QImage.Format.Format_ARGB32_Premultiplied)
        frame.fill(0)
        frame.setPixel(10,10,0xffffffff)
        next_frame=frame.copy()
        next_frame.setPixel(10,10,0)
        next_frame.setPixel(1489,1051,0xffffffff)
        next_frame.setPixel(20,130,0xff334455)
        regions=changed_regions(next_frame,frame)
        self.assertEqual(changed_regions(frame,frame),[])
        self.assertIsNone(changed_regions(frame,None))
        self.assertIsNone(changed_regions(frame,next_frame.scaled(33,33)))
        self.assertLess(sum(w*h for x,y,w,h in regions),1490*1052//10)
        from PyQt6.QtGui import QPainter
        painter=QPainter(frame)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        for x,y,w,h in regions:
            painter.drawImage(x,y,next_frame,x,y,w,h)
        painter.end()
        self.assertEqual(frame,next_frame)
        frame.fill(0xffffffff)
        self.assertIsNone(changed_regions(next_frame,frame))

    def test_step_change_hover(self):
        rows=[dict(time_s=i/10,mode='POS_HOLD',alt_m=min(20,i) if i<40 else max(10,60-i),
                   target_alt_m=20 if i<40 else 10,voltage_v=16,current_a=1,distance_m=0,energy_wh=1)
              for i in range(100)]
        data=analyze_records(rows)
        self.assertEqual([s["overshoot_pct"] for s in data["segments"]],[0.,0.])
        self.assertIsNone(data["wh_per_km"])
        self.assertAlmostEqual(data["mean_power_w"],3600/9.9)
        self.assertEqual(analyze_records(rows[:9])["segments"],[])
        rows[23]["alt_m"]=22
        self.assertEqual(analyze_records(rows)["segments"][0]["overshoot_pct"],10.)

    def test_range_route(self):
        from flight_lab import compile_plan
        sim=UAVSimulator(dict(next(iter(PRESET_BUILDS.values()))),next(iter(MISSIONS)))
        code="takeoff()\ngoto(330,225,22)\nhome()"
        with self.assertRaises(ValueError):
            compile_plan(code.replace("330","590"))
        blocks=[b for _,b,_ in compile_plan(code)]
        self.assertFalse(sim.compile_and_run_blocks(blocks)[0])
        sim.enter_range()
        self.assertFalse(sim.add_waypoint(0,0))
        self.assertTrue(sim.add_waypoint(330,225))
        sim.clear_waypoints()
        self.assertTrue(sim.compile_and_run_blocks(blocks)[0])
        self.assertEqual(sim.waypoints[1]["x"],330)

    def test_inactive_and_terminal(self):
        sim=UAVSimulator(dict(next(iter(PRESET_BUILDS.values()))),next(iter(MISSIONS)))
        rec=BlackboxRecorder()
        def advance():
            for i in range(100):
                sim.step(.01)
                rec.record_if_due(sim)
        advance()
        self.assertFalse(rec.records)
        sim.quick_takeoff()
        advance()
        last=list(rec.records)
        self.assertTrue(last)
        for state in ("PAUSED","VICTORY","FAILED"):
            sim.mission_state=state
            advance()
            self.assertLessEqual(len(rec.records),len(last)+1)
            self.assertLessEqual(rec.records[-1]["time_s"],1.)
            before=list(rec.records)
            advance()
            self.assertEqual(rec.records,before)

    def test_invalid_archive(self):
        with TemporaryDirectory() as d:
            with self.assertRaises((ValueError,TypeError)):
                save_log(d,[{"time_s":1}],{})
            self.assertFalse(os.listdir(d))


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(["qa","-platform","offscreen"])

    def setUp(self):
        from main_app import PyGCSMainWindow
        self.tmp=TemporaryDirectory()
        self.w=w=PyGCSMainWindow()
        w.timer.stop()
        w.settings["save_local_logs"]=True
        w.log_dir=self.tmp.name
        w.sfx.play=lambda *_:None
        w.open_title_screen()

    def tearDown(self):
        self.w.settings["save_local_logs"]=False
        self.app.removeEventFilter(self.w)
        self.w.close()
        self.tmp.cleanup()

    def launch(self):
        from flight_lab import Lab
        lab=Lab(self.w)
        lab.code.setPlainText("takeoff()\nall_targets()\nhome()")
        lab.plan("run")
        for _ in range(100):
            self.w._on_tick(.016)
        self.assertFalse(self.w.flight_gl.show_title_screen)
        self.assertGreater(self.w.sim.z,1)
        self.assertAlmostEqual(self.w.sim.flight_time,1.6)
        return self.w

    def test_guide_and_devices(self):
        from PyQt6.QtTest import QTest
        from PyQt6.QtCore import Qt,QTimer
        from PyQt6.QtWidgets import QTextBrowser
        for key,label in [(Qt.Key.Key_F1,"Thực hành"),(Qt.Key.Key_F2,"XInput")]:
            shown=[]
            def close():
                dlg=QApplication.activeModalWidget()
                if dlg:
                    view=dlg.findChild(QTextBrowser)
                    shown.append(view.toPlainText() if view else "")
                    dlg.reject()
            QTimer.singleShot(60,close)
            QTest.keyClick(self.w,key)
            self.assertTrue(shown)
            self.assertIn(label,shown[0])

    def test_project(self):
        from studio_tools import snapshot,restore,write_project,read_project,validate
        w=self.w
        path=os.path.join(self.tmp.name,"project.json")
        original=snapshot(w)
        write_project(path,original)
        w._apply_preset(list(PRESET_BUILDS)[1])
        self.assertTrue(restore(w,read_project(path)))
        self.assertEqual(snapshot(w),original)
        with self.assertRaises(ValueError):
            validate(dict(original,build={}))
        self.assertEqual(snapshot(w),original)

    def test_input(self):
        from gamepad import GamepadInput
        state=dict(buttons=4096,lx=0,ly=0,rx=32767,ry=0,lt=0,rt=0)
        pad=GamepadInput(state_reader=lambda _:state)
        sample=pad.poll()
        self.assertEqual(sample["edges"],["QUICK_TAKEOFF"])
        self.assertGreater(sample["roll"],.95)
        self.assertFalse(pad.poll()["edges"])
        state=None
        self.assertFalse(pad.poll()["connected"])
        self.assertEqual(pad.poll()["roll"],0)

    def test_sensor_pdf(self):
        from report_exporter import export_pdf_report
        from pathlib import Path
        w=self.launch()
        self.assertGreater(w.sim.sensors.last_reading["gps"]["sats"],0)
        path=os.path.join(self.tmp.name,"flight.pdf")
        export_pdf_report(path,w.bb.records,analyze_records(w.bb.records),{})
        data=Path(path).read_bytes()
        self.assertTrue(data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"))
        try:
            from pypdf import PdfReader
        except ImportError:
            self.assertIn(b"/Type /Page",data)
        else:
            with open(path,"rb") as file:
                doc=PdfReader(file)
                self.assertGreater(len(doc.pages),0)
                self.assertIn("CODE UAV TO PASS"," ".join(doc.pages[0].extract_text().split()))

    def test_local_bridge(self):
        import socket
        from sitl_bridge import SITLBridge,parse_mavlink_v1
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as client:
            client.bind(("127.0.0.1",0))
            port=client.getsockname()[1]
            client.settimeout(2)
            b=SITLBridge(tx_port=port,rx_port=0,tx_json_port=port)
            self.assertTrue(b.start(),b.last_error)
            try:
                sim=self.w.sim
                sim.enter_range()
                sim.add_waypoint(330,225)
                old=list(sim.waypoints)
                client.sendto(b'{"cmd":"GOTO","x":-1}',b._rx_sock.getsockname())
                results=b.tick(sim,self.w.link)
                self.assertFalse(results[0][1])
                self.assertEqual(old,sim.waypoints)
                self.assertFalse(sim.armed)
                self.assertEqual([parse_mavlink_v1(client.recv(1024))[0] for _ in range(3)],[0,30,33])
                status=client.recv(1024)
                self.assertEqual((parse_mavlink_v1(status)[0],status[1]),(1,31))
                self.assertTrue(client.recv(4096).startswith(b"{"))
            finally:
                b.stop()

    def test_history_and_replay(self):
        from flight_review import Playback
        w=self.launch()
        old=w.sim.z
        path=w.bb.export_csv(w.log_dir)
        rows,ctx=load_log(path)
        self.assertEqual(w.bb.records,rows)
        view=Playback(w,rows,ctx,2)
        view.seek(4)
        self.assertEqual(w.sim.z,old)
        self.assertNotEqual(w.sim.z,view.sim.z)
        w._reset_flight()
        w._populate_bb_history()
        w.cmb_bb_history.setCurrentIndex(w.cmb_bb_history.findData(path))
        with patch.object(QMessageBox,"information"),patch("main_app.save_log",wraps=save_log) as out:
            w._export_blackbox()
            self.assertEqual(out.call_args.args[1],rows)
        os.unlink(path)
        self.assertEqual(w._active_bb_data()[0],[])

    def test_no_reset_when_write_fails(self):
        w=self.launch()
        old=w.sim.z
        w.wall_s,w.lost_s,w._rtf=12.,1.,.9
        with patch.object(w.bb,"export_csv",side_effect=OSError("full")),patch.object(QMessageBox,"warning"):
            self.assertFalse(w.run_program(["TAKEOFF","RTL"])[0])
            self.assertEqual((w.wall_s,w.lost_s,w._rtf),(12.,1.,.9))
            before = (w.mission_name, w.map_id, dict(w.build_names))
            other = next(w.cmb_mission.itemText(i) for i in range(w.cmb_mission.count())
                         if w.cmb_mission.itemText(i) != w.mission_name)
            w._select_mission_card(other)
            self.assertEqual((w.mission_name,w.map_id,w.build_names),before)
            w.cmb_mission.setCurrentText(other)
            self.assertEqual(w.cmb_mission.currentText(),before[0])
            self.assertEqual(w.mission_name,before[0])
            self.assertEqual(w.sim.z,old)
            self.assertTrue(w.bb.records)

    def test_mission_builder_validation(self):
        from mission_builder import validate_mission_spec
        good = {
            "id": "custom_test",
            "brief": "Valid custom mission",
            "default_map": "pine_valley",
            "required_payload": "camera",
            "time_limit_s": 180.0,
            "default_rtl_alt": 25.0,
            "default_wind": [1.0, -0.5],
            "home": [60.0, 225.0],
            "geofence": [25.0, 25.0, 575.0, 425.0],
            "targets": [{"name": "T1", "x": 200.0, "y": 200.0, "alt": 20.0, "action": "QUÉT CAMERA"}],
            "nfz_zones": [{"name": "NFZ1", "x": 350.0, "y": 225.0, "r": 30.0}],
            "hills": [{"name": "H1", "x": 450.0, "y": 150.0, "r": 40.0, "h": 25.0}],
        }
        clean = validate_mission_spec(good)
        self.assertIsInstance(clean, dict)
        self.assertIsNone(validate_mission_spec(dict(good, time_limit_s=float("nan"))))
        self.assertIsNone(validate_mission_spec(dict(good, targets=[{"name": "T1", "x": 200.0, "y": 200.0, "alt": 20.0, "action": "INVALID"}])))
        self.assertIsNone(validate_mission_spec(dict(good, targets=[{"name": "T1", "x": 9999.0, "y": 200.0, "alt": 20.0, "action": "QUÉT CAMERA"}])))

    def test_blackbox_bounded_decimation(self):
        bb = BlackboxRecorder(sample_interval_s=0.1, max_records=1000)
        sim = UAVSimulator(PRESET_BUILDS["Mẫu 1: Trinh sát SAR (Quad)"], next(iter(MISSIONS)))
        sim.enter_range()
        sim.quick_takeoff(15.0)
        for i in range(1, 1401):
            sim.flight_time = round(i * 0.1, 3)
            sim.x = 60.0 + i * 0.1
            sim.z = 15.0
            bb.record_if_due(sim)
        self.assertLessEqual(len(bb.records), 1000)
        self.assertGreaterEqual(len(bb.records), 500)
        self.assertAlmostEqual(bb.records[0]["time_s"], 0.1, places=2)
        times = [r["time_s"] for r in bb.records]
        self.assertEqual(times, sorted(times))
        self.assertGreater(times[-1], 100.0)

    def test_bilingual_en_switch_and_focus_accessibility(self):
        from flight_controls import flight_readout
        from i18n import check_display, log_display, mission_display, part_display, target_display
        from report_exporter import export_markdown_report
        from telemetry_view import Monitor
        w = self.launch()
        w._apply_settings({"language": "en"})
        self.assertEqual(w.flight_gl.language, "en")
        self.assertEqual(w.hangar_gl.language, "en")
        self.assertEqual(w.target_progress._lang, "en")
        self.assertIn("Select Flight Mission", w.lbl_wiz_m_title.text())
        self.assertIn("Launch 3D Flight", w.btn_deploy.text())
        # Static catalog display translated in combos & checks while canonical keys remain intact
        self.assertIn(w.build_names["frame"], w.combos["frame"].currentData())
        self.assertNotIn("trục", w.combos["frame"].currentText())
        self.assertIn("Mechanical-Electrical-Thermal", w.lbl_checks.text())
        self.assertIn("Mission ", w.lbl_mission_brief.text())
        self.assertIn("Tgt ", flight_readout(w))
        # Wizard mission card labels translated
        first_m = next(iter(w._mission_card_labels))
        self.assertIn("Mission ", w._mission_card_labels[first_m][0].text())
        # Runtime logs, crash reasons & Blackbox advice translated
        self.assertIn("COLLISION WITH PINE CANOPY", log_display("en", "[003.2s] VA CHẠM TÁN THÔNG ở độ cao 4.0 m (cây cao 9.0 m | vỏ 0%)"))
        self.assertIn("Voltage sagged to", log_display("en", "Điện áp từng sụt xuống 3.40V/cell (<3.50V) -> Đổi pin C-Rating cao hơn hoặc giảm tải."))
        self.assertIn("Gate 1", target_display("en", "Cổng 1 (Khởi động)"))
        self.assertEqual(part_display("en", "Quad-450 (4 trục)"), "Quad-450 (4-rotor)")
        self.assertEqual(mission_display("en", "Nhiệm vụ 1: Trinh sát & Cứu nạn (SAR)")[0], "Mission 1: Search & Rescue Recon (SAR)")
        self.assertIn("N-1 Motor Failure", check_display("en", "5. Dự phòng Hỏng 1 Motor", "Quad 4 trục không có dự phòng (Hỏng 1 motor sẽ rơi)")[0])
        # Monitor & Markdown report respect EN language
        mon = Monitor(w)
        self.assertIn("Live Telemetry Monitor", mon.windowTitle())
        mon.deleteLater()
        md_path = os.path.join(self.tmp.name, "report_en.md")
        export_markdown_report(md_path, w.bb.records, analyze_records(w.bb.records), w.bb.context, language="en")
        with open(md_path, "r", encoding="utf-8") as fh:
            md_txt = fh.read()
        self.assertIn("# UAV Flight Experiment Report", md_txt)
        self.assertIn("## 1. UAV Hardware Configuration", md_txt)
        # Focusability accessibility assertions
        self.assertEqual(w.livery_picker.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        self.assertEqual(w.face_picker.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        self.assertEqual(w.btn_deploy.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        for card in w._mission_cards.values():
            self.assertEqual(card.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        # Flight cockpit quick buttons stay NoFocus to keep WASD/Space flight controls clean
        self.assertEqual(w._cmd_btns["cmd_takeoff"].focusPolicy(), Qt.FocusPolicy.NoFocus)
        # Every GL canvas/widget wired to aboutToBeDestroyed must expose cleanup_gl
        self.assertTrue(callable(getattr(w.hangar_gl, "cleanup_gl", None)))
        self.assertTrue(callable(getattr(w.hangar_gl.gl, "cleanup_gl", None)))
        self.assertTrue(callable(getattr(w.flight_gl, "cleanup_gl", None)))
        self.assertTrue(callable(getattr(w.flight_gl.gl, "cleanup_gl", None)))
        w._apply_settings({"language": "vi"})
        self.assertEqual(w.flight_gl.language, "vi")
        self.assertEqual(w.combos["frame"].currentText(), w.build_names["frame"])

    def test_clear_local_data_requires_confirmation(self):
        import settings_dialog as sd
        w = self.launch()
        dlg = sd.SettingsDialog(w.settings, w)
        fired = []
        dlg.clearDataRequested.connect(lambda: fired.append(True))
        with patch.object(sd, "save_settings"), patch.object(QMessageBox, "information"):
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
                dlg._on_clear_local()
            self.assertEqual(fired, [])
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                dlg._on_clear_local()
            self.assertEqual(fired, [True])
        dlg.deleteLater()
