# -*- coding: utf-8 -*-
"""
sitl_bridge.py — Lightweight local UDP SITL / MAVLink-v1 bridge (100% pure Python stdlib).
Disabled by default; when enabled it:
  - Broadcasts JSON telemetry + valid MAVLink v1 binary frames (with X.25 CRC-16/MCRF4XX)
    to 127.0.0.1:14552 (JSON) and 127.0.0.1:14550 (compatible with QGroundControl / custom Python autopilots).
  - Accepts non-blocking JSON commands on 127.0.0.1:14551:
    {"cmd": "TAKEOFF"|"LAND"|"RTL"|"ARM"|"DISARM"|"AUTO"|"SET_STICKS"|"GOTO", ...}
"""

from control_policy import ControlPolicy,LEASE,RECOVERY
import json
import logging
import math
import socket
import struct
import time

_log = logging.getLogger(__name__)

# Standard MAVLink v1 CRC extras for HEARTBEAT(0), SYS_STATUS(1), SET_MODE(11), ATTITUDE(30), GLOBAL_POSITION_INT(33), COMMAND_LONG(76)
_CRC_EXTRA = {0: 50, 1: 124, 11: 89, 30: 39, 33: 104, 76: 152, 77:143}


def mavlink_crc(data: bytes, crc_extra: int) -> int:
    """MAVLink X.25 CRC-16/MCRF4XX checksum."""
    crc = 0xFFFF
    for b in data + bytes([crc_extra & 0xFF]):
        tmp = b ^ (crc & 0xFF)
        tmp = (tmp ^ ((tmp << 4) & 0xFF)) & 0xFF
        crc = ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xFFFF
    return crc


def pack_mavlink_v1(msg_id: int, seq: int, payload: bytes, sys_id: int = 1, comp_id: int = 1) -> bytes:
    """Pack a genuine MAVLink v1 binary packet."""
    header = struct.pack("<BBBBBB", 0xFE, len(payload), seq & 0xFF, sys_id & 0xFF, comp_id & 0xFF, msg_id & 0xFF)
    body = header[1:] + payload
    crc = mavlink_crc(body, _CRC_EXTRA.get(msg_id, 0))
    return header + payload + struct.pack("<H", crc)


def pack_mavlink_v2(msg_id: int, seq: int, payload: bytes, sys_id: int = 1, comp_id: int = 1) -> bytes:
    """Pack a genuine MAVLink v2 binary packet (0xFD, zero-truncated trailing bytes)."""
    trimmed = payload.rstrip(b"\x00")
    if not trimmed and payload:
        trimmed = b"\x00"
    mid = int(msg_id) & 0xFFFFFF
    header = struct.pack(
        "<BBBBBBBBBB",
        0xFD,
        len(trimmed),
        0,  # incompat_flags
        0,  # compat_flags
        seq & 0xFF,
        sys_id & 0xFF,
        comp_id & 0xFF,
        mid & 0xFF,
        (mid >> 8) & 0xFF,
        (mid >> 16) & 0xFF,
    )
    body = header[1:] + trimmed
    crc = mavlink_crc(body, _CRC_EXTRA.get(mid, 0))
    return header + trimmed + struct.pack("<H", crc)


def encode_heartbeat(armed: bool, seq: int, sim=None) -> bytes:
    frame=getattr(sim,"frame",{})
    vehicle=20 if frame.get("style")=="vtol" else {6:13,8:14}.get(frame.get("num_motors"),2)
    mode=getattr(sim,"mode","DISARMED")
    custom=6 if mode.startswith("RTL") else {"AUTO":3,"LOITER":5,"LAND":9,"POS_HOLD":16}.get(mode,0)
    base_mode=1 | (128 if armed else 0) | (4 if custom in (3,6,9) else 64)
    payload=struct.pack("<IBBBBB",custom,vehicle,3,base_mode,4 if armed else 3,3)
    return pack_mavlink_v1(0, seq, payload)


def encode_attitude(boot_ms: int, roll_deg: float, pitch_deg: float, yaw_deg: float, seq: int, rates=(0.,0.,0.)) -> bytes:
    payload = struct.pack(
        "<Iffffff",
        int(boot_ms) & 0xFFFFFFFF,
        math.radians(roll_deg),
        math.radians(pitch_deg),
        math.radians((yaw_deg + 180.0) % 360.0 - 180.0),
        *rates,
    )
    return pack_mavlink_v1(30, seq, payload)


def encode_global_pos(boot_ms: int, lat: float, lon: float, alt_m: float, vx: float, vy: float, vz: float, yaw_deg: float, seq: int) -> bytes:
    payload = struct.pack(
        "<IiiiihhhH",
        int(boot_ms) & 0xFFFFFFFF,
        int(round(lat * 1e7)),
        int(round(lon * 1e7)),
        int(round(alt_m * 1000.0)),
        int(round(alt_m * 1000.0)),
        int(round(-vy * 100.0)),  # map south -> north
        int(round(vx * 100.0)),   # east
        int(round(-vz * 100.0)),
        int(round((yaw_deg % 360.0) * 100.0)) % 36000,
    )
    return pack_mavlink_v1(33, seq, payload)


def _decode_mavlink_payload(msg_id: int, payload: bytes, pad_v2: bool = False):
    if msg_id == 76:  # COMMAND_LONG (33 bytes)
        if pad_v2 and len(payload) < 33:
            payload = payload + b"\x00" * (33 - len(payload))
        if len(payload) < 33:
            return None
        p1, p2, p3, p4, p5, p6, p7, cmd_id, _ts, _tc, _conf = struct.unpack("<fffffffHBBB", payload[:33])
        if _ts not in (0, 1) or _tc not in (0, 1):
            return None
        return 76, {"command": cmd_id, "p1": p1, "p2": p2, "p3": p3, "p4": p4, "p5": p5, "p6": p6, "p7": p7}
    if msg_id == 11:  # SET_MODE (6 bytes)
        if pad_v2 and len(payload) < 6:
            payload = payload + b"\x00" * (6 - len(payload))
        if len(payload) < 6:
            return None
        custom_mode, _ts, base_mode = struct.unpack("<IBB", payload[:6])
        if _ts not in (0, 1):
            return None
        return 11, {"custom_mode": custom_mode, "base_mode": base_mode}
    return msg_id, {}


def parse_mavlink_v1(raw: bytes):
    """Parse an incoming MAVLink v1 binary packet (0xFE) and verify X.25 CRC-16.

    Returns (msg_id, payload_dict) or None if invalid/unsupported.
    """
    if not raw or len(raw) < 8 or raw[0] != 0xFE:
        return None
    plen = raw[1]
    if len(raw) < 8 + plen:
        return None
    msg_id = raw[5]
    if msg_id not in _CRC_EXTRA:
        return None
    payload = raw[6 : 6 + plen]
    got_crc = struct.unpack("<H", raw[6 + plen : 8 + plen])[0]
    exp_crc = mavlink_crc(raw[1 : 6 + plen], _CRC_EXTRA[msg_id])
    if got_crc != exp_crc:
        return None
    return _decode_mavlink_payload(msg_id, payload, pad_v2=False)


def parse_mavlink_v2(raw: bytes):
    """Parse an incoming MAVLink v2 binary packet (0xFD), handling zero-truncation and X.25 CRC-16."""
    if not raw or len(raw) < 12 or raw[0] != 0xFD:
        return None
    plen = raw[1]
    incompat = raw[2]
    if incompat & ~0x01:
        return None  # Unknown incompatible MAVLink v2 flag
    sig_len = 13 if (incompat & 0x01) else 0
    if len(raw) < 12 + plen + sig_len:
        return None
    msg_id = raw[7] | (raw[8] << 8) | (raw[9] << 16)
    if msg_id not in _CRC_EXTRA:
        return None
    payload = raw[10 : 10 + plen]
    got_crc = struct.unpack("<H", raw[10 + plen : 12 + plen])[0]
    exp_crc = mavlink_crc(raw[1 : 10 + plen], _CRC_EXTRA[msg_id])
    if got_crc != exp_crc:
        return None
    return _decode_mavlink_payload(msg_id, payload, pad_v2=True)


def parse_mavlink(raw: bytes):
    """Parse either MAVLink v1 (0xFE) or MAVLink v2 (0xFD) binary frames."""
    if not raw:
        return None
    if raw[0] == 0xFE:
        return parse_mavlink_v1(raw)
    if raw[0] == 0xFD:
        return parse_mavlink_v2(raw)
    return None


def _reject_nan(val):
    raise ValueError(f"Non-finite JSON constant: {val}")


def _finite_float(val):
    v = float(val)
    if not math.isfinite(v):
        raise ValueError("Non-finite float value")
    return v


def _send(link,cmd,**kwargs):
    result=link.send_command(cmd,**kwargs)
    if isinstance(result,tuple):
        return result
    return bool(result),cmd if result else f"{cmd} rejected"


class SITLBridge:
    """Non-blocking localhost UDP bridge forwarding telemetry & receiving external autopilot commands."""

    def __init__(self, tx_host: str = "127.0.0.1", tx_port: int = 14550, rx_port: int = 14551, tx_json_port: int = 14552):
        self.tx_host = tx_host
        self.tx_port = int(tx_port)
        self.rx_port = int(rx_port)
        self.tx_json_port = int(tx_json_port)
        self.sticks_until = 0.0
        self.enabled = False
        self._tx_sock = None
        self._rx_sock = None
        self._seq = 0
        self._start_t = time.monotonic()
        self._last_tx = 0.0
        self.tx_packets = 0
        self.rx_commands = 0
        self.policy=ControlPolicy()
        self._last_angles=None
        self._last_load=None
        self._recent={}
        self.last_error = ""

    def start(self) -> bool:
        if self.enabled:
            return True
        try:
            self._tx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._rx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._rx_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._rx_sock.bind(("127.0.0.1", self.rx_port))
            self._rx_sock.setblocking(False)
            self.policy=ControlPolicy()
            self._recent.clear()
            self._last_angles=self._last_load=None
            self.enabled = True
            self._start_t = time.monotonic()
            self.last_error = ""
            return True
        except Exception as err:
            self.last_error = str(err)
            self.stop()
            return False

    def stop(self):
        self.sticks_until = 0.0
        self.enabled = False
        for s in (self._tx_sock, self._rx_sock):
            if s is not None:
                try:
                    s.close()
                except Exception as err:
                    _log.debug("SITL socket close: %s", err)
        self._tx_sock = None
        self._rx_sock = None

    def flush(self,sim):
        if self.sticks_until:
            sim.set_sticks(0,0,0,0)
        self.sticks_until=0.
        self.policy.last_stamp=time.monotonic()
        if self._rx_sock:
            for _ in range(2048):
                try:
                    self._rx_sock.recvfrom(4096)
                    self.policy.dropped+=1
                except OSError:
                    break

    def _rates(self,sim):
        now=sim.sim_time
        angles=(sim.roll_deg,-sim.pitch_deg,sim.yaw_deg)
        old=self._last_angles
        self._last_angles=(now,angles)
        if old is None or now<=old[0]:
            return (0.,0.,0.)
        roll,pitch,_=map(math.radians,angles)
        dr,dp,dy=(math.radians((a-b+180)%360-180)/(now-old[0]) for a,b in zip(angles,old[1]))
        return (dr-dy*math.sin(pitch),
                dp*math.cos(roll)+dy*math.sin(roll)*math.cos(pitch),
                dy*math.cos(roll)*math.cos(pitch)-dp*math.sin(roll))

    def _dispatch_mavlink(self, msg_id: int, data: dict, sim, link):
        if msg_id == 76:  # COMMAND_LONG
            cid = int(data.get("command", 0))
            if cid == 400:  # MAV_CMD_COMPONENT_ARM_DISARM
                p1 = float(data.get("p1", 0.0))
                if not math.isfinite(p1):
                    return ("ARM", False, "Tham số ARM/DISARM không hợp lệ")
                return ("ARM", *_send(link, "ARM")) if p1 >= 0.5 else ("DISARM", *_send(link, "DISARM"))
            if cid == 22:  # MAV_CMD_NAV_TAKEOFF
                return ("QUICK_TAKEOFF", *_send(link, "QUICK_TAKEOFF", alt=data["p7"]))
            if cid == 21:  # MAV_CMD_NAV_LAND
                return ("LAND", *_send(link, "LAND"))
            if cid == 20:  # MAV_CMD_NAV_RETURN_TO_LAUNCH
                return ("RTL", *_send(link, "RTL"))
        elif msg_id == 11:  # SET_MODE
            cm = int(data.get("custom_mode", 0))
            if cm == 3:
                return ("AUTO", *_send(link, "AUTO"))
            if cm == 5:
                return ("LOITER", *_send(link, "LOITER"))
            if cm == 6:
                return ("RTL", *_send(link, "RTL"))
        return None

    def tick(self, sim, link, min_interval_s: float = 0.05, local=False):
        """Process queued localhost commands (MAVLink v1 binary OR JSON), then broadcast fresh telemetry."""
        if not self.enabled or self._tx_sock is None or self._rx_sock is None:
            return []
        paused=sim.mission_state=="PAUSED"
        if paused or local:
            if paused: sim.set_sticks(0,0,0,0)
            self.sticks_until=0.
        elif self.sticks_until and time.monotonic() >= self.sticks_until:
            self.sticks_until=0.
            _send(link,"SET_STICKS",pitch=0,roll=0,thr=0,yaw=0)
        executed = []
        for _ in range(16):
            try:
                raw, _addr = self._rx_sock.recvfrom(4096)
            except BlockingIOError:
                break
            except Exception as err:
                _log.debug("SITL rx error: %s", err)
                break
            now=time.monotonic()
            self.policy.last_rx=now
            if raw and raw[0] in (0xFE, 0xFD):
                is_v2 = (raw[0] == 0xFD)
                parsed = parse_mavlink(raw)
                if not parsed or parsed[0] not in (11, 76) or not parsed[1]:
                    self.policy.dropped += 1
                    continue
                kind, data = parsed
                cid = data.get("command")
                recovery = cid in (20, 21) or (kind == 11 and data["custom_mode"] == 6)
                key = (_addr, raw)
                prior = self._recent.get(key)
                if paused or (local and not recovery):
                    result = 1
                    self.policy.dropped += 1
                elif prior and now - prior[0] < 1.0:
                    result = prior[1]
                    self.policy.dropped += 1
                else:
                    res_t = self._dispatch_mavlink(kind, data, sim, link)
                    result = 3 if res_t is None else (0 if res_t[1] else 2)
                    if res_t is not None:
                        self.rx_commands += 1
                        executed.append(res_t)
                    if len(self._recent) >= 128:
                        self._recent.pop(next(iter(self._recent)))
                    self._recent[key] = (now, result)
                if cid is not None:
                    pack_fn = pack_mavlink_v2 if is_v2 else pack_mavlink_v1
                    ack = pack_fn(77, self._seq, struct.pack("<HB", cid, result))
                    try:
                        self._tx_sock.sendto(ack, _addr)
                        self._seq = (self._seq + 1) & 255
                        self.tx_packets += 1
                    except OSError as err:
                        self.last_error = str(err)
                continue
            try:
                msg = json.loads(raw.decode("utf-8"), parse_constant=_reject_nan)
                if not isinstance(msg, dict):
                    raise ValueError("JSON payload must be an object")
                cmd = str(msg.get("cmd", "")).upper()
                if paused or (local and cmd not in RECOVERY):
                    self.policy.dropped+=1
                    continue
                if cmd=="TAKEOFF":
                    cmd="QUICK_TAKEOFF"
                if cmd == "GOTO":
                    x = _finite_float(msg.get("x", sim.x))
                    y = _finite_float(msg.get("y", sim.y))
                    alt = _finite_float(msg.get("alt", max(12.0, sim.z)))
                    previous = list(sim.waypoints)
                    old_index = sim.wp_index
                    if not sim.clear_waypoints():
                        ok,res=False,"Dừng AUTO trước khi thay tuyến."
                    elif not sim.add_waypoint(x, y, alt=alt, target_name="SITL WP"):
                        sim.waypoints[:], sim.wp_index = previous, old_index
                        ok,res=False,sim.route_error
                    else:
                        ok, res = _send(link,"AUTO")
                        if not ok:
                            sim.waypoints[:], sim.wp_index = previous, old_index
                elif cmd == "SET_STICKS":
                    if not self.policy.accept(msg,_addr,now):
                        self.policy.dropped+=1
                        continue
                    kw = {k: max(-1.,min(1.,_finite_float(msg.get(k,0)))) for k in ("pitch", "roll", "thr", "yaw")}
                    ok, res = _send(link,cmd, **kw)
                elif cmd == "QUICK_TAKEOFF":
                    kw = {"alt": _finite_float(msg["alt"])} if "alt" in msg else {}
                    ok, res = _send(link,cmd, **kw)
                elif cmd in ("ARM", "DISARM", "LAND", "RTL", "AUTO", "LOITER", "PAYLOAD_TRIGGER"):
                    ok, res = _send(link,cmd)
                else:
                    ok, res = False, f"Unknown cmd: {cmd}"
                self.rx_commands += 1
                if ok and cmd=="SET_STICKS":
                    self.sticks_until=self.policy.last_stamp+LEASE
                executed.append((cmd, ok, res))
            except Exception as err:
                self.last_error = str(err)

        now = time.monotonic()
        if now - self._last_tx >= min_interval_s:
            self._last_tx = now
            boot_ms = int((now - self._start_t) * 1000.0)
            sens = sim.sensors.last_reading if hasattr(sim, "sensors") else {}
            gps = sens.get("gps", {"lat": 16.047079, "lon": 108.206230})
            try:
                # MAVLink 1 SYS_STATUS wire order, 31 bytes including error counters.
                cpu=time.process_time()
                load=0
                if self._last_load and now>self._last_load[0]:
                    load=min(1000,max(0,round(1000*(cpu-self._last_load[1])/(now-self._last_load[0]))))
                self._last_load=(now,cpu)
                mask=(1|2|4|8|32) if sens else 0
                healthy=mask if gps.get("fix",0)>=3 else mask & ~32
                status=struct.pack("<IIIHHh6Hb",mask,mask,healthy,load,
                    min(65535,max(0,round(sim.voltage_v*1000))),
                    min(32767,max(0,round(sim.current_a*100))),
                    0,0,0,0,0,0,min(100,max(0,round(sim.soc_pct))))
                sys_stat=pack_mavlink_v1(1,self._seq+3,status)
                for pkt in (
                    encode_heartbeat(sim.armed, self._seq,sim),
                    encode_attitude(boot_ms, sim.roll_deg, -sim.pitch_deg, sim.yaw_deg, self._seq + 1,self._rates(sim)),
                    encode_global_pos(boot_ms, gps["lat"], gps["lon"], sim.z, sim.vx, sim.vy, sim.vz, sim.yaw_deg, self._seq + 2),
                    sys_stat,
                ):
                    self._tx_sock.sendto(pkt, (self.tx_host, self.tx_port))
                    self.tx_packets += 1
                self._seq = (self._seq + 4) & 0xFF
                tel_json = json.dumps({
                    "armed": sim.armed, "mode": sim.mode,
                    "time_s":sim.sim_time, "target_m":sim.target_alt, "error_m":sim.target_alt-sim.z,
                    "source":"local" if local else ("udp" if self.sticks_until else "neutral"),
                    "x_m": round(sim.x, 2), "y_m": round(sim.y, 2), "z_m": round(sim.z, 2),
                    "yaw_deg": round(sim.yaw_deg, 1) % 360., "soc_pct": round(sim.soc_pct, 1),
                    "sensors": sens,
                }).encode("utf-8")
                self._tx_sock.sendto(tel_json, (self.tx_host, self.tx_json_port))
            except Exception as err:
                self.last_error = str(err)
        return executed
