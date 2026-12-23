"""Chạy bằng python -m unittest -v test_flight trong thư mục game."""
import math
import unittest

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from catalog import MISSIONS, PRESET_BUILDS
from main_app import PyGCSMainWindow
from trees import Tree, Forest, forest_for


class TreeTests(unittest.TestCase):
    def test_shapes_and_clearance(self):
        pine = Tree(0, 0, 8, 2, True)
        broad = Tree(0, 0, 8, 2, False)
        self.assertEqual(pine.contact(0, 0, 1, .5), "THÂN CÂY")
        self.assertEqual(pine.contact(1.6, 0, 2, .5), "TÁN THÔNG")
        self.assertEqual(broad.contact(2, 0, 5, .5), "TÁN CÂY")
        self.assertIsNone(broad.contact(2, 0, 1, .5))
        self.assertIsNone(pine.contact(0, 0, 10, .5))
        self.assertIsNone(pine.contact(2, 0, 8, .5))

    def test_sweep(self):
        forest = Forest([Tree(12, 12, 8, 2, True)])
        self.assertEqual(forest.sweep((1,12,.7), (25,12,.7), .5)[0], "THÂN CÂY")
        self.assertEqual(forest.sweep((12,12,12), (12,12,0), .5)[0], "TÁN THÔNG")
        self.assertIsNone(forest.sweep((1,12,15), (25,12,15), 4))
        self.assertIsNone(forest.sweep((1,20,2), (25,20,2), 4))



class FlightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        cls.win = PyGCSMainWindow()
        cls.win.timer.stop()
        cls.win.sfx.play = lambda kind: None

    @classmethod
    def tearDownClass(cls):
        cls.app.removeEventFilter(cls.win)
        cls.win.close()

    def takeoff(self, build, mission):
        w = self.win
        w.build_names = dict(build)
        w.mission_name = mission
        w._deploy_to_flight()
        QTest.keyClick(w, Qt.Key.Key_T)
        for _ in range(1000):
            w.sim.step(0.016)
        self.assertAlmostEqual(w.sim.z, 22, delta=0.1)
        return w.sim

    def test_auto_missions(self):
        w = self.win
        for preset, mission in zip(PRESET_BUILDS, MISSIONS):
            with self.subTest(mission=mission):
                w.switch_tab(0)
                w._apply_preset(preset)
                w.btn_deploy.click()
                s = w.sim
                self.assertEqual(w.mission_name, mission)
                QTest.keyClick(w, Qt.Key.Key_G)
                self.assertEqual(s.mode, "AUTO")
                expected = {target["name"] for target in s.mission["targets"]}
                spraying = False
                for _ in range(int(s.time_remaining_s / 0.016) + 1):
                    s.step(0.016)
                    if s.active_effect_type == "SPRAY" and s.active_effect_timer > 0:
                        spraying |= any(0 < pct < 100 for pct in s.target_progress.values())
                    if s.mission_state != "PLAYING":
                        break
                self.assertEqual(s.mission_state, "VICTORY", s.crashed_reason)
                self.assertEqual(s.completed_targets, expected)
                self.assertEqual(s.mode, "DISARMED")
                self.assertLess(math.hypot(s.x - s.home_x, s.y - s.home_y), 0.05)
                if s.payload["type"] == "sprayer":
                    self.assertTrue(spraying)
                if s.payload["type"] == "cargo":
                    self.assertTrue(s.cargo_dropped)

    def test_tree_impact_and_reset(self):
        w = self.win
        for preset in PRESET_BUILDS:
            with self.subTest(preset=preset):
                w._apply_preset(preset)
                w._deploy_to_flight()
                s = w.sim
                self.assertIs(s.forest, forest_for(w.link.read_telemetry()["WORLD_3D"]))
                self.assertTrue(s.quick_takeoff(4)[0])
                for _ in range(500):
                    s.step(.016)
                s.set_sticks(pitch=1)
                for _ in range(500):
                    s.step(.016)
                    if s.mode == "CRASHED":
                        break
                self.assertEqual(s.mission_state, "FAILED")
                self.assertIn("VA CHẠM TÁN", s.crashed_reason)
                self.assertFalse(s.armed)
                for _ in range(100):
                    s.step(.016)
                self.assertEqual(s.z, 0)
                self.assertFalse(s.quick_takeoff()[0])
                w._reset_flight()
                self.assertFalse(s.crashed_reason)
                self.assertTrue(s.quick_takeoff()[0])

    def test_land_key(self):
        s = self.takeoff(next(iter(PRESET_BUILDS.values())), next(iter(MISSIONS)))
        QTest.keyClick(self.win, Qt.Key.Key_L)
        self.assertEqual(s.mode, "LAND")
        for _ in range(2000):
            s.step(0.016)
        self.assertEqual(s.mode, "DISARMED")

    def test_return_home(self):
        for build, mission in zip(PRESET_BUILDS.values(), MISSIONS):
            for moved in (False, True):
                with self.subTest(mission=mission, moved=moved):
                    s = self.takeoff(build, mission)
                    if moved:
                        QTest.keyPress(self.win, Qt.Key.Key_Right)
                        for _ in range(100):
                            self.win._on_tick()
                        QTest.keyRelease(self.win, Qt.Key.Key_Right)
                        self.assertGreater(s.x - s.home_x, 10)
                    QTest.keyClick(self.win, Qt.Key.Key_H)
                    for _ in range(6000):
                        s.step(0.016)
                        if not s.armed:
                            break
                    self.assertEqual(s.mode, "DISARMED")
                    self.assertEqual(s.z, 0)
                    self.assertLess(math.hypot(s.x - s.home_x, s.y - s.home_y), 0.05)

    def test_release_controls(self):
        w = self.win
        for build, mission in zip(PRESET_BUILDS.values(), MISSIONS):
            with self.subTest(mission=mission):
                s = self.takeoff(build, mission)
                QTest.keyPress(w, Qt.Key.Key_Right)
                w._on_tick()
                self.assertEqual(s.stick_roll, 1)
                w.switch_tab(2)
                self.assertEqual(s.stick_roll, 0)
                QTest.keyRelease(w, Qt.Key.Key_Right)
                w.switch_tab(1)
                w._on_tick()
                self.assertEqual(s.stick_roll, 0)
                QTest.keyPress(w, Qt.Key.Key_Space)
                w._on_tick()
                self.assertEqual(s.stick_thr, 1)
                QTest.keyRelease(w, Qt.Key.Key_Space)
                QTest.keyPress(w, Qt.Key.Key_W)
                w._on_tick()
                self.assertEqual(s.stick_pitch, 1)
                w.flight_gl._stick_drag = "left"
                w.flight_gl.sticksChanged.emit(1, 1, 1, 1)
                QApplication.sendEvent(w, QEvent(QEvent.Type.WindowDeactivate))
                self.assertFalse(w.pressed_keys)
                self.assertIsNone(w.flight_gl._stick_drag)
                self.assertEqual((s.stick_pitch, s.stick_roll, s.stick_thr, s.stick_yaw), (0, 0, 0, 0))

    def test_manual_flight_does_not_end_after_victory_and_descend_safe(self):
        w = self.win
        w._apply_preset("Mẫu 1: Trinh sát SAR (Quad)")
        w._deploy_to_flight()
        s = w.sim
        s.quick_takeoff()
        for tgt in s.mission["targets"]:
            s._complete_target(tgt["name"])
        s._trigger_victory()
        self.assertEqual(s.mission_state, "VICTORY")

        # Bấm T để tự bay lại sau khi thắng -> phải tự reset sạch và bay liên tục!
        QTest.keyClick(w, Qt.Key.Key_T)
        self.assertEqual(s.mission_state, "PLAYING")
        self.assertEqual(s.mode, "POS_HOLD")
        for _ in range(300):
            w._on_tick()
        self.assertEqual(s.mission_state, "PLAYING")
        self.assertTrue(s.armed)
        self.assertGreater(s.z, 15.0)

        # Hạ ga lâu bằng Shift -> không được tự ngắt động cơ DISARM trên không/mặt đất khi đang bay tay
        QTest.keyPress(w, Qt.Key.Key_Shift)
        for _ in range(350):
            w._on_tick()
        QTest.keyRelease(w, Qt.Key.Key_Shift)
        self.assertTrue(s.armed)
        self.assertEqual(s.mission_state, "PLAYING")
        self.assertGreaterEqual(s.z, 1.4)

    def test_wasd_manual_takeover_and_window_fit(self):
        w = self.win
        w._apply_preset("Mẫu 2: Tiếp tế Y tế (Hexa Dự phòng)")
        w._deploy_to_flight()
        s = w.sim
        QTest.keyClick(w, Qt.Key.Key_G)
        self.assertEqual(s.mode, "AUTO")
        for _ in range(60):
            w._on_tick()
        # Bấm A (bay trái) trong khi đang AUTO -> phải tiếp quản tay sang POS_HOLD, KHÔNG chạy AUTO!
        QTest.keyPress(w, Qt.Key.Key_A)
        w._on_tick()
        self.assertEqual(s.mode, "POS_HOLD")
        self.assertEqual(s.stick_roll, -1.0)
        QTest.keyRelease(w, Qt.Key.Key_A)

        # Kiểm tra Blackbox Tab 3 rỗng & có dữ liệu không làm phình cửa sổ quá 1536px
        w.switch_tab(2)
        self.assertLessEqual(w.minimumSizeHint().width(), 1050)
        w.switch_tab(1)
        w._toggle_side_panel()
        self.assertTrue(w.flight_side_scroll.isHidden())
        w._toggle_side_panel()
        self.assertFalse(w.flight_side_scroll.isHidden())





class LabAndGateTests(unittest.TestCase):
    def test_plan(self):
        from flight_lab import compile_plan
        plan = compile_plan("takeoff()\nn=2\nfor i in range(n):\n    next_target()\nhome()")
        self.assertEqual([v[1] for v in plan],["TAKEOFF","GOTO_NEXT","GOTO_NEXT","RTL"])
        for bad in ("import os", "open('file')", "while True: pass", "for i in range(99): orbit()"):
            with self.assertRaises(ValueError):
                compile_plan("takeoff()\n"+bad+"\nhome()")

    def test_gate_crossing(self):
        from uav_core import UAVSimulator
        preset = next(v for k,v in PRESET_BUILDS.items() if "FPV" in k)
        mission = next(k for k,v in MISSIONS.items() if v["id"]=="race")
        s = UAVSimulator(preset,mission)
        g = s.mission["targets"][0]
        x,y,z = g["x"],g["y"],g["alt"]
        s.x,s.y,s.z=x,y,z
        self.assertFalse(s.crossed_gate(0,x,y))
        self.assertTrue(s.crossed_gate(0,s.home_x,s.home_y))
        s.z=z+6
        self.assertFalse(s.crossed_gate(0,x-1,y+1))
        s.z=z
        self.assertFalse(s.crossed_gate(0,x+1,y-1))

    def test_lab_goto_arithmetic_and_pid_trial(self):
        from flight_lab import compile_plan, trial
        from uav_core import UAVSimulator
        src = "takeoff()\nfor i in range(3):\n    goto(300 + i*20, 225 - i*5, 20)\nhome()"
        plan = compile_plan(src)
        gotos = [c for _, c, _ in plan if isinstance(c, tuple)]
        self.assertEqual(gotos, [("goto", 300.0, 225.0, 20.0), ("goto", 320.0, 220.0, 20.0), ("goto", 340.0, 215.0, 20.0)])
        with self.assertRaises(ValueError):
            compile_plan("takeoff()\ngoto(300 + unknown_var, 225, 20)\nhome()")
        sim = UAVSimulator(PRESET_BUILDS["Mẫu 1: Trinh sát SAR (Quad)"], next(iter(MISSIONS)))
        sim.enter_range()
        z, summary_vi = trial(sim, (sim.pid_z.kp, sim.pid_z.ki, sim.pid_z.kd), en=False)
        _, summary_en = trial(sim, (sim.pid_z.kp, sim.pid_z.ki, sim.pid_z.kd), en=True)
        self.assertEqual(len(z), 1600)
        self.assertIn("±5%", summary_vi)
        self.assertIn("Settling ±5%", summary_en)


class PhysicsAndPlannerRegressionTests(unittest.TestCase):
    def test_astar_aabb_and_unreachable_nfz(self):
        from path_planner import plan_astar_path, segment_intersects_aabb
        from uav_core import UAVSimulator
        wall = {"x": 300.0, "y": 225.0, "hw": 18.0, "hd": 90.0}
        path = plan_astar_path((220.0, 225.0), (380.0, 225.0), [wall], margin=4.0)
        self.assertGreater(len(path), 1)
        pts = [(220.0, 225.0)] + list(path)
        for a, b in zip(pts, pts[1:]):
            self.assertFalse(segment_intersects_aabb(a[0], a[1], b[0], b[1], wall["x"], wall["y"], wall["hw"] + 3.5, wall["hd"] + 3.5))
        # Completely enclosed destination inside NFZ must return [] (never cut through NFZ)
        self.assertEqual(plan_astar_path((100.0, 100.0), (300.0, 225.0), [{"x": 300.0, "y": 225.0, "r": 50.0}]), [])
        # RTL encircled by NFZ must fall back to LAND rather than cutting straight across NFZ
        sim = UAVSimulator(PRESET_BUILDS["Mẫu 1: Trinh sát SAR (Quad)"], next(iter(MISSIONS)))
        sim.quick_takeoff(20.0)
        sim.x, sim.y, sim.z = 500.0, 350.0, 20.0
        sim.mission["nfz_zones"] = [{"name": "Ring", "x": sim.home_x, "y": sim.home_y, "r": 80.0}]
        sim.start_rtl()
        self.assertEqual(sim.mode, "LAND")

    def test_bldc_voltage_scaling_and_battery_curve(self):
        from uav_core import validate_uav_build, compute_battery_weight_curve
        base = dict(PRESET_BUILDS["Mẫu 1: Trinh sát SAR (Quad)"])
        res_4s = validate_uav_build(base["frame"], base["motor"], base["prop"], base["battery"], base["payload"])
        self.assertTrue(res_4s["can_fly"])
        low_3s = dict(base, battery="3S 2200mAh 30C (0.19 kg)")
        res_3s = validate_uav_build(low_3s["frame"], low_3s["motor"], low_3s["prop"], low_3s["battery"], low_3s["payload"])
        self.assertLess(res_3s["total_thrust_kgf"], res_4s["total_thrust_kgf"])
        over_6s = dict(base, battery="6S 6000mAh 25C (0.82 kg)")
        res_6s = validate_uav_build(over_6s["frame"], over_6s["motor"], over_6s["prop"], over_6s["battery"], over_6s["payload"])
        self.assertFalse(res_6s["can_fly"])
        self.assertGreater(res_6s["i_peak_a"], res_4s["i_peak_a"])
        c4 = compute_battery_weight_curve(base["frame"], base["motor"], base["prop"], base["payload"], cells=4)
        c6 = compute_battery_weight_curve(base["frame"], base["motor"], base["prop"], base["payload"], cells=6)
        self.assertEqual(len(c4), len(c6))
        self.assertGreater(len(c4), 5)
        self.assertGreater(c6[-1][0], c4[-1][0])

    def test_force_limited_horiz_dynamics_and_vtol_failure(self):
        from uav_core import UAVSimulator
        sim = UAVSimulator(PRESET_BUILDS["Mẫu 1: Trinh sát SAR (Quad)"], next(iter(MISSIONS)))
        sim.enter_range()
        sim.quick_takeoff(20.0)
        sim.z = sim.target_alt = 20.0
        sim.degraded_mode = True
        sim.wind_base_vx, sim.wind_base_vy = -12.0, 0.0
        sim.set_sticks(roll=1.0)
        for _ in range(150):
            sim.step(0.02)
        # Under 12 m/s headwind and 15 deg degraded tilt cap, UAV cannot teleport to full 15 m/s groundspeed
        self.assertLess(sim.vx, 12.0)

        # VTOL: hover failure crashes; cruise (pusher) failure survives in degraded mode
        vtol_preset = PRESET_BUILDS["Mẫu 5: UAV Cánh bằng VTOL (Tuần tra xa)"]
        m0 = next(iter(MISSIONS))
        v1 = UAVSimulator(vtol_preset, m0)
        v1.enter_range()
        v1.quick_takeoff(25.0)
        v1.z = v1.target_alt = 25.0
        v1.vtol_cruise = False
        v1.inject_motor_failure()
        self.assertEqual(v1.mode, "CRASHED")

        v2 = UAVSimulator(vtol_preset, m0)
        v2.enter_range()
        v2.quick_takeoff(25.0)
        v2.z = v2.target_alt = 25.0
        v2.vtol_cruise = True
        v2.vx = 18.0
        v2.inject_motor_failure()
        self.assertNotEqual(v2.mode, "CRASHED")
        self.assertTrue(v2.degraded_mode)

    def test_closed_loop_two_state_observer(self):
        from uav_core import UAVSimulator
        sim = UAVSimulator(PRESET_BUILDS["Mẫu 1: Trinh sát SAR (Quad)"], next(iter(MISSIONS)))
        sim.enter_range()
        sim.closed_loop_sensors = True
        sim.sensors.noise_enabled = True
        sim.quick_takeoff(15.0)
        for _ in range(400):
            sim.step(0.02)
        self.assertTrue(sim.armed)
        self.assertAlmostEqual(sim.z, 15.0, delta=2.0)
        self.assertAlmostEqual(sim._est_z, sim.z, delta=2.5)


if __name__ == "__main__":
    unittest.main()
