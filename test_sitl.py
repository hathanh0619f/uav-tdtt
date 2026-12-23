import socket
import unittest
from unittest.mock import patch
import struct
import json
from catalog import MISSIONS,PRESET_BUILDS
from sitl_bridge import SITLBridge,encode_global_pos
from sitl_client import decode,command
from uav_core import UAVSimulator
from uav_link import UAVLinkAdapter

def model(index=0):
    return UAVSimulator(dict(list(PRESET_BUILDS.values())[index]),next(iter(MISSIONS)))

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.sim=model()
        self.sim.enter_range()
        self.link=UAVLinkAdapter(self.sim)
        self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        self.addCleanup(self.sock.close)
        self.sock.bind(("127.0.0.1",0))
        p=self.sock.getsockname()[1]
        self.b=SITLBridge(tx_port=p,rx_port=0,tx_json_port=p)
        self.addCleanup(self.b.stop)
        self.assertTrue(self.b.start())

    def send(self,msg,local=False):
        raw=msg if isinstance(msg,bytes) else json.dumps(msg).encode()
        self.sock.sendto(raw,self.b._rx_sock.getsockname())
        return self.b.tick(self.sim,self.link,local=local)

    def test_paused(self):
        self.send(command(22,10))
        self.sim.toggle_pause()
        self.assertFalse(self.send(command(22,20)))
        self.assertFalse(self.send({"cmd":"TAKEOFF","alt":20}))
        self.assertEqual((self.sim.mission_state,self.sim.target_alt),("PAUSED",10))

    def test_destination(self):
        from sitl_client import checksum
        for field in (-5,-4):
            packet=bytearray(command(22,10))
            packet[field]=77
            packet[-2:]=checksum(packet[1:-2])
            self.assertFalse(self.send(bytes(packet)))
        self.assertFalse(self.sim.armed)

    def test_unified_alt(self):
        for via in [command(22,180),dict(cmd="TAKEOFF",alt=180)]:
            self.assertTrue(self.send(via)[0][1])
            self.assertEqual(self.sim.target_alt,100)
        self.assertFalse(self.send(command(22,float("nan")))[0][1])

    def test_stale(self):
        with patch("sitl_bridge.time.monotonic",return_value=50):
            for stamp,seq,expected in [(49.6,1,False),(49.95,2,True),(49.98,2,False),(49.99,1,False)]:
                self.assertEqual(bool(self.send(dict(cmd="SET_STICKS",pitch=.6,sent_s=stamp,seq=seq))),expected)
            self.assertFalse(self.send(dict(cmd="SET_STICKS",roll=1)))
            self.b.flush(self.sim)
            self.assertEqual(self.sim.stick_pitch,0)

    def test_duplicate_and_recovery(self):
        packet=command(22,15)
        self.assertTrue(self.send(packet))
        self.assertFalse(self.send(packet))
        self.assertFalse(self.send(dict(cmd="AUTO"),local=True))
        self.assertTrue(self.send(dict(cmd="LAND"),local=True)[0][1])
        self.assertEqual(self.sim.mode,"LAND")

    def test_motion(self):
        self.b._rates(self.sim)
        self.sim.sim_time+=.1
        self.sim.roll_deg+=9
        self.assertAlmostEqual(self.b._rates(self.sim)[0],1.5707963,places=5)

    def test_axis(self):
        kind,v=decode(encode_global_pos(20,0,0,10,5,-3,1,359.999,0))
        self.assertEqual((kind,v[5:]),(33,(300,500,-100,0)))

    def test_loss_takeover(self):
        with patch("sitl_bridge.time.monotonic",return_value=100) as clock:
            self.send(dict(cmd="SET_STICKS",pitch=.5,sent_s=100.,seq=1))
            self.assertEqual(self.sim.stick_pitch,.5)
            clock.return_value=100.18
            self.b.tick(self.sim,self.link)
            self.assertEqual(self.sim.stick_pitch,.5)
            clock.return_value=100.26
            self.b.tick(self.sim,self.link)
            self.assertEqual(self.sim.stick_pitch,0)
            self.sim.set_sticks(roll=-1)
            self.assertFalse(self.send(dict(cmd="SET_STICKS",roll=1),local=True))
            self.assertEqual(self.sim.stick_roll,-1)

    def test_commands(self):
        pkt=command(22,12)
        self.assertFalse(self.send(pkt[:-1]+bytes([pkt[-1]^1])))
        self.assertFalse(self.sim.armed)
        self.assertTrue(self.send(pkt)[0][1])
        self.assertTrue(self.send(command(21))[0][1])
        self.assertEqual(self.sim.mode,"LAND")

    def test_pitch_on_wire(self):
        import math
        self.sim.pitch_deg=12
        self.sim.roll_deg=0
        self.b.tick(self.sim,self.link)
        self.sock.settimeout(1)
        self.sock.recv(4096)
        kind, data = decode(self.sock.recv(4096))
        self.assertEqual(kind,30)
        self.assertAlmostEqual(data[2],-math.radians(12))
        self.sim.sim_time+=.5
        self.sim.pitch_deg+=2
        self.assertAlmostEqual(self.b._rates(self.sim)[1],-math.radians(4))

    def test_wire(self):
        self.sock.settimeout(1)
        self.b.tick(self.sim,self.link)
        fields=[decode(self.sock.recv(4096)) for _ in range(4)]
        self.assertEqual([i for i,_ in fields],[0,30,33,1])
        self.assertEqual(fields[-1][1][-1],round(self.sim.soc_pct))
        self.assertEqual(fields[-1][1][4],round(self.sim.voltage_v*1000))
        self.assertEqual(json.loads(self.sock.recv(8192))["source"],"neutral")

class PilotTests(unittest.TestCase):
    def test_gamepad_takeover(self):
        from types import SimpleNamespace
        from flight_controls import process_controls
        sim=model()
        sim.enter_range()
        sim.quick_takeoff(10)
        sim.mode="AUTO"
        pad=dict(connected=True,edges=[],pitch=.4,roll=0,thr=0,yaw=0)
        app=SimpleNamespace(sim=sim,link=UAVLinkAdapter(sim),settings={},
            _apply_keyboard_sticks=lambda:False,
            gamepad=SimpleNamespace(poll=lambda:pad),
            flight_gl=SimpleNamespace(_stick_drag=None,show_title_screen=False))
        process_controls(app)
        self.assertEqual(sim.mode,"POS_HOLD")
        self.assertEqual(sim.stick_pitch,.4)
        sim.mode="LAND"
        process_controls(app)
        self.assertEqual(sim.mode,"LAND")

        pad["connected"]=False
        process_controls(app)
        self.assertFalse(app._pad_engaged)
        pad["connected"]=True
        sim.mode="LOITER"
        pad["pitch"]=0
        process_controls(app)
        self.assertEqual(app.input_source,"Tự động")
        pad["pitch"]=.4
        process_controls(app)
        self.assertEqual(sim.mode,"POS_HOLD")

    def test_pause_discards_simultaneous_gamepad_actions(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from flight_controls import process_controls
        pad=dict(connected=True,edges=["LAND","PAUSE"],pitch=.8,roll=0,thr=0,yaw=0)
        app=SimpleNamespace(sim=model(),link=Mock(),settings={},_send_simple_cmd=Mock(),
            _open_settings=Mock(),_apply_keyboard_sticks=lambda:False,
            gamepad=SimpleNamespace(poll=lambda:pad),
            flight_gl=SimpleNamespace(_stick_drag=None,show_title_screen=False))
        process_controls(app)
        app._open_settings.assert_called_once_with(flight_pause_mode=True)
        app._send_simple_cmd.assert_not_called()
        app.link.send_command.assert_not_called()

    def test_signed_attitude(self):
        from sitl_bridge import encode_attitude
        from math import pi
        msg=encode_attitude(0,0,0,270,1)
        self.assertAlmostEqual(struct.unpack_from("<f",msg,18)[0],-pi/2)

    def test_hud_late_ack(self):
        from hud_process import Worker
        from unittest.mock import Mock
        w=Worker()
        w.started=-60
        w.pipe=Mock()
        w.pipe.poll.return_value=True
        w.pipe.recv.return_value="ready"
        self.assertTrue(w._check_ready())
        self.assertEqual(w.warming,0.)
        w=Worker()
        w.started=-60
        w.pipe=Mock()
        w.pipe.poll.return_value=False
        w.process=Mock()
        with self.assertRaises(TimeoutError):
            w._check_ready()

    def test_worker_restart(self):
        from hud_process import Worker
        from unittest.mock import Mock
        worker=Worker()
        worker.process=Mock()
        worker.process.pid=1
        worker.process.is_alive.return_value=False
        worker.ready=True
        worker.close()
        self.assertIsNone(worker.process)
        self.assertFalse(worker.ready)

class SimulationTests(unittest.TestCase):
    def test_hover(self):
        s=model()
        s.enter_range()
        self.assertTrue(s.quick_takeoff(10)[0])
        for _ in range(1600): s.step(.01)
        self.assertLess(abs(s.z-10),1)
        self.assertGreater(len(s.alt_trace),140)
        for _,target,z,error,baro,gps,_ in s.alt_trace:
            self.assertAlmostEqual(target-z,error)
        s.set_boost(True)
        self.assertFalse(s.boost_active)

    def test_reference_hover(self):
        s=model()
        s.enter_range()
        s.sensors.noise_enabled=False
        s.quick_takeoff(10)
        ratios=[]
        for i in range(1600):
            s.step(.01)
            if i>=1500:
                ratios.append(sum(s.motor_forces)/(s.current_mass_kg*9.81))
        self.assertAlmostEqual(sum(ratios)/len(ratios),1.,delta=.05)

    def test_imu_body_frame_and_heading_wrap(self):
        s=model()
        s.sensors.noise_enabled=False
        s.roll_deg=s.pitch_deg=s.yaw_deg=0
        s.vx,s.vy,s.vz=1,-2,0
        s.sensors.update(s,1)
        imu=s.sensors.last_reading["imu"]
        self.assertEqual((imu["ax_mps2"],imu["ay_mps2"]),(2,-1))
        s.yaw_deg=359
        s.sensors.update(s,.1)
        self.assertEqual(s.sensors.last_reading["imu"]["gz_dps"],10)
        s.yaw_deg=1
        s.sensors.update(s,.1)
        self.assertEqual(s.sensors.last_reading["imu"]["gz_dps"],-20)
        s.sensors.reset()
        s.yaw_deg=90
        s.sensors.update(s,1)
        imu=s.sensors.last_reading["imu"]
        self.assertEqual((imu["ax_mps2"],imu["ay_mps2"],imu["gz_dps"]),(1,2,0))

    def test_map_stabilize_body_direction(self):
        s=model()
        s.mode="STABILIZE"
        s.heading_mode="MAP"
        s.yaw_deg=90
        s.set_sticks(pitch=1)
        s._step_manual_guidance(.1,30,10)
        self.assertAlmostEqual(s.pitch_deg,0)
        self.assertLess(s.roll_deg,0)

    def test_sensor_reference(self):
        from sensors import REF_LAT_DEG,REF_LON_DEG
        s=model()
        s.enter_range()
        s.sensors.noise_enabled=False
        s.x,s.y,s.z=310,215,20
        s.sensors.update(s,.01)
        r=s.sensors.last_reading
        self.assertEqual(r["baro"]["alt_m"],20)
        self.assertEqual(r["gps"]["alt_m"],20)
        self.assertGreater(r["gps"]["lat"],REF_LAT_DEG)
        self.assertGreater(r["gps"]["lon"],REF_LON_DEG)
        self.assertAlmostEqual(r["imu"]["az_mps2"],9.81,delta=.01)

    def test_heading_wrap_after_rounding(self):
        s=model()
        s.sensors.noise_enabled=False
        s.yaw_deg=359.99
        s.sensors.update(s,.01)
        self.assertEqual(s.sensors.last_reading["mag"]["heading_deg"],0)
        self.assertEqual(UAVLinkAdapter(s).read_telemetry()["ATTITUDE"]["yaw_deg"],0)

    def test_vtol(self):
        s=model(-1)
        self.assertEqual(s.frame["style"],"vtol")
        s.enter_range()
        s.quick_takeoff(15)
        s.z=s.target_alt=15.
        for speed,expected in [(0,False),(14,True),(3,False)]:
            s.vx,s.vy=speed,0.
            s.step(.01)
            self.assertEqual(s.vtol_cruise,expected)
            self.assertGreaterEqual(s.wing_lift,0.)
            if expected: self.assertGreater(s.wing_lift,0.)

    def test_mavlink_v2_framing_and_nan_guards(self):
        from sitl_bridge import pack_mavlink_v2, parse_mavlink_v2, parse_mavlink, SITLBridge
        # Round-trip v2 frame with trailing zero truncation
        payload = struct.pack("<7fHBBB", 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 400, 1, 1, 0)
        pkt = pack_mavlink_v2(76, 9, payload, sys_id=255, comp_id=190)
        self.assertEqual(pkt[0], 0xFD)
        self.assertLess(pkt[1], len(payload))
        parsed = parse_mavlink_v2(pkt)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0], 76)
        self.assertEqual(parsed[1]["command"], 400)
        self.assertAlmostEqual(parsed[1]["p1"], 1.0)
        # Corrupted CRC and incompatible flags must be rejected
        bad_crc = bytearray(pkt)
        bad_crc[-1] ^= 0xFF
        self.assertIsNone(parse_mavlink_v2(bytes(bad_crc)))
        bad_incompat = bytearray(pkt)
        bad_incompat[2] = 0x02
        self.assertIsNone(parse_mavlink_v2(bytes(bad_incompat)))
        # Unknown msg_id rejected by unified parser
        self.assertIsNone(parse_mavlink(pack_mavlink_v2(999999, 1, b"\x01")))

        # Dispatch v2 COMMAND_LONG (ARM + NaN rejection) and verify v2 COMMAND_ACK reply
        s = model()
        s.enter_range()
        link = UAVLinkAdapter(s)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.5)
        b = SITLBridge(tx_port=0, rx_port=0, tx_json_port=0)
        try:
            self.assertTrue(b.start())
            port = b._rx_sock.getsockname()[1]
            # NaN p1 on ARM/DISARM must be rejected cleanly with result=2
            nan_pl = struct.pack("<7fHBBB", float("nan"), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 400, 1, 1, 0)
            sock.sendto(pack_mavlink_v2(76, 1, nan_pl), ("127.0.0.1", port))
            res = b.tick(s, link)
            self.assertTrue(res and res[0][0] == "ARM" and res[0][1] is False)
            ack_raw, _ = sock.recvfrom(512)
            self.assertEqual(ack_raw[0], 0xFD)
            ack = parse_mavlink_v2(ack_raw)
            self.assertIsNotNone(ack)
            self.assertEqual(ack[0], 77)
            ack_pl = (ack_raw[10 : 10 + ack_raw[1]] + b"\x00\x00\x00")[:3]
            self.assertEqual(struct.unpack("<HB", ack_pl), (400, 2))
            # Valid v2 ARM succeeds
            arm_pl = struct.pack("<7fHBBB", 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 400, 1, 1, 0)
            sock.sendto(pack_mavlink_v2(76, 2, arm_pl), ("127.0.0.1", port))
            res2 = b.tick(s, link)
            self.assertTrue(res2 and res2[0][1] is True and s.armed)
        finally:
            b.stop()
            sock.close()

        # Non-finite input guards on simulator commands
        x0, y0, yaw0 = s.x, s.y, s.yaw_deg
        s.steer_yaw(float("nan"))
        s.nudge(float("inf"), float("nan"))
        self.assertFalse(s.add_waypoint(float("nan"), 200.0, 20.0))
        self.assertEqual((s.x, s.y, s.yaw_deg), (x0, y0, yaw0))


if __name__=="__main__": unittest.main()
