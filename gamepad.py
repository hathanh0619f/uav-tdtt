# -*- coding: utf-8 -*-
"""
gamepad.py — Pure Python Windows XInput gamepad/RC controller adapter (zero dependencies).
Supports Mode 2 (left: thr/yaw, right: pitch/roll) and Mode 1, configurable deadzone,
trigger boost, button edge events (A=Takeoff, B=Land, X=Payload, Y=RTL, Start=Pause).
"""

import ctypes
import os

XINPUT_BTN_A = 0x1000
XINPUT_BTN_B = 0x2000
XINPUT_BTN_X = 0x4000
XINPUT_BTN_Y = 0x8000
XINPUT_BTN_START = 0x0010
XINPUT_BTN_BACK = 0x0020

if os.name == "nt":
    from ctypes import wintypes

    class _XINPUT_GAMEPAD(ctypes.Structure):
        _fields_ = [
            ("wButtons", wintypes.WORD),
            ("bLeftTrigger", ctypes.c_ubyte),
            ("bRightTrigger", ctypes.c_ubyte),
            ("sThumbLX", ctypes.c_short),
            ("sThumbLY", ctypes.c_short),
            ("sThumbRX", ctypes.c_short),
            ("sThumbRY", ctypes.c_short),
        ]

    class _XINPUT_STATE(ctypes.Structure):
        _fields_ = [
            ("dwPacketNumber", wintypes.DWORD),
            ("Gamepad", _XINPUT_GAMEPAD),
        ]


def _load_xinput():
    if os.name != "nt" or not hasattr(ctypes, "windll"):
        return None
    for dll in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
        try:
            lib = ctypes.windll.LoadLibrary(dll)
            lib.XInputGetState.argtypes = [wintypes.DWORD, ctypes.POINTER(_XINPUT_STATE)]
            lib.XInputGetState.restype = wintypes.DWORD
            return lib
        except Exception:
            continue
    return None


def _norm_axis(raw: int, deadzone: float = 0.14) -> float:
    val = max(-1.0, min(1.0, float(raw) / 32767.0))
    if abs(val) < deadzone:
        return 0.0
    sgn = 1.0 if val > 0.0 else -1.0
    return sgn * (abs(val) - deadzone) / max(1e-4, 1.0 - deadzone)


class GamepadInput:
    """Non-blocking XInput RC controller poller."""

    def __init__(self, user_index: int = 0, deadzone: float = 0.14, mode: int = 2, state_reader=None):
        self.user_index = int(user_index)
        self.deadzone = max(0.02, min(0.45, float(deadzone)))
        self.mode = 1 if int(mode) == 1 else 2
        self._reader = state_reader
        self._lib = None if state_reader is not None else _load_xinput()
        self._prev_buttons = 0
        self.connected = False
        self.last_state = {"pitch": 0.0, "roll": 0.0, "thr": 0.0, "yaw": 0.0, "boost": False, "edges": []}

    def _read_raw(self):
        if self._reader is not None:
            return self._reader(self.user_index)
        if self._lib is None:
            return None
        from time import monotonic
        if monotonic() < getattr(self, "_probe_at",0.0):
            return None
        st = _XINPUT_STATE()
        res = self._lib.XInputGetState(self.user_index, ctypes.byref(st))
        if res != 0:
            self._probe_at = monotonic()+0.5
            return None
        g = st.Gamepad
        return {
            "buttons": int(g.wButtons),
            "lt": int(g.bLeftTrigger),
            "rt": int(g.bRightTrigger),
            "lx": int(g.sThumbLX),
            "ly": int(g.sThumbLY),
            "rx": int(g.sThumbRX),
            "ry": int(g.sThumbRY),
        }

    def poll(self) -> dict:
        raw = self._read_raw()
        if raw is None:
            self.connected = False
            self._prev_buttons = 0
            self.last_state = {"connected": False, "pitch": 0.0, "roll": 0.0, "thr": 0.0, "yaw": 0.0, "boost": False, "edges": []}
            return self.last_state

        self.connected = True
        lx = _norm_axis(raw["lx"], self.deadzone)
        ly = _norm_axis(raw["ly"], self.deadzone)
        rx = _norm_axis(raw["rx"], self.deadzone)
        ry = _norm_axis(raw["ry"], self.deadzone)
        if self.mode == 2:
            thr, yaw, pitch, roll = ly, lx, ry, rx
        else:
            pitch, yaw, thr, roll = ly, lx, ry, rx

        btns = int(raw["buttons"])
        pressed = btns & (~self._prev_buttons)
        self._prev_buttons = btns
        edges = []
        for mask, cmd in (
            (XINPUT_BTN_A, "QUICK_TAKEOFF"),
            (XINPUT_BTN_B, "LAND"),
            (XINPUT_BTN_X, "PAYLOAD_TRIGGER"),
            (XINPUT_BTN_Y, "RTL"),
            (XINPUT_BTN_START, "PAUSE"),
        ):
            if pressed & mask:
                edges.append(cmd)

        boost = (raw["rt"] > 100)
        self.last_state = {
            "connected": True,
            "pitch": round(pitch, 3),
            "roll": round(roll, 3),
            "thr": round(thr, 3),
            "yaw": round(yaw, 3),
            "boost": boost,
            "edges": edges,
        }
        return self.last_state
