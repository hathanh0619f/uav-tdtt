# CODE UAV TO PASS — Python UAV / Drone Engineering & Flight Control Studio

Ứng dụng thiết kế, mô phỏng vật lý và điều khiển UAV/Drone 3D viết **100% bằng Python thuần** (`PyQt6`, `OpenGL / GLSL 1.20`, `NumPy`, `QPainter`, `QtMultimedia`, `ctypes` XInput, `socket/struct`), hoạt động hoàn toàn **Offline** và hỗ trợ **song ngữ Tiếng Việt / English**.

---

## Tính năng nổi bật

- **Luồng học tập 6 bước (`CHIẾN DỊCH`):** Chọn Nhiệm vụ → Chọn Địa hình/Map → Chọn Thời tiết → Xưởng lắp ráp 3D → Buồng lái Bay 3D → Hộp đen & Báo cáo.
- **Bay thử nghiệm (`Test Range`):** Bãi thử phẳng lưới `10 m`, gió `0.0 m/s`, không giới hạn thời gian để kiểm thử cấu hình UAV và tinh chỉnh PID.
- **5 nhiệm vụ chuẩn + Trình tạo nhiệm vụ riêng (`MissionBuilder`):** Đua Drone FPV (bật đường đua trên mọi bản đồ), Trinh sát & Cứu nạn (SAR), Tiếp tế Y tế, Chữa cháy Rừng Đa điểm, Tuần tra VTOL 4K và tạo nhiệm vụ tùy chỉnh (`custom_missions.json`).
- **6 bản đồ 3D có va chạm vật lý:** Hẻm Đá Đỏ, Thung Lũng Thông Xanh, Cao Nguyên Dung Nham, Vịnh Biển & Đảo Gió, Đô Thị Kiểm Tra (`AABB`), Điện Mặt Trời (`AABB`).
- **4 chế độ thời tiết vật lý:** Thời tiết đẹp, Gió mạnh, Mưa bão (`downdraft`), Lốc xoáy 3D (tách biệt khỏi 3 bầu trời Hoàng hôn / Bình minh / Đêm đom đóm).
- **Xưởng lắp ráp 3D (Hangar):** 6 loại khung (`Quad-450`, `Hexa-680`, `Octo-900`, `FPV 5"`, `Cinewhoop 3.5"`, `VTOL 4+1`), 5 chốt kiểm định kỹ thuật (`KV×D`, `TWR`, dòng xả pin/ESC, công suất $P \propto m^{1.5}$, dự phòng `N-1`), chế độ `Tách tầng 3D`, `Vector & CoG` và `So sánh UAV`.
- **Lõi vật lý `100 Hz` & Cảm biến:** Sụt áp BLDC có tải, động lực học ngang giới hạn lực, hiệu ứng mặt đất (Ground Effect), lực nâng cánh VTOL, va chạm bật ngược theo pháp tuyến, mô phỏng nhiễu `IMU/Baro/GPS/Mag` + bộ lọc bù 2 trạng thái (`Complementary Filter`).
- **Phòng thực hành (`[F7]`):** Lập trình kịch bản bay Python trên AST sandbox (hỗ trợ `goto(x, y, z)` và biểu thức vòng lặp), thử nghiệm PID độ cao (`±5%`), bản đồ 2D lập kế hoạch đường đi **Grid A*** né `NFZ` & `AABB`.
- **Hộp đen (Blackbox) & Báo cáo:** Ghi CSV **24 cột** + metadata JSON (giới hạn RAM với giảm mẫu thích ứng `2×`), phát lại quỹ đạo 3D, so sánh 2 chuyến bay, xuất báo cáo **PDF vector A4 / Markdown** song ngữ và script phân tích MATLAB (`matlab_tools/analyze_blackbox.m`).
- **Cầu nối SITL / MAVLink v1 & v2 (UDP):** Phát/nhận hai chiều gói nhị phân MAVLink v1 (`0xFE`) & v2 (`0xFD`) và JSON (xem mẫu tại `examples/python_sitl_client.py`).

---

## Cài đặt & Chạy ứng dụng

### Yêu cầu môi trường
- Python `3.10+` (Windows khuyến nghị)
- Thư viện: `PyQt6`, `numpy` (khai báo trong `requirements.txt`)

### Cách nhanh trên Windows
1. Chạy `Cai_dat_UAV.bat` lần đầu để cài thư viện.
2. Nhấp đúp `Chay_App_UAV.bat` để mở ứng dụng.

### Chạy bằng dòng lệnh (PowerShell / Terminal)
```powershell
pip install -r requirements.txt
python main_app.py
```

---

## Phím điều khiển nhanh trong Buồng lái

| Phím | Chức năng |
|---|---|
| `T` | Cất cánh (Arm & Takeoff) |
| `W / A / S / D` hoặc `↑ / ← / ↓ / →` | Bay tiến / trái / lùi / phải |
| `Space` / `Shift` (hoặc `PageUp` / `PageDown`) | Tăng / giảm độ cao |
| `Q` / `E` hoặc kéo chuột | Xoay mũi UAV (Yaw) |
| `B` / `F` | Turbo Boost / Thực thi tải nhiệm vụ |
| `G` / `H` / `L` / `M` | Bay `AUTO` / Về nhà `RTL` / Hạ cánh / Đổi `POS_HOLD`–`STABILIZE` |
| `1` – `5` | Đổi 5 góc nhìn (`Chase`, `Orbit`, `FPV`, `Gimbal`, `Tower`) |
| `F7` / `F11` / `Esc` | Phòng thực hành / Toàn màn hình / Cài đặt & Tạm dừng |

*(Hỗ trợ thêm tay cầm chơi game XInput Mode 2/1 trên Windows.)*

---

## Chạy bộ kiểm thử tự động (57 unit tests)

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m unittest -v test_sitl test_studio test_flight
```
