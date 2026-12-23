"""Educational Python subset. No eval, imports, filesystem or arbitrary object access."""
import ast
import math
import random
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPlainTextEdit,
                             QPushButton,QDoubleSpinBox,QTabWidget,QWidget,QTextBrowser,QFileDialog)
from PyQt6.QtGui import QFont,QColor,QPainter,QPen,QTextCursor,QSyntaxHighlighter,QTextCharFormat
from PyQt6.QtCore import Qt, QRegularExpression
from uav_core import UAVSimulator

COMMANDS = dict(takeoff="TAKEOFF",next_target="GOTO_NEXT",all_targets="ALL_TARGETS",
                payload="PAYLOAD",orbit="ORBIT",home="RTL")


class _PyHighlighter(QSyntaxHighlighter):
    """Lightweight pure-Python syntax highlighter for the Flight Lab editor."""

    def __init__(self, doc):
        super().__init__(doc)
        self._rules = []
        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(QColor("#c084fc"))
        kw_fmt.setFontWeight(QFont.Weight.Bold)
        for kw in ("for", "in", "range", "def", "if", "else", "return"):
            self._rules.append((QRegularExpression(rf"\b{kw}\b"), kw_fmt))
        fn_fmt = QTextCharFormat()
        fn_fmt.setForeground(QColor("#38bdf8"))
        for fn in (*COMMANDS, "goto"):
            self._rules.append((QRegularExpression(rf"\b{fn}\b"), fn_fmt))
        num_fmt = QTextCharFormat()
        num_fmt.setForeground(QColor("#fbbf24"))
        self._rules.append((QRegularExpression(r"\b\d+\b"), num_fmt))
        cm_fmt = QTextCharFormat()
        cm_fmt.setForeground(QColor("#64748b"))
        self._rules.append((QRegularExpression(r"#[^\n]*"), cm_fmt))

    def highlightBlock(self, text):
        for rx, fmt in self._rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)


def compile_plan(source):
    if len(source)>6000:
        raise ValueError("Tối đa 6.000 ký tự")
    plan, names = [], {}
    def walk(body, depth=0):
        if depth>3:
            raise ValueError("Tối đa ba vòng lặp lồng nhau")
        for node in body:
            line = node.lineno
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                if isinstance(node.value,ast.Constant) and type(node.value.value) is int:
                    names[node.targets[0].id] = node.value.value
                    continue
            if isinstance(node,ast.For) and not node.orelse and isinstance(node.target,ast.Name):
                c=node.iter
                if isinstance(c,ast.Call) and isinstance(c.func,ast.Name) and c.func.id=="range" and len(c.args)==1 and not c.keywords:
                    arg=c.args[0]
                    count=names.get(arg.id) if isinstance(arg,ast.Name) else getattr(arg,"value",None)
                    if type(count) is int and 1<=count<=10:
                        for i in range(count):
                            names[node.target.id]=i
                            walk(node.body,depth+1)
                        continue
            if isinstance(node,ast.Expr) and isinstance(node.value,ast.Call):
                c=node.value
                if isinstance(c.func,ast.Name) and c.func.id=="goto" and len(c.args)==3 and not c.keywords:
                    def _num(expr):
                        if isinstance(expr, ast.Constant) and type(expr.value) in (int, float):
                            v = float(expr.value)
                            return v if math.isfinite(v) else None
                        if isinstance(expr, ast.Name) and expr.id in names:
                            return float(names[expr.id])
                        if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, (ast.UAdd, ast.USub)):
                            v = _num(expr.operand)
                            return None if v is None else (-v if isinstance(expr.op, ast.USub) else v)
                        if isinstance(expr, ast.BinOp) and isinstance(expr.op, (ast.Add, ast.Sub, ast.Mult)):
                            l, r = _num(expr.left), _num(expr.right)
                            if l is None or r is None:
                                return None
                            res = l + r if isinstance(expr.op, ast.Add) else (l - r if isinstance(expr.op, ast.Sub) else l * r)
                            return res if math.isfinite(res) else None
                        return None
                    xyz=[_num(a) for a in c.args]
                    if not all(v is not None and math.isfinite(v) and lo<=v<=hi for v,lo,hi in zip(xyz,(20,20,5),(580,430,100))):
                        raise ValueError(f"Dòng {line} • goto(x, y, z) cần số trong giới hạn 20–580, 20–430, 5–100 m")
                    if len(plan)>=32:
                        raise ValueError("Tối đa 32 lệnh bay")
                    plan.append((line,("goto",*xyz),dict(names)))
                    continue
                if isinstance(c.func,ast.Name) and c.func.id in COMMANDS and not c.args and not c.keywords:
                    if len(plan)>=32:
                        raise ValueError("Tối đa 32 lệnh bay")
                    plan.append((line,COMMANDS[c.func.id],dict(names)))
                    continue
            raise ValueError(f"Dòng {line} không hợp lệ. Chỉ dùng lệnh mẫu, số nguyên và range(1..10).")
    walk(ast.parse(source).body)
    if not plan or plan[0][1]!="TAKEOFF" or plan[-1][1]!="RTL":
        raise ValueError("Bắt đầu bằng takeoff() và kết thúc bằng home()")
    for line,cmd,_ in plan[1:-1]:
        if cmd in ("TAKEOFF","RTL"):
            raise ValueError(f"Dòng {line} sai vị trí cất cánh hoặc về nhà")
    return plan


def trial(sim, gains, en=False):
    from flight_metrics import pid_windows
    test = UAVSimulator(sim.build_names, sim.mission_name)
    test.set_map(sim.map_id)
    if sim.testing:
        test.enter_range()
    else:
        test.set_weather(sim.weather_id)
    test.pid_z.kp, test.pid_z.ki, test.pid_z.kd = gains
    ok, msg = test.quick_takeoff(10)
    if not ok:
        raise ValueError(msg)
    z = []
    rows = [{"time_s": 0.0, "mode": test.mode, "alt_m": 0.0, "target_alt_m": 10.0}]
    for i in range(1, 1601):
        test.step(0.01)
        z.append(test.z)
        if i % 5 == 0:
            rows.append({"time_s": round(i * 0.01, 3), "mode": test.mode, "alt_m": test.z, "target_alt_m": 10.0})
    segs = pid_windows(rows)
    m = segs[-1] if segs else {}
    rise = f"{m['rise_time_s']:.2f} s" if m.get("rise_time_s") is not None else "—"
    ov = f"{m['overshoot_pct']:.1f}%" if m.get("overshoot_pct") is not None else "0.0%"
    settle = f"{m['settling_time_s']:.2f} s" if m.get("settling_time_s") is not None else ("unsettled" if en else "chưa ổn định")
    err = m.get("steady_err_m", 10.0 - sum(z[-100:]) / 100.0)
    rmse = m.get("rmse_m", math.sqrt(sum((v - 10.0) ** 2 for v in z) / len(z)))
    if en:
        return z, (
            f"Rise 10–90% {rise}   •   Overshoot {ov}   •   Settling ±5% {settle}\n"
            f"Last-1s error {err:+.3f} m   •   RMSE {rmse:.2f} m"
        )
    return z, (
        f"Tăng 10–90% {rise}   •   Vượt {ov}   •   Ổn định ±5% {settle}\n"
        f"Sai số cuối 1 s {err:+.3f} m   •   RMSE {rmse:.2f} m"
    )


class Plot(QWidget):
    traces=()
    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#101c30"))
        top=max([12]+[max(t) for t in self.traces])
        w,h=self.width()-62,self.height()-45
        for v in (0,5,10):
            y=round(15+h*(1-v/top))
            p.setPen(QColor("#7990ad"))
            p.drawText(4,y+4,f"{v} m")
            p.drawLine(42,y,w+42,y)
        for sec in range(0,17,4):
            p.drawText(38+round(w*sec/16),h+35,f"{sec}s")
        for t,color in zip(self.traces,("#ffb347","#4cebd6")):
            p.setPen(QPen(QColor(color),2))
            prev=(42,h+15)
            for i,v in enumerate(t):
                pt=(42+round(w*(i+1)/len(t)),15+round(h*(1-v/top)))
                p.drawLine(*prev,*pt)
                prev=pt


from telemetry_view import Trace

class Lab(QDialog):
    def __init__(self,w,tab=0):
        super().__init__(w)
        self.w=w
        en = (getattr(w, "settings", {}).get("language") == "en")
        self._en = en
        self.setWindowTitle("CODE UAV TO PASS  /  Flight Lab" if en else "CODE UAV TO PASS  /  Phòng thực hành")
        self.resize(840,610)
        tabs=QTabWidget()
        QVBoxLayout(self).addWidget(tabs)
        def page(name):
            item=QWidget()
            tabs.addTab(item,name)
            return QVBoxLayout(item)
        def button(row,title,fn):
            b=QPushButton(title)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            row.addWidget(b)
        box=page("Python Scripting" if en else "Python mô phỏng")
        box.addWidget(QLabel(("Safe Python subset   •   " if en else "Lập kế hoạch bằng Python giới hạn   •   ")+", ".join(k+"()" for k in COMMANDS)))
        self.code=QPlainTextEdit("takeoff()\nn = 2\nfor i in range(n):\n    next_target()\nall_targets()\nhome()")
        if w.testing:
            self.code.setPlainText(("# Test Range • x, y, alt (m)\n" if en else "# Bãi thử • x, y, độ cao (m)\n")+"takeoff()\ngoto(330, 225, 22)\ngoto(330, 255, 30)\nhome()")
        self.code.setFont(QFont("Consolas",12))
        self._hl = _PyHighlighter(self.code.document())
        box.addWidget(self.code)
        self.code.textChanged.connect(self.reset)
        self.out=QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumHeight(142)
        box.addWidget(self.out)
        row=QHBoxLayout()
        box.addLayout(row)
        button(row,"Open .py" if en else "Mở .py",self.open_py)
        button(row,"Save .py" if en else "Lưu .py",self.save_py)
        button(row,"From blocks" if en else "Từ khối lệnh",self.convert)
        button(row,"2D Map" if en else "Bản đồ 2D",self.open_map)
        button(row,"Check" if en else "Kiểm tra",lambda:self.plan("check"))
        button(row,"Step" if en else "Từng bước",lambda:self.plan("step"))
        button(row,"Run new flight" if en else "Chạy chuyến mới",lambda:self.plan("run"))
        self.reset()
        box=page("Altitude PID" if en else "PID độ cao")
        box.addWidget(QLabel("Compare 10 m step takeoff over 16 s   •   Amber = current   •   Cyan = test" if en else "So sánh cất cánh lên 10 m trong 16 giây   •   Cam = hiện tại   •   Xanh = thử nghiệm"))
        row=QHBoxLayout()
        box.addLayout(row)
        self.spins=[]
        self.pid=w.sim.pid_z
        for name,val in zip(("Kp","Ki","Kd"),self.values()):
            row.addWidget(QLabel(name))
            b=QDoubleSpinBox()
            b.setRange(0,2)
            b.setDecimals(3)
            b.setSingleStep(.01)
            b.setValue(val)
            row.addWidget(b)
            self.spins.append(b)
        button(row,"Compare" if en else "So sánh",self.compare)
        button(row,"Apply" if en else "Áp dụng",self.apply)
        self.plot=Plot()
        box.addWidget(self.plot,1)
        self.result=QLabel("Adjust Kp/Ki/Kd and observe rise time, overshoot & ±5% settling." if en else "Thử thay đổi từng hệ số và quan sát độ vọt lố.")
        box.addWidget(self.result)
        box=page("Propulsion & Anatomy" if en else "Động cơ và cấu tạo")
        s=w.sim
        info=QTextBrowser()
        desc=(
            {"frame":"Frame sets rotor count, span and N-1 redundancy.","motor":"ESC regulates BLDC speed; KV is unloaded RPM per volt.","prop":"Propellers convert shaft torque into thrust (inches).","battery":"S is series cell count; capacity in mAh.","payload":"Mission payload alters AUW and flight endurance."}
            if en else
            {"frame":"Khung quyết định số trục và vị trí động cơ.","motor":"ESC điều chỉnh tốc độ động cơ. KV biểu thị vòng/phút trên mỗi volt khi không tải.","prop":"Cánh quạt tạo lực đẩy. Chiều dài được tính bằng inch.","battery":"S là số cell nối tiếp. Dung lượng tính theo mAh.","payload":"Tải nhiệm vụ làm thay đổi khối lượng và thời lượng bay."}
        )
        from i18n import part_display
        lang_lab = "en" if en else "vi"
        html=("<h2>Active Configuration</h2>" if en else "<h2>Cấu hình đang chọn</h2>")
        for k,v in desc.items():
            html+=f"<p><b>{part_display(lang_lab, w.build_names.get(k,''))}</b><br>{v}</p>"
        html+=("<p>TWR = max thrust / weight. Values above 1.8 provide safe wind-penetration margin.</p>" if en else "<p>TWR = lực đẩy tối đa / trọng lượng. TWR cao hơn 1 cho biết còn dư lực theo mô hình.</p>")
        html+=("<h3>Live Flight Snapshot</h3>" if en else "<h3>Ảnh chụp trạng thái chuyến hiện tại</h3>")
        html+=" • ".join(f"M{i+1} {f:.2f} N" for i,f in enumerate(s.motor_forces)) or ("Not airborne" if en else "Chưa bay")
        html+=(f"<p>Wing lift {s.wing_lift:.2f} N • Drag {s.drag_n:.2f} N</p>" if en else f"<p>Lực nâng cánh {s.wing_lift:.2f} N • Lực cản {s.drag_n:.2f} N</p>")
        if hasattr(s, "sensors"):
            sr = s.sensors.last_reading
            html+="<h3>Sensors (IMU / Baro / GPS / Mag)</h3>" if en else "<h3>Cảm biến (IMU / Baro / GPS / Mag)</h3>"
            html+=f"<p>GPS: {sr['gps']['lat']:.6f}, {sr['gps']['lon']:.6f} | Sats {sr['gps']['sats']} | HDOP {sr['gps']['hdop']}<br>"
            html+=f"Baro: {sr['baro']['alt_m']:.2f} m ({sr['baro']['pressure_hpa']:.1f} hPa, {sr['baro']['temp_c']:.1f}°C)<br>"
            html+=f"IMU ({'X fwd, Y left, Z up' if en else 'X tiến, Y trái, Z lên'}): ax={sr['imu']['ax_mps2']:+.2f} ay={sr['imu']['ay_mps2']:+.2f} az={sr['imu']['az_mps2']:+.2f} m/s² • Mag={sr['mag']['heading_deg']:.1f}°</p>"
        info.setHtml(html)
        box.addWidget(info)
        box=page("Flight Telemetry" if en else "Dữ liệu bay")
        box.addWidget(QLabel("History · metres & seconds   •   Error = Target − True   •   Scroll to zoom, hover to inspect" if en else "Lịch sử · mét và giây   •   Sai số = Đặt − Thực   •   Cuộn để phóng, rê chuột để đọc"))
        trace=Trace(s,en=en)
        box.addWidget(trace,1)
        box.addWidget(QLabel("True is simulation altitude. Baro and GPS are noisy sensor measurements." if en else "Thực là độ cao trong mô hình. Baro và GPS là hai phép đo có thể có nhiễu."))
        button(box,"Export CSV · up to last 10 min" if en else "Xuất CSV · tối đa 10 phút gần nhất",trace.export)
        tabs.setCurrentIndex(tab)

    def open_py(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open Python script" if self._en else "Mở script Python", "", "Python (*.py)")
        if p:
            try:
                with open(p, "r", encoding="utf-8-sig") as f:
                    source=f.read(6001)
                if len(source)>6000:
                    raise ValueError("Max 6,000 characters" if self._en else "Tối đa 6.000 ký tự")
                self.code.setPlainText(source)
            except (OSError,ValueError) as exc:
                self.out.setPlainText(f"{'Open failed' if self._en else 'Không mở được'} • {exc}")

    def save_py(self):
        p, _ = QFileDialog.getSaveFileName(self, "Save Python script" if self._en else "Lưu script Python", "mission_script.py", "Python (*.py)")
        if p:
            try:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(self.code.toPlainText())
            except OSError as exc:
                self.out.setPlainText(f"{'Save failed' if self._en else 'Không lưu được'} • {exc}")
                return
            self.out.setPlainText(f"{'Saved' if self._en else 'Đã lưu'}: {p}")

    def values(self):
        return self.pid.kp,self.pid.ki,self.pid.kd

    def reset(self):
        self.index=0
        self.out.setPlainText(
            "Step previews commands and loop variables. Run new flight resets UAV and telemetry log."
            if self._en else
            "Từng bước chỉ xem lệnh và biến. Chạy chuyến mới sẽ đặt lại UAV và nhật ký hiện tại."
        )

    def convert(self):
        inv={v:k for k,v in COMMANDS.items()}
        self.code.setPlainText("\n".join(("goto"+str(b[1:]) if isinstance(b,tuple) else inv[b]+"()") for b in self.w.flight_blocks))

    def open_map(self):
        from range_map import MapPlannerDialog
        dlg = MapPlannerDialog(self.w)
        if dlg.exec():
            self.accept()
        dlg.deleteLater()

    def plan(self,mode):
        try:
            steps=compile_plan(self.code.toPlainText())
        except (SyntaxError,ValueError,RecursionError) as err:
            self.out.setPlainText(str(err))
            return
        if not self.w.testing and any(isinstance(cmd,tuple) for _,cmd,_ in steps):
            self.out.setPlainText(
                "goto() is only available in Test Range. Switch to Test Range before opening F7."
                if self._en else
                "goto chỉ dùng trong Bãi thử. Hãy chọn Bãi thử trước khi mở F7."
            )
            return
        if mode=="step":
            line,cmd,names=steps[self.index]
            cursor=QTextCursor(self.code.document().findBlockByNumber(line-1))
            cursor.select(QTextCursor.SelectionType.LineUnderCursor)
            self.code.setTextCursor(cursor)
            self.out.setPlainText(f"{'Line' if self._en else 'Dòng'} {line} • {cmd} • {names}")
            self.index=(self.index+1)%len(steps)
        elif mode=="check":
            self.out.setPlainText(" → ".join(str(x[1]) for x in steps))
        else:
            ok,msg=self.w.run_program([x[1] for x in steps])
            if ok:
                self.accept()
            else:
                self.out.setPlainText(str(msg))

    def compare(self):
        state=random.getstate()
        try:
            results=[]
            for params in (self.values(),[x.value() for x in self.spins]):
                random.seed(42)
                results.append(trial(self.w.sim,params,en=self._en))
            self.plot.traces=[x[0] for x in results]
            self.plot.update()
            lbls = ("Current", "Test") if self._en else ("Hiện tại", "Thử nghiệm")
            self.result.setText("\n".join(f"{name}: {r[1]}" for name,r in zip(lbls,results)))
        except ValueError as err:
            self.result.setText(str(err))
        finally:
            random.setstate(state)

    def apply(self):
        self.pid.kp,self.pid.ki,self.pid.kd=[x.value() for x in self.spins]
        self.pid.reset()
        self.result.setText("Applied to the current simulation session." if self._en else "Đã áp dụng cho phiên mô phỏng này.")
