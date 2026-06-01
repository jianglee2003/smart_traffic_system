# 🚦 Smart Traffic Monitor

Hệ thống giám sát đèn giao thông thông minh theo thời gian thực.
**Stack:** Flask + Flask-SocketIO | MQTT (paho-mqtt) | YOLOv11 | HTML/CSS/JS

---

## Cấu trúc thư mục

```
smart_traffic/
├── app.py                  # Backend chính (Flask + MQTT + AI)
├── requirements.txt
├── templates/
│   └── index.html          # Giao diện Web
└── static/
    ├── style.css           # Stylesheet (dark/light theme)
    └── script.js           # Frontend logic + SocketIO
```

---

## Cài đặt

### 1. Tạo môi trường ảo (khuyến nghị)
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate
```

### 2. Cài dependencies
```bash
pip install -r requirements.txt
```

> **Lưu ý:** Lần đầu chạy `ultralytics` sẽ tự tải `yolo11n.pt` (~6 MB).
> Nếu không cần AI thực, hệ thống sẽ dùng **simulation** (random count).

---

## Cấu hình

Chỉnh sửa các biến môi trường trước khi chạy (hoặc sửa trực tiếp trong `app.py`):

| Biến              | Mô tả                              | Mặc định              |
|-------------------|------------------------------------|-----------------------|
| `DEVICE_MAC`      | Địa chỉ MAC của ESP32              | `AA:BB:CC:DD:EE:FF`   |
| `MQTT_BROKER`     | Địa chỉ MQTT broker                | `localhost`           |
| `MQTT_PORT`       | Port MQTT                          | `1883`                |
| `MQTT_USER`       | Username MQTT (nếu có)             | _(rỗng)_              |
| `MQTT_PASS`       | Password MQTT (nếu có)             | _(rỗng)_              |
| `CAMERA_INDEX`    | Index webcam (0, 1, 2, ...)        | `0`                   |

**Ví dụ Linux/Mac:**
```bash
export DEVICE_MAC="AA:BB:CC:DD:EE:FF"
export MQTT_BROKER="192.168.1.100"
export CAMERA_INDEX=0
python app.py
```

**Ví dụ Windows (PowerShell):**
```powershell
$env:DEVICE_MAC="AA:BB:CC:DD:EE:FF"
$env:MQTT_BROKER="192.168.1.100"
python app.py
```

---

## Chạy ứng dụng

```bash
python app.py
```

Mở trình duyệt: **http://localhost:5000**

---

## MQTT Topics

| Topic                    | Hướng          | Mô tả                                     |
|--------------------------|----------------|-------------------------------------------|
| `/mac/smart_traffic/`    | Web → ESP32    | Nút nhấn & cấu hình thời gian đèn        |
| `/mac/camera/`           | Hai chiều      | Điều phối chụp ảnh từng góc đường        |
| `/mac/update_data/`      | ESP32 → Web    | Trạng thái đèn, đếm ngược, công suất     |

---

## Tính năng giao diện

| Tính năng                    | Manual | Auto |
|------------------------------|--------|------|
| Xem đèn giao thông thực thời | ✅     | ✅   |
| Xem ảnh camera từng góc      | ✅     | ✅   |
| Cài thời gian đếm ngược      | ✅     | 🔒   |
| Ưu tiên làn đường            | ✅     | 🔒   |
| Người đi bộ xin qua          | ✅     | 🔒   |
| Đèn vàng ban đêm             | ✅     | 🔒   |
| AI nhận diện mật độ          | ❌     | ✅   |
| Tự động điều chỉnh thời gian | ❌     | ✅   |

---

## AI — YOLOv11

- **Model:** `yolo11n.pt` (nano, ~6 MB, nhanh nhất)
- **Ngưỡng:** > 10 phương tiện → "Đông"; ≤ 10 → "Vắng"
- **Thời gian đông:** Xanh 28s | Vàng 2s (cố định) | Đỏ 30s
- **Thời gian vắng:** Xanh 13s | Vàng 2s (cố định) | Đỏ 15s
- Lệnh cập nhật chỉ gửi khi **đủ 4 góc** đã được nhận diện.

---

## Demo mode (không cần phần cứng)

Nhấn **Ctrl+D** trên giao diện Web để bật chế độ mô phỏng đèn giao thông.

---

## Keyboard shortcuts

| Phím    | Hành động          |
|---------|--------------------|
| Ctrl+D  | Bật Demo mode      |
| Ctrl+T  | Đổi theme sáng/tối |
