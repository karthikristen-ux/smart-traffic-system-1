from flask import Flask, jsonify, send_file, Response
import threading
import time
import os
import cv2

from camera       import start_cameras, get_frame, get_annotated_frame, \
                          set_annotated_frame, stop_cameras, is_camera_ok
from detector     import detect, detect_with_emergency_ocr
from ocr          import extract_plate_from_crop, extract_plates_from_detections, \
                          detect_emergency_text
from signal_logic import update, get_status, set_manual_override, clear_manual_override
from communicator import send_signal_state, set_all_red, is_connected as esp32_connected, \
                          get_last_error, check_connection
from database     import init_db, log_plate, log_event, log_signal, \
                          get_recent_plates, get_recent_events, get_stats, search_plate

# ── Flask App ──
app = Flask(__name__)

# ── Road Names ──
ROAD_NAMES = ["North", "East", "South", "West"]
SIGNAL_IDS = ["SIGNAL_1", "SIGNAL_2", "SIGNAL_3", "SIGNAL_4"]

# ── Global State ──
running     = True
last_plates = set()      # avoid logging same plate twice in short time
_comm_error_count = 0    # track consecutive ESP32 failures
_comm_log_interval = 30  # only log ESP32 errors every N cycles


# ──────────────────────────────────────────
# VIDEO STREAM GENERATOR
# ──────────────────────────────────────────
def _generate_video_feed(cam_id=0):
    """
    Generator that yields MJPEG frames for Flask streaming.
    Shows annotated frame if available, otherwise raw frame.
    """
    while running:
        frame = get_annotated_frame(cam_id)
        if frame is None:
            frame = get_frame(cam_id)

        if frame is not None:
            # Add camera status overlay
            status_text = f"Road: {ROAD_NAMES[cam_id]}"
            cv2.putText(frame, status_text, (10, frame.shape[0] - 15),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

            # Encode as JPEG
            ret, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ret:
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' +
                       buffer.tobytes() + b'\r\n')
        else:
            # No frame — send a small black placeholder
            black = b'\xff\xd8\xff\xe0' + b'\x00' * 100  # minimal
            time.sleep(0.5)

        time.sleep(0.05)  # ~20 FPS for stream


# ──────────────────────────────────────────
# MAIN PROCESSING LOOP
# ──────────────────────────────────────────
def processing_loop():
    """
    Main loop — runs in background thread.
    Every cycle:
      1. Grab frames from all 4 roads (simulated from 1 camera)
      2. Run YOLO detection → vehicle count + emergency detection
      3. Run OCR on vehicle crops → plate recognition
      4. Update signal logic
      5. Send to ESP32 (gracefully handles disconnection)
      6. Log to database
    """
    global running, last_plates, _comm_error_count

    print("[APP] Processing loop started.")

    # Give camera time to warm up
    time.sleep(2)

    cycle_count = 0

    while running:
        counts      = [0, 0, 0, 0]
        amb_flags   = [False, False, False, False]
        emrg_types  = ["", "", "", ""]

        for i in range(4):
            frame = get_frame(i)
            if frame is None:
                continue

            # ── YOLO detection with emergency vehicle check ──
            count, emergency, annotated, boxes, etype = detect_with_emergency_ocr(
                frame, ocr_func=detect_emergency_text
            )

            counts[i]     = count
            amb_flags[i]  = emergency
            emrg_types[i] = etype

            # Store annotated frame for video stream
            if annotated is not None:
                set_annotated_frame(i, annotated)

            # Log emergency event
            if emergency:
                log_event(etype or "ambulance", ROAD_NAMES[i], count, "")
                print(f"[APP] 🚨 Emergency ({etype}) on {ROAD_NAMES[i]}!")

            # Congestion check
            if count >= 10:
                log_event("congestion", ROAD_NAMES[i], count,
                          ROAD_NAMES[(i + 1) % 4])

            # ── OCR — read plates from vehicle crops ──
            if boxes:
                for box in boxes:
                    plate = extract_plate_from_crop(frame, box)
                    if plate and plate not in last_plates:
                        from signal_logic import get_signal_state
                        state = get_signal_state()
                        sig_state = state[i] if i < len(state) else "unknown"
                        log_plate(plate, ROAD_NAMES[i], SIGNAL_IDS[i], sig_state)
                        last_plates.add(plate)
                        # Clear from cache after 30 seconds
                        threading.Timer(30, lambda p=plate: last_plates.discard(p)).start()

        # ── Update signal logic ──
        states = update(counts, amb_flags, emrg_types)

        # ── Log signal states (every 5 cycles to reduce DB writes) ──
        if cycle_count % 5 == 0:
            for i in range(4):
                log_signal(ROAD_NAMES[i], states[i], 0, counts[i])

        # ── Send to ESP32 (graceful) ──
        success = send_signal_state(states)
        if not success:
            _comm_error_count += 1
            if _comm_error_count % _comm_log_interval == 1:
                print(f"[APP] ⚠ ESP32 unreachable (errors: {_comm_error_count}). "
                      f"System continues without hardware.")
        else:
            if _comm_error_count > 0:
                print(f"[APP] ✓ ESP32 reconnected after {_comm_error_count} failures.")
            _comm_error_count = 0

        cycle_count += 1
        time.sleep(1)  # process every 1 second


# ──────────────────────────────────────────
# FLASK REST API ENDPOINTS
# ──────────────────────────────────────────

@app.route("/")
def index():
    """Serves the dashboard HTML file."""
    dash_path = os.path.join(os.path.dirname(__file__), "dashboard.html")
    if os.path.exists(dash_path):
        return send_file(dash_path)
    return "<h2>Dashboard not found. Place dashboard.html in the project folder.</h2>"


@app.route("/video_feed")
@app.route("/video_feed/<int:cam_id>")
def video_feed(cam_id=0):
    """MJPEG video stream of the annotated camera feed."""
    cam_id = max(0, min(cam_id, 3))
    return Response(
        _generate_video_feed(cam_id),
        mimetype='multipart/x-mixed-replace; boundary=frame'
    )


@app.route("/api/status")
def api_status():
    """Returns current system status."""
    status = get_status()
    stats  = get_stats()
    status.update(stats)
    status["camera_ok"] = is_camera_ok()
    status["esp32_connected"] = esp32_connected()
    status["esp32_error"] = get_last_error()
    return jsonify(status)


@app.route("/api/plates")
def api_plates():
    """Returns recent plate logs."""
    return jsonify(get_recent_plates(20))


@app.route("/api/events")
def api_events():
    """Returns recent event logs."""
    return jsonify(get_recent_events(10))


@app.route("/api/search/<plate>")
def api_search(plate):
    """Searches for a plate journey."""
    results = search_plate(plate.upper())
    return jsonify(results)


@app.route("/api/override/<int:road>")
def api_override(road):
    """Manually sets a road to green."""
    if 0 <= road <= 3:
        set_manual_override(road)
        return jsonify({"status": "ok", "road": ROAD_NAMES[road]})
    return jsonify({"status": "error", "message": "Invalid road index"}), 400


@app.route("/api/auto")
def api_auto():
    """Clears manual override and resumes auto mode."""
    clear_manual_override()
    return jsonify({"status": "ok", "mode": "auto"})


@app.route("/api/allred")
def api_allred():
    """Emergency all-red button."""
    from signal_logic import set_all_red_override
    set_all_red_override()
    return jsonify({"status": "ok", "message": "All signals set to RED"})


@app.route("/api/stats")
def api_stats():
    """Returns system statistics."""
    return jsonify(get_stats())


# ──────────────────────────────────────────
# STARTUP
# ──────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 56)
    print("  SMART TRAFFIC SYSTEM — Starting Up")
    print("=" * 56)

    # Initialize database
    print("\n[1/4] Initializing database...")
    init_db()

    # Check ESP32 connection (non-blocking)
    print("\n[2/4] Checking ESP32 connection...")
    if check_connection():
        print("[APP] ✓ ESP32 connected!")
    else:
        print("[APP] ⚠ ESP32 not reachable — running without hardware")
        print("[APP]   (signal states will still be computed and logged)")

    # Start camera
    print("\n[3/4] Starting camera...")
    start_cameras()
    time.sleep(2)  # Brief pause after sequential camera open

    if is_camera_ok():
        print("[APP] ✓ Camera working!")
    else:
        print("[APP] ⚠ Camera may not be ready yet — will auto-reconnect")

    # Start processing loop in background thread
    print("\n[4/4] Starting processing loop...")
    proc_thread = threading.Thread(target=processing_loop, daemon=True)
    proc_thread.start()

    print("\n" + "=" * 56)
    print("  SYSTEM RUNNING!")
    print("  Dashboard → http://127.0.0.1:5000")
    print("  Video Feed → http://127.0.0.1:5000/video_feed")
    print("  Press Ctrl+C to stop.")
    print("=" * 56 + "\n")

    # Start Flask server
    try:
        app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
    except KeyboardInterrupt:
        print("\n[APP] Shutting down...")
        running = False
        stop_cameras()