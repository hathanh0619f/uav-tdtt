# -*- coding: utf-8 -*-
"""
report_exporter.py — Pure Python experimental PDF & Markdown report generator (zero web assets).
Uses PyQt6 QPdfWriter + QPainter to draw crisp vector A4 reports directly from Blackbox flight logs.
"""

import json
import os
from datetime import datetime
from PyQt6.QtCore import QMarginsF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen


from flight_metrics import energy_label
from i18n import log_display, map_text, mission_display, part_display

def export_markdown_report(out_path: str, records, metrics: dict, context: dict, pilot_name: str = "Phi công UAV", language: str = "vi") -> str:
    """Export a clean UTF-8 Markdown summary report ready for project docs."""
    en = (language == "en")
    lang = "en" if en else "vi"
    build = (context or {}).get("build", {})
    pm = (metrics or {}).get("pid_metrics", {})
    map_id = (context or {}).get("map", "N/A")
    mode_lbl = ("UAV Test Range (10 m)" if en else "Bãi thử nghiệm UAV (10 m)") if (context or {}).get("testing") else map_text(lang, map_id, (map_id, "", ""))[0]
    m_name = mission_display(lang, (context or {}).get("mission", "N/A"))[0]
    if en:
        lines = [
            "# UAV Flight Experiment Report — CODE UAV TO PASS",
            "",
            f"- **Exported:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"- **Pilot:** {pilot_name}",
            f"- **Mode / Map:** {mode_lbl}",
            f"- **Weather:** `{(context or {}).get('weather', 'clear')}`",
            f"- **Mission:** {m_name}",
            f"- **Recorded Samples:** {len(records or [])}",
            "",
            "## 1. UAV Hardware Configuration",
            "| Component | Specification |",
            "|---|---|",
            f"| Airframe | {part_display(lang, build.get('frame', '—'))} |",
            f"| Motor / ESC | {part_display(lang, build.get('motor', '—'))} |",
            f"| Propeller | {part_display(lang, build.get('prop', '—'))} |",
            f"| LiPo Battery | {part_display(lang, build.get('battery', '—'))} |",
            f"| Mission Payload | {part_display(lang, build.get('payload', '—'))} |",
            "",
            "## 2. Performance & Altitude PID Step Metrics",
            "| Metric | Result |",
            "|---|---|",
            f"| Flight Time | {metrics.get('duration_s', 0)} s |",
            f"| Distance | {metrics.get('distance_km', 0)} km |",
            f"| Energy Efficiency | {energy_label(metrics)} |",
            f"| Peak Current / Min V | {metrics.get('peak_current_a', 0)} A / {metrics.get('min_v_cell', 0)} V/cell |",
            f"| Altitude RMSE | {pm.get('rmse_m', metrics.get('rmse_m', '—'))} m |",
            f"| Rise Time (10–90%) | {pm.get('rise_time_s', '—')} s |",
            f"| Overshoot | {pm.get('overshoot_pct', '—')} % |",
            f"| Settling Time (±5%) | {pm.get('settling_time_s', '—')} s |",
            f"| Steady-state Error | {pm.get('steady_err_m', '—')} m |",
            f"| Oscillations | {pm.get('oscillations', 0)} |",
            "",
            "## 3. Technical Notes & Recommendations",
        ]
    else:
        lines = [
            "# Báo cáo Thực nghiệm Bay UAV — CODE UAV TO PASS",
            "",
            f"- **Thời gian xuất:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"- **Phi công:** {pilot_name}",
            f"- **Chế độ / Bản đồ:** {mode_lbl}",
            f"- **Thời tiết:** `{(context or {}).get('weather', 'clear')}`",
            f"- **Nhiệm vụ:** {m_name}",
            f"- **Số mẫu ghi nhận:** {len(records or [])}",
            "",
            "## 1. Cấu hình phần cứng UAV",
            "| Thành phần | Giá trị |",
            "|---|---|",
            f"| Khung | {build.get('frame', '—')} |",
            f"| Động cơ / ESC | {build.get('motor', '—')} |",
            f"| Cánh quạt | {build.get('prop', '—')} |",
            f"| Pin LiPo | {build.get('battery', '—')} |",
            f"| Tải nhiệm vụ | {build.get('payload', '—')} |",
            "",
            "## 2. Chỉ số hiệu suất & đáp ứng PID",
            "| Chỉ số | Kết quả |",
            "|---|---|",
            f"| Thời gian bay | {metrics.get('duration_s', 0)} s |",
            f"| Quãng đường | {metrics.get('distance_km', 0)} km |",
            f"| Hiệu suất năng lượng | {energy_label(metrics)} |",
            f"| Dòng đỉnh / Áp đáy | {metrics.get('peak_current_a', 0)} A / {metrics.get('min_v_cell', 0)} V/cell |",
            f"| RMSE độ cao | {pm.get('rmse_m', metrics.get('rmse_m', '—'))} m |",
            f"| Rise Time (10–90%) | {pm.get('rise_time_s', '—')} s |",
            f"| Overshoot | {pm.get('overshoot_pct', '—')} % |",
            f"| Settling Time | {pm.get('settling_time_s', '—')} s |",
            f"| Steady-state Error | {pm.get('steady_err_m', '—')} m |",
            f"| Dao động | {pm.get('oscillations', 0)} |",
            "",
            "## 3. Nhận xét & khuyến nghị kỹ thuật",
        ]
    for adv in (metrics or {}).get("advice", ["Không có nhận xét."]):
        lines.append(f"- {log_display(lang, adv)}")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_path


def export_pdf_report(out_path: str, records, metrics: dict, context: dict, pilot_name: str = "Phi công UAV", language: str = "vi") -> str:
    """Render a vector A4 experimental PDF report using PyQt6 QPdfWriter + QPainter."""
    en = (language == "en")
    lang = "en" if en else "vi"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    from PyQt6.QtGui import QFontDatabase
    if "Segoe UI" not in QFontDatabase.families() and os.name=="nt":
        fonts=os.path.join(os.environ.get("WINDIR",r"C:\Windows"),"Fonts")
        for name in ("segoeui.ttf","segoeuib.ttf","consola.ttf","consolab.ttf"):
            QFontDatabase.addApplicationFont(os.path.join(fonts,name))
    if not QFontDatabase.families():
        raise OSError("No fonts available for PDF export." if en else "Không tìm thấy phông chữ để xuất PDF.")
    writer = QPdfWriter(out_path)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(14, 14, 14, 14), QPageLayout.Unit.Millimeter)
    writer.setResolution(150)
    writer.setTitle("CODE UAV TO PASS — UAV Flight Experiment Report" if en else "CODE UAV TO PASS — Báo cáo Thực nghiệm UAV")

    p = QPainter(writer)
    if not p.isActive():
        raise OSError("Cannot write PDF. Check write permissions and close open files." if en else "Không thể ghi PDF. Kiểm tra quyền ghi và đóng tệp đang mở.")
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pw = writer.width()
    ph = writer.height()

    # Header band
    p.fillRect(QRectF(0, 0, pw, 150), QColor("#0f172a"))
    p.fillRect(QRectF(0, 144, pw, 6), QColor("#14b8a6"))
    p.setPen(QColor("#ffffff"))
    p.setFont(QFont("Segoe UI", 20, QFont.Weight.Bold))
    p.drawText(QRectF(32, 24, pw - 64, 52), Qt.AlignmentFlag.AlignLeft,
               "CODE UAV TO PASS — UAV FLIGHT EXPERIMENT REPORT" if en else "CODE UAV TO PASS — BÁO CÁO THỰC NGHIỆM UAV")
    p.setPen(QColor("#94a3b8"))
    p.setFont(QFont("Segoe UI", 10))
    map_id = (context or {}).get("map", "N/A")
    mode_lbl = ("UAV Test Range (10 m)" if en else "Bãi thử nghiệm UAV (10 m)") if (context or {}).get("testing") else map_text(lang, map_id, (map_id, "", ""))[0]
    p.drawText(QRectF(32, 82, pw - 64, 48), Qt.AlignmentFlag.AlignLeft,
               (f"Pilot: {pilot_name}  •  Map: {mode_lbl}  •  Weather: {(context or {}).get('weather', 'clear')}\n"
                f"Exported: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  •  Blackbox Samples: {len(records or [])}")
               if en else
               (f"Phi công: {pilot_name}  •  Bản đồ: {mode_lbl}  •  Thời tiết: {(context or {}).get('weather', 'clear')}\n"
                f"Ngày xuất: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}  •  Số mẫu Hộp đen: {len(records or [])}"))

    # Section 1: UAV Configuration
    y = 180
    p.setPen(QColor("#0f172a"))
    p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
    p.drawText(20, y, "1. UAV Hardware Configuration" if en else "1. Cấu hình phần cứng UAV")
    y += 18
    build = (context or {}).get("build", {})
    p.setFont(QFont("Segoe UI", 9))
    part_rows = (("frame", "Airframe"), ("motor", "Motor / ESC"), ("prop", "Propeller"), ("battery", "LiPo Battery"), ("payload", "Payload")) if en else (("frame", "Khung"), ("motor", "Động cơ/ESC"), ("prop", "Cánh quạt"), ("battery", "Pin LiPo"), ("payload", "Tải nhiệm vụ"))
    for k, lbl in part_rows:
        p.fillRect(QRectF(20, y, pw - 40, 34), QColor("#f1f5f9") if (y // 34) % 2 == 0 else QColor("#ffffff"))
        p.setPen(QColor("#475569"))
        p.drawText(QRectF(30, y, 220, 34), Qt.AlignmentFlag.AlignVCenter, lbl)
        p.setPen(QColor("#0f172a"))
        p.drawText(QRectF(250, y, pw - 280, 34), Qt.AlignmentFlag.AlignVCenter, part_display(lang, str(build.get(k, "—"))))
        y += 34

    # Section 2: KPI Summary Cards
    y += 30
    p.setPen(QColor("#0f172a"))
    p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
    p.drawText(20, y, "2. Performance & Altitude PID Metrics" if en else "2. Chỉ số hiệu suất & đáp ứng bước PID")
    y += 20
    pm = (metrics or {}).get("pid_metrics", {})
    cards = [
        ("Flight Time" if en else "Thời gian bay", f"{metrics.get('duration_s', 0)} s"),
        ("Distance" if en else "Quãng đường", f"{metrics.get('distance_km', 0)} km"),
        ("Efficiency" if en else "Hiệu suất", f"{energy_label(metrics)}"),
        ("Min Voltage" if en else "Áp thấp nhất", f"{metrics.get('min_v_cell', 0)} V/c"),
        (("PID Seg RMSE" if pm.get("rmse_m") is not None else "Alt RMSE") if en else ("RMSE đoạn PID" if pm.get("rmse_m") is not None else "RMSE độ cao"),
         f"{pm.get('rmse_m', metrics.get('rmse_m', '—'))} m"),
        ("Rise / OV", f"{pm.get('rise_time_s', '—')}s / {pm.get('overshoot_pct', '—')}%"),
    ]
    cw = (pw - 40 - 20) / 3.0
    for i, (lbl, val) in enumerate(cards):
        col_i, row_i = i % 3, i // 3
        rx = 20 + col_i * (cw + 10)
        ry = y + row_i * 76
        p.fillRect(QRectF(rx, ry, cw, 64), QColor("#ecfeff"))
        p.setPen(QPen(QColor("#0d9488"), 1.2))
        p.drawRect(QRectF(rx, ry, cw, 64))
        p.setPen(QColor("#475569"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(rx + 10, ry + 6, cw - 20, 20), Qt.AlignmentFlag.AlignLeft, lbl)
        p.setPen(QColor("#0f172a"))
        p.setFont(QFont("Consolas", 13, QFont.Weight.Bold))
        p.drawText(QRectF(rx + 10, ry + 26, cw - 20, 32), Qt.AlignmentFlag.AlignLeft, val)
    y += 174

    # Section 3: Vector Altitude vs Target Plot
    p.setPen(QColor("#0f172a"))
    p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
    p.drawText(20, y, "3. Altitude vs Time" if en else "3. Độ cao theo thời gian")
    y += 18
    chart_r = QRectF(20, y, pw - 40, 290)
    p.fillRect(chart_r, QColor("#f8fafc"))
    p.setPen(QPen(QColor("#cbd5e1"), 1.2))
    p.drawRect(chart_r)
    if records and len(records) >= 2:
        t_max = max(1.0, records[-1]["time_s"])
        z_max = max(10.0, max(max(r["alt_m"], r["target_alt_m"]) for r in records) * 1.15)
        pl, pt, pr, pb = chart_r.left() + 56, chart_r.top() + 22, chart_r.right() - 18, chart_r.bottom() - 32
        aw, ah = pr - pl, pb - pt
        p.setPen(QPen(QColor("#e2e8f0"), 1.0))
        for gi in range(5):
            gy = pt + ah * (gi / 4.0)
            p.drawLine(int(pl), int(gy), int(pr), int(gy))
            p.setPen(QColor("#64748b"))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QRectF(chart_r.left() + 4, gy - 8, 46, 16), Qt.AlignmentFlag.AlignRight, f"{z_max * (1 - gi / 4.0):.0f}m")
            p.setPen(QPen(QColor("#e2e8f0"), 1.0))
        for x,col,label,style in ((pw-514,"#0d9488","Actual" if en else "Thực tế",Qt.PenStyle.SolidLine),
                                   (pw-296,"#d97706","Target" if en else "Mục tiêu",Qt.PenStyle.DashLine)):
            p.setPen(QPen(QColor(col),3,style))
            p.drawLine(int(x),int(y-28),int(x+50),int(y-28))
            p.setFont(QFont("Segoe UI",9))
            p.setPen(QColor("#334155"))
            p.drawText(int(x+60),int(y-21),label)
        p.setFont(QFont("Consolas",8))
        for i in range(5):
            left=min(pr-80,pl+i*aw/4-40)
            p.drawText(QRectF(left,pb+3,80,26),Qt.AlignmentFlag.AlignCenter,f"{t_max*i/4:.1f}s")
        # Decimate long traces for crisp, compact vector PDF output
        stride = max(1, len(records) // 1200)
        pts = records[::stride]
        if pts[-1] is not records[-1]:
            pts = pts + [records[-1]]
        # Target dashed
        p.setPen(QPen(QColor("#d97706"), 1.6, Qt.PenStyle.DashLine))
        for a, b in zip(pts, pts[1:]):
            p.drawLine(
                int(pl + a["time_s"] / t_max * aw), int(pb - a["target_alt_m"] / z_max * ah),
                int(pl + b["time_s"] / t_max * aw), int(pb - b["target_alt_m"] / z_max * ah),
            )
        # Actual solid
        p.setPen(QPen(QColor("#0d9488"), 2.4))
        for a, b in zip(pts, pts[1:]):
            p.drawLine(
                int(pl + a["time_s"] / t_max * aw), int(pb - a["alt_m"] / z_max * ah),
                int(pl + b["time_s"] / t_max * aw), int(pb - b["alt_m"] / z_max * ah),
            )
    else:
        p.setPen(QColor("#64748b"))
        p.drawText(chart_r, Qt.AlignmentFlag.AlignCenter,
                   "Not enough flight samples to plot altitude." if en else "Chưa đủ dữ liệu bay để vẽ đồ thị.")
    y += 318

    # Section 4: Voltage & Motor Thrust snapshot
    p.setPen(QColor("#0f172a"))
    p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
    p.drawText(20, y, "4. Mean Per-Motor Thrust (N)" if en else "4. Lực đẩy trung bình các động cơ (N)")
    y += 18
    mr = QRectF(20, y, pw - 40, 140)
    p.fillRect(mr, QColor("#f8fafc"))
    p.setPen(QPen(QColor("#cbd5e1"), 1.2))
    p.drawRect(mr)
    sums, cnt = [], 0
    for r in (records or []):
        try:
            fs = json.loads(r.get("motor_forces_n", "[]") or "[]")
        except Exception:
            fs = []
        if fs:
            if not sums:
                sums = [0.0] * len(fs)
            if len(fs) == len(sums):
                for i, fv in enumerate(fs):
                    sums[i] += float(fv)
                cnt += 1
    if sums and cnt > 0:
        avgs = [v / cnt for v in sums]
        mx_f = max(5.0, max(avgs) * 1.2)
        bw = min(90.0, (mr.width() - 60 - (len(avgs) - 1) * 18) / len(avgs))
        start_x = mr.left() + 30
        for i, fv in enumerate(avgs):
            bh = (fv / mx_f) * 86.0
            bx = start_x + i * (bw + 18)
            p.fillRect(QRectF(bx, mr.bottom() - 28 - bh, bw, bh), QColor("#0284c7" if i % 2 == 0 else "#0d9488"))
            p.setPen(QColor("#0f172a"))
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            p.drawText(QRectF(bx, mr.bottom() - 26, bw, 18), Qt.AlignmentFlag.AlignCenter, f"M{i+1}: {fv:.1f}N")
    else:
        p.setPen(QColor("#64748b"))
        p.drawText(mr, Qt.AlignmentFlag.AlignCenter, "No motor thrust data recorded." if en else "Chưa có dữ liệu lực đẩy motor.")
    y += 168

    # Section 5: Advice & Conclusion
    p.setPen(QColor("#0f172a"))
    p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
    p.drawText(20, y, "5. Technical Notes & Recommendations" if en else "5. Nhận xét & Đề xuất kỹ thuật")
    y += 22
    p.setFont(QFont("Segoe UI", 9))
    for adv in (metrics or {}).get("advice", ["Không có nhận xét."])[:8]:
        p.setPen(QColor("#1e293b"))
        p.drawText(QRectF(28, y, pw - 56, 40), Qt.TextFlag.TextWordWrap, f"• {log_display(lang, adv)}")
        y += 34

    p.setPen(QColor("#94a3b8"))
    p.setFont(QFont("Segoe UI", 8))
    p.drawText(QRectF(20, ph - 28, pw - 40, 22), Qt.AlignmentFlag.AlignCenter,
               "Generated by CODE UAV TO PASS (100% Pure Python • PyQt6 QPdfWriter)" if en
               else "Xuất tự động bởi CODE UAV TO PASS (100% Pure Python • PyQt6 QPdfWriter)")
    if not p.end():
        raise OSError("Failed to finalize PDF." if en else "Không hoàn tất được PDF.")
    return out_path
