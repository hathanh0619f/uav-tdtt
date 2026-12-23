"""Shared view for the F7 history and the non-modal live flight monitor."""
from PyQt6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QCheckBox,QPushButton,QLabel,QFileDialog,QMessageBox
from PyQt6.QtGui import QPainter,QColor,QPen,QPainterPath
from PyQt6.QtCore import Qt,QTimer

LABELS=("Đặt","Thực","Sai số","Baro","GPS")
LABELS_EN=("Target","True","Error","Baro","GPS")
COLORS=("#ffc05a","#59e8d3","#ff8390","#c7a3ff","#89baff")

class Chart(QWidget):
    def __init__(self,view):
        super().__init__()
        self.view=view
        self.hover=None
        self.setMouseTracking(True)
        self.setMinimumHeight(270)

    def wheelEvent(self,event):
        self.view.zoom(.67 if event.angleDelta().y()>0 else 1.5)
        event.accept()

    def mouseMoveEvent(self,event):
        self.hover=event.position().x()
        self.update()

    def leaveEvent(self,event):
        self.hover=None
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#0c1b29"))
        en=bool(getattr(self.view,"en",False))
        lbls=LABELS_EN if en else LABELS
        history=self.view.rows
        rows=history[-int(self.view.span*10):]
        if len(rows)<2:
            p.setPen(QColor("white"))
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"Waiting for flight data" if en else "Đang chờ dữ liệu bay")
            return
        left=66
        w=self.width()-left-34
        step=(self.height()-26)/3
        start=rows[0][0]
        duration=max(.001,rows[-1][0]-start)
        xs=[left+round(w*(r[0]-start)/duration) for r in rows]
        idx=-1 if self.hover is None else min(range(len(xs)),key=lambda j:abs(xs[j]-self.hover))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        panels=(("Altitude",(1,2)),("Error",(3,)),("Sensors",(2,4,5))) if en else (("Độ cao",(1,2)),("Sai số",(3,)),("Cảm biến",(2,4,5)))
        for k,(title,series) in enumerate(panels):
            active=[j for j in series if self.view.checks[j-1].isChecked()]
            vals=[r[j] for r in rows for j in active] or [0]
            lo,hi=min(vals),max(vals)
            if k==1:
                hi=max(.1,abs(lo),abs(hi))
                lo=-hi
            pad=max(.1,(hi-lo)*.08)
            lo,hi=lo-pad,hi+pad
            top=round(k*step)+27
            h=step-35
            def y(value):
                return round(top+h*(hi-value)/(hi-lo))
            p.setPen(QColor("#daeafb"))
            p.drawText(9,top-9,title)
            for n,j in enumerate(active):
                p.setPen(QColor(COLORS[j-1]))
                p.drawText(105+n*max(116,(w-55)//3),top-9,f"{lbls[j-1]} {rows[idx][j]:.2f} m")
            for v in (lo,(hi+lo)*.5,hi):
                p.setPen(QColor("#345062"))
                p.drawLine(left,y(v),left+w,y(v))
                p.setPen(QColor("#b4ccdf"))
                p.drawText(5,y(v)+4,f"{v:.2f}")
            for j in reversed(active):
                path=QPainterPath()
                path.moveTo(xs[0],y(rows[0][j]))
                for x,r in zip(xs[1:],rows[1:]):
                    path.lineTo(x,y(r[j]))
                pen=QPen(QColor(COLORS[j-1]),1.6)
                if j in (1,4): pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.drawPath(path)
            p.setPen(QColor("#c2d9e9"))
            p.drawLine(xs[idx],top,xs[idx],round(top+h))
        for x,t in ((left,start),(left+w//2,start+duration/2),(left+w,rows[-1][0])):
            p.drawText(x-24,self.height()-6,f"{t:.1f} s")
        if self.hover is not None:
            from PyQt6.QtCore import QRect
            box=QRect(max(1,min(self.width()-92,xs[idx]-45)),self.height()-48,90,22)
            p.fillRect(box,QColor("#204868"))
            p.drawText(box,Qt.AlignmentFlag.AlignCenter,f"{rows[idx][0]:.2f} s")

class Trace(QWidget):
    def __init__(self,sim,en=False):
        super().__init__()
        self.sim=sim
        self.en=bool(en)
        self.span=30.
        layout=QVBoxLayout(self)
        row=QHBoxLayout()
        layout.addLayout(row)
        self.chart=Chart(self)
        self.checks=[]
        for text,color in zip(LABELS_EN if self.en else LABELS,COLORS):
            check=QCheckBox(text)
            check.setStyleSheet("color:"+color)
            check.setChecked(True)
            check.toggled.connect(lambda _: self.chart.update())
            self.checks.append(check)
            row.addWidget(check)
        for text,scale in (("−",1.5),("+",.67)):
            btn=QPushButton(text)
            btn.setFixedWidth(40)
            btn.clicked.connect(lambda _,s=scale:self.zoom(s))
            row.addWidget(btn)
        layout.addWidget(self.chart,1)
        self.refresh=QTimer(self)
        self.refresh.timeout.connect(self.chart.update)

    def set_language(self,lang):
        self.en=(lang=="en")
        for chk,text in zip(self.checks,LABELS_EN if self.en else LABELS):
            chk.setText(text)
        self.chart.update()

    def showEvent(self,event):
        self.refresh.start(200)
        super().showEvent(event)

    def hideEvent(self,event):
        self.refresh.stop()
        super().hideEvent(event)

    @property
    def rows(self): return list(self.sim.alt_trace)

    def zoom(self,scale):
        self.span=max(2,min(120,self.span*scale))
        self.chart.update()

    def export(self):
        import csv
        path,_=QFileDialog.getSaveFileName(self,"Export Telemetry" if self.en else "Xuất dữ liệu","altitude_trace.csv" if self.en else "do_cao.csv","CSV (*.csv)")
        if path:
            try:
                with open(path,"w",encoding="utf-8-sig",newline="") as f:
                    writer=csv.writer(f)
                    writer.writerow(("time_s","target_m","true_m","error_m","baro_m","gps_m","vtol_cruise"))
                    writer.writerows(self.rows)
            except OSError as exc:
                QMessageBox.warning(self,"CSV Export Error" if self.en else "Lỗi xuất CSV",str(exc))



class Monitor(QWidget):
    def __init__(self,parent):
        super().__init__(parent,Qt.WindowType.Window)
        en=(getattr(parent,"settings",{}).get("language")=="en")
        self.resize(790,550)
        self.setMinimumWidth(600)
        layout=QVBoxLayout(self)
        self.lbl_info=QLabel()
        layout.addWidget(self.lbl_info)
        self.trace=Trace(parent.sim,en=en)
        layout.addWidget(self.trace)
        self.btn_export=QPushButton()
        self.btn_export.clicked.connect(self.trace.export)
        layout.addWidget(self.btn_export)
        self.set_language("en" if en else "vi")

    def set_language(self,lang):
        en=(lang=="en")
        self.setWindowTitle("CODE UAV TO PASS • Live Telemetry Monitor" if en else "CODE UAV TO PASS • Theo dõi trực tiếp")
        self.lbl_info.setText(
            "Live telemetry · Scroll to zoom, hover to inspect · Close window to return"
            if en else
            "Đang bay trực tiếp · Cuộn để phóng, rê chuột để đọc · Đóng cửa sổ để trở về"
        )
        self.btn_export.setText("Export CSV" if en else "Xuất CSV")
        self.trace.set_language(lang)
