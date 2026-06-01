"""
Smart Traffic Light Monitor — Flask Backend
Giao tiếp: MQTT (paho-mqtt) | Real-time: Flask-SocketIO | AI: YOLOv11
"""

import os
import json
import base64
import threading
import time
from datetime import datetime
from pathlib import Path

# Đường dẫn tuyệt đối tới thư mục chứa app.py (fix TemplateNotFound)
BASE_DIR = Path(__file__).resolve().parent

import cv2
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO
import paho.mqtt.client as mqtt

# ─── Try importing YOLO (graceful fallback if not installed) ──────────────────
try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False
    print("[WARN] ultralytics not installed. AI detection will be simulated.")

# ══════════════════════════════════════════════════════════════════════════════
# CONFIGURATION  —  chỉnh sửa tại đây
# ══════════════════════════════════════════════════════════════════════════════
MAC_ADDRESS         = os.getenv("DEVICE_MAC", "cc:7b:5c:bc:6c:28")
MQTT_BROKER         = os.getenv("MQTT_BROKER", "broker.emqx.io")
MQTT_PORT           = int(os.getenv("MQTT_PORT", 1883))
MQTT_USER           = os.getenv("MQTT_USER", "")
MQTT_PASS           = os.getenv("MQTT_PASS", "")
CAMERA_INDEX        = int(os.getenv("CAMERA_INDEX", 0)) # External Webcam should have Index from 1.
VEHICLE_THRESHOLD   = 18          # số xe tối đa để coi là "vắng"
YOLO_MODEL_PATH     = "best.pt"  # model weights

# MQTT Topics
TOPIC_CONTROL = f"/{MAC_ADDRESS}/smart_traffic/"
TOPIC_CAMERA  = f"/{MAC_ADDRESS}/camera/"
TOPIC_UPDATE  = f"/{MAC_ADDRESS}/update_data/"

# Auto-mode timing constants (giây)
TIMING_SPARSE = {"green": 13, "red": 15}  # góc vắng
TIMING_DENSE  = {"green": 28, "red": 30}  # góc đông

# ══════════════════════════════════════════════════════════════════════════════
# APP INIT
# ══════════════════════════════════════════════════════════════════════════════
# Cấu trúc phẳng: index.html, style.css, script.js cùng thư mục với app.py
app = Flask(__name__,
            template_folder=str(BASE_DIR),  # index.html nằm cùng chỗ app.py
            static_folder=str(BASE_DIR),    # style.css, script.js cùng chỗ
            static_url_path=""              # phục vụ tại /style.css, /script.js
            )
app.config["SECRET_KEY"] = "smart_traffic_secret"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# ─── Global state ─────────────────────────────────────────────────────────────
current_mode = "manual"           # "manual" | "auto"
detection_results: dict = {}      # {corner_id: density (0|1)}
corner_data: dict = {             # per-corner data cache
    i: {"image": None, "timestamp": None, "count": 0, "density": 0}
    for i in range(1, 5)
}

# ─── YOLO model (loaded lazily in auto mode) ──────────────────────────────────
yolo_model = None
yolo_lock  = threading.Lock()

def get_model():
    global yolo_model
    if not YOLO_AVAILABLE:
        return None
    with yolo_lock:
        if yolo_model is None:
            print("[INFO] Loading YOLOv11 model …")
            yolo_model = YOLO(YOLO_MODEL_PATH)
            print("[INFO] YOLOv11 model loaded.")
    return yolo_model

# ─── Camera ───────────────────────────────────────────────────────────────────
_cap_lock = threading.Lock()
_cap = None

def get_cap():
    global _cap
    if _cap is None or not _cap.isOpened():
        _cap = cv2.VideoCapture(CAMERA_INDEX)
    return _cap


def detect_vehicles(corner_id: int) -> tuple:
    """
    Chụp ảnh từ webcam, chạy YOLO, trả về:
        count (int), density (0|1), img_b64 (str), timestamp (str)
    """
    with _cap_lock:
        cap = get_cap()
        if not cap.isOpened():
            return 0, 0, None, datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        ret, frame = cap.read()

    if not ret:
        return 0, 0, None, datetime.now().strftime("%d/%m/%Y %H:%M:%S")

    timestamp = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    model = get_model()

    if model is not None:
        results = model(frame, verbose=False)
        # Đếm tất cả bounding box (mọi class đều tính là phương tiện)
        count = sum(len(r.boxes) for r in results)

        # # Option 1: Automatically Drawing.
        # # This method will automatically drawing bounding boxes and Annotating Class name to the object.
        # # If user wants a specific drawing, this part should be replaced by manual drawing.
        # annotated = results[0].plot() 

        # Option 2: Manual Bounding Box Drawing.
        # Copy frame for drawing
        annotated = frame.copy()
        count = 0
        for r in results:
            boxes = r.boxes
            count += len(boxes)

            for box in boxes:
                # Get coordinates
                x1, y1, x2, y2 = map(int, box.xyxy[0])

                # Draw rectangle only
                cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)
    else:
        # Simulation fallback
        import random
        count = random.randint(0, 20)
        annotated = frame

    density = 1 if count > VEHICLE_THRESHOLD else 0

    # Encode ảnh sang base64
    _, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])
    img_b64 = base64.b64encode(buf).decode("utf-8")

    return count, density, img_b64, timestamp


# ══════════════════════════════════════════════════════════════════════════════
# MQTT
# ══════════════════════════════════════════════════════════════════════════════
mqtt_client = mqtt.Client(client_id="smart_traffic_backend",
                          callback_api_version=mqtt.CallbackAPIVersion.VERSION2)

def mqtt_on_connect(client, userdata, flags, reason_code, properties=None):
    if reason_code == 0:
        print(f"[MQTT] Connected to {MQTT_BROKER}:{MQTT_PORT}")
        client.subscribe(TOPIC_UPDATE)
        client.subscribe(TOPIC_CAMERA)
        socketio.emit("mqtt_status", {"connected": True})
    else:
        print(f"[MQTT] Connection failed, reason={reason_code}")
        socketio.emit("mqtt_status", {"connected": False})


def mqtt_on_disconnect(client, userdata, flags, reason_code, properties=None):
    print(f"[MQTT] Disconnected reason={reason_code}")
    socketio.emit("mqtt_status", {"connected": False})


def mqtt_on_message(client, userdata, msg):
    topic   = msg.topic
    raw     = msg.payload.decode("utf-8", errors="ignore")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print(f"[MQTT] Bad JSON on {topic}: {raw}")
        return

    # ── /mac/update_data/ ─────────────────────────────────────────────────────
    if topic == TOPIC_UPDATE:
        socketio.emit("update_data", data)

    # ── /mac/camera/ ──────────────────────────────────────────────────────────
    elif topic == TOPIC_CAMERA:
        if data.get("type") == "request":
            position = int(data.get("position", 1))
            threading.Thread(target=_handle_camera_request,
                             args=(position,), daemon=True).start()


def _handle_camera_request(position: int):
    """Chụp ảnh, detect, gửi kết quả lên frontend và phản hồi ESP32."""
    count, density, img_b64, timestamp = detect_vehicles(position)

    corner_data[position] = {
        "image":     img_b64,
        "timestamp": timestamp,
        "count":     count,
        "density":   density,
    }

    # Phản hồi ESP32
    response = {"position": position, "type": "response"}
    mqtt_client.publish(TOPIC_CAMERA, json.dumps(response))

    # Gửi lên frontend
    socketio.emit("camera_update", {
        "corner":    position,
        "image":     img_b64,
        "timestamp": timestamp,
        "count":     count,
        "density":   density,
    })

    # Auto mode: tích lũy kết quả, khi đủ 4 góc thì cập nhật timing
    if current_mode == "auto":
        detection_results[position] = density
        if len(detection_results) >= 4:
            _push_auto_timings()


def _push_auto_timings():
    """Gửi thời gian đếm ngược tự động dựa trên kết quả AI cho cả 4 góc."""
    global detection_results
    snapshot = dict(detection_results)
    detection_results = {}

    for corner_id, density in snapshot.items():
        timing = TIMING_DENSE if density == 1 else TIMING_SPARSE
        payload = {
            "corner_config": corner_id,
            "green_count":   timing["green"],
            "red_count":     timing["red"],
            "type":          "request",
        }
        mqtt_client.publish(TOPIC_CONTROL, json.dumps(payload))
        print(f"[AUTO] Corner {corner_id} → density={'đông' if density else 'vắng'} "
              f"| green={timing['green']}s red={timing['red']}s")

    socketio.emit("auto_timing_sent", snapshot)


def _connect_mqtt():
    if MQTT_USER:
        mqtt_client.username_pw_set(MQTT_USER, MQTT_PASS)
    mqtt_client.on_connect    = mqtt_on_connect
    mqtt_client.on_disconnect = mqtt_on_disconnect
    mqtt_client.on_message    = mqtt_on_message
    try:
        mqtt_client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
        mqtt_client.loop_start()
    except Exception as e:
        print(f"[MQTT] Could not connect: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# FLASK ROUTES
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/")
def index():
    return render_template("index.html",
                           mac=MAC_ADDRESS,
                           broker=MQTT_BROKER)


@app.route("/api/button", methods=["POST"])
def api_button():
    """Gửi lệnh nút nhấn xuống ESP32."""
    data   = request.get_json(force=True)
    button = int(data.get("button", 0))
    payload = {"button": button, "type": "request"}
    mqtt_client.publish(TOPIC_CONTROL, json.dumps(payload))
    return jsonify({"ok": True, "button": button})


@app.route("/api/corner_config", methods=["POST"])
def api_corner_config():
    """Gửi cấu hình thời gian đếm ngược cho 1 góc đường."""
    data   = request.get_json(force=True)
    corner = int(data.get("corner", 1))
    green  = int(data.get("green", 13))
    red    = int(data.get("red", 15))
    payload = {
        "corner_config": corner,
        "green_count":   green,
        "red_count":     red,
        "type":          "request",
    }
    mqtt_client.publish(TOPIC_CONTROL, json.dumps(payload))
    return jsonify({"ok": True, "corner": corner, "green": green, "red": red})


@app.route("/api/mode", methods=["POST"])
def api_mode():
    """Chuyển chế độ Manual / Auto."""
    global current_mode, detection_results
    data = request.get_json(force=True)
    current_mode = data.get("mode", "manual")
    if current_mode == "auto":
        detection_results = {}    # reset để thu thập mới
        # Preload model ngay khi chuyển sang Auto
        threading.Thread(target=get_model, daemon=True).start()
    print(f"[MODE] Switched to {current_mode.upper()}")
    return jsonify({"ok": True, "mode": current_mode})


@app.route("/api/status")
def api_status():
    """Kiểm tra trạng thái hệ thống (MQTT, camera, AI)."""
    cap = get_cap()
    return jsonify({
        "mqtt_broker":    MQTT_BROKER,
        "mqtt_connected": mqtt_client.is_connected(),
        "camera_ok":      cap.isOpened() if cap else False,
        "yolo_available": YOLO_AVAILABLE,
        "mode":           current_mode,
        "mac":            MAC_ADDRESS,
    })


# ══════════════════════════════════════════════════════════════════════════════
# SOCKETIO EVENTS
# ══════════════════════════════════════════════════════════════════════════════
@socketio.on("connect")
def on_ws_connect():
    # Gửi corner data cache khi client mới kết nối
    for cid, cdata in corner_data.items():
        if cdata["image"]:
            socketio.emit("camera_update", {"corner": cid, **cdata})

    socketio.emit("mqtt_status", {"connected": mqtt_client.is_connected()})
    socketio.emit("mode_change", {"mode": current_mode})


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    _connect_mqtt()
    print(f"[INFO] Starting Smart Traffic server on http://0.0.0.0:5000")
    print(f"[INFO] MQTT Broker : {MQTT_BROKER}:{MQTT_PORT}")
    print(f"[INFO] Device MAC  : {MAC_ADDRESS}")
    print(f"[INFO] YOLO model  : {'available' if YOLO_AVAILABLE else 'NOT installed (simulated)'}")
    socketio.run(app, host="0.0.0.0", port=5000, debug=False, use_reloader=False)
