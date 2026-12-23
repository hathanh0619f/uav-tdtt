"""Arbitrate simulated pilot inputs and expose the active source to Qt."""
import time

def process_controls(self):
    paused=self.sim.mission_state=="PAUSED"
    local=not paused and self._apply_keyboard_sticks()
    self.input_source="Cần ảo" if self.flight_gl._stick_drag is not None else ("Phím" if local else "Tự động" if self.sim.mode in ("AUTO","LAND","LOITER") or self.sim.mode.startswith("RTL") else "Trung tâm")
    if not self.flight_gl.show_title_screen and hasattr(self, "gamepad") and self.settings.get("gamepad_enabled", True):
        gp = self.gamepad.poll()
        if not gp.get("connected"):
            self._pad_engaged=False
        else:
            edges = gp.get("edges", ())
            if "PAUSE" in edges:
                self._open_settings(flight_pause_mode=True)
                return  # Discard input sampled before the modal dialog.
            if not paused:
                for cmd in edges:
                    self._send_simple_cmd(cmd)
            moved=any(abs(gp[k])>.10 for k in ("pitch","roll","thr","yaw"))
            if not moved:
                self._pad_engaged=False
            if moved and not local and not paused and not getattr(self,"_pad_engaged",False):
                self._pad_engaged=True
                if self.sim.mode in ("AUTO","LOITER","RTL_CLIMB","RTL_CRUISE","RTL_DESCEND","LAND"):
                    self.link.send_command("MANUAL_TAKEOVER")
            if not local and not paused and any(abs(gp[k]) > 0.01 for k in ("pitch", "roll", "thr", "yaw")):
                local=True
                self.input_source="Tay cầm"
                self.link.send_command("SET_STICKS", pitch=gp["pitch"], roll=gp["roll"], thr=gp["thr"], yaw=gp["yaw"])

    else:
        self._pad_engaged=False

    if hasattr(self, "sitl") and self.sitl.enabled:
        self.sitl.tick(self.sim, self.link, local=local)


def flight_readout(w):
    sim=w.sim
    bridge=w.sitl
    policy=bridge.policy
    en = (getattr(w, "settings", {}).get("language") == "en")
    src_map = {"Cần ảo": "Stick", "Phím": "Keys", "Tự động": "Auto", "Trung tâm": "Center", "Tay cầm": "Gamepad"}
    raw_src = "UDP" if bridge.sticks_until else w.input_source
    src = src_map.get(raw_src, raw_src) if en else raw_src
    if sim.mission_state=="PAUSED":
        src = "Paused" if en else "Tạm dừng"
    if en:
        text=[f"{sim.mode} · {src}",f"Tgt {sim.target_alt:.1f} m   True {sim.z:.1f} m",
              f"Err {sim.target_alt-sim.z:+.1f} m   Baro {sim.sensors.last_reading['baro']['alt_m']:.1f} m"]
    else:
        text=[f"{sim.mode} · {src}",f"Đặt {sim.target_alt:.1f} m   Thực {sim.z:.1f} m",
              f"Sai số {sim.target_alt-sim.z:+.1f} m   Baro {sim.sensors.last_reading['baro']['alt_m']:.1f} m"]
    if w.technical.isChecked():
        wall=getattr(w,"wall_s",0.)
        lost=getattr(w,"lost_s",0.)
        rtf=getattr(w,"_rtf",1.)
        if en:
            text.extend([f"Real {wall:.1f}s   Sim {sim.sim_time:.1f}s",
                         f"RTF {rtf:.2f}   Lag {lost:.2f}s"+(" !" if rtf<.9 or lost>.5 else "")])
            if not bridge.enabled:
                text.append("SITL · Off" if not bridge.last_error else "SITL · Port error")
            else:
                state="Wait RX" if policy.last_rx is None else ("RX OK" if time.monotonic()-policy.last_rx<1 else "RX Lost")
                text.append(f"SITL {state}   TX {bridge.tx_packets}")
                age="—" if policy.age_ms is None else f"{policy.age_ms:.0f} ms"
                text.append(f"Cmd {age}   Miss {policy.missing}  Drop {policy.dropped}")
        else:
            text.extend([f"Thực {wall:.1f}s   Mô phỏng {sim.sim_time:.1f}s",
                         f"RTF {rtf:.2f}   Trễ {lost:.2f}s"+(" !" if rtf<.9 or lost>.5 else "")])
            if not bridge.enabled:
                text.append("SITL · Tắt" if not bridge.last_error else "SITL · Lỗi mở cổng")
            else:
                state="Chờ RX" if policy.last_rx is None else ("Có RX" if time.monotonic()-policy.last_rx<1 else "Ngừng RX")
                text.append(f"SITL {state}   TX {bridge.tx_packets}")
                age="—" if policy.age_ms is None else f"{policy.age_ms:.0f} ms"
                text.append(f"Lệnh {age}   Thiếu {policy.missing}  Bỏ {policy.dropped}")
    return "\n".join(text)


from PyQt6.QtWidgets import QLabel
from PyQt6.QtGui import QPainter,QColor
from PyQt6.QtCore import Qt


class FlightReadout(QLabel):
    """Invalidate changed rows without relaying out the whole scroll area."""
    def __init__(self):
        super().__init__()
        self.lines=[]
        self.serial=0
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMinimumWidth(1)
        self.setFixedHeight(155)

    def setText(self,text):
        lines=text.splitlines()
        if lines==self.lines:
            return
        old,self.lines=self.lines,lines
        self.serial+=1
        self.setAccessibleName(text)
        if len(lines)!=len(old):
            self.setFixedHeight(16+len(lines)*20)
            self.update()
        else:
            for i,(before,after) in enumerate(zip(old,lines)):
                if before!=after:
                    self.update(0,5+20*i,self.width(),22)

    def text(self):
        return chr(10).join(self.lines)

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(event.rect(),QColor("#0d2533"))
        for i,line in enumerate(self.lines):
            p.setPen(QColor("#ffc062" if "!" in line else "#baf7ed"))
            p.drawText(8,21+i*20,line)
        p.end()
