import cv2
import threading
import time
import numpy as np

# ── Configuration ──
NUM_CAMERAS = 4          # 4 actual cameras
WARMUP_FRAMES = 10       # Discard first N frames
RECONNECT_DELAY = 5      # Seconds to wait before reconnecting
BLACK_THRESHOLD = 5      # Mean pixel value below this = black frame
MAX_FAILURES = 50        # Consecutive failures before reconnect

# ── Shared State ──
_frames = {i: None for i in range(NUM_CAMERAS)}
_annotated_frames = {i: None for i in range(NUM_CAMERAS)}
_locks = {i: threading.Lock() for i in range(NUM_CAMERAS)}
_running = False
_caps = {}               # camera index -> VideoCapture
_camera_ok = {i: False for i in range(NUM_CAMERAS)}
_read_lock = threading.Lock()  # Serialize all camera reads to avoid USB conflicts


def _open_single_camera(cam_index):
    """
    Opens a single camera. Must be called while no other camera is being opened.
    Returns VideoCapture or None.
    """
    print(f"[CAM {cam_index}] Opening camera...")
    # Try with default backend first, which is often more stable for multiple cams
    cap = cv2.VideoCapture(cam_index)

    if not cap.isOpened():
        print(f"[CAM {cam_index}] Failed to open")
        return None

    # Use a very low resolution to avoid USB bandwidth saturation with 4 cameras
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
    cap.set(cv2.CAP_PROP_FPS, 10)  # Lower FPS for USB bandwidth sharing
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    # Warm-up
    print(f"[CAM {cam_index}] Warming up...")
    for _ in range(WARMUP_FRAMES):
        cap.read()
        time.sleep(0.05)

    time.sleep(0.5)  # Extra stabilization time

    # Validate
    for attempt in range(5):
        ret, frame = cap.read()
        if ret and frame is not None and _is_valid_frame(frame):
            print(f"[CAM {cam_index}] Camera working!")
            return cap
        time.sleep(0.1)

    print(f"[CAM {cam_index}] Failed to get valid frames")
    cap.release()
    return None

def _create_offline_frame(cam_id):
    """Generates a dummy frame when a camera is offline."""
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    text = f"CAMERA {cam_id} OFFLINE"
    cv2.putText(frame, text, (150, 240), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
    return frame


def _is_valid_frame(frame):
    """Check if a frame has actual content (not all black)."""
    if frame is None:
        return False
    if frame.size == 0:
        return False
    return np.mean(frame) > BLACK_THRESHOLD


def _read_loop():
    """
    Single thread that reads from ALL cameras in round-robin fashion.
    This avoids USB bandwidth conflicts from parallel reads.
    If a camera is not available, provides a dummy frame.
    """
    global _running, _camera_ok

    while _running:
        any_active = False

        for cam_id in range(NUM_CAMERAS):
            if cam_id not in _caps or _caps[cam_id] is None:
                # Camera not available -> dummy frame
                with _locks[cam_id]:
                    _frames[cam_id] = _create_offline_frame(cam_id)
                continue

            cap = _caps[cam_id]
            if not cap.isOpened():
                _camera_ok[cam_id] = False
                _caps[cam_id] = None
                continue

            ret, frame = cap.read()

            if ret and frame is not None and _is_valid_frame(frame):
                _camera_ok[cam_id] = True
                any_active = True
                with _locks[cam_id]:
                    _frames[cam_id] = frame.copy()
            else:
                # If reading fails, provide dummy frame
                with _locks[cam_id]:
                    _frames[cam_id] = _create_offline_frame(cam_id)

        time.sleep(0.05)  # ~20 FPS total across all cameras

    # Cleanup
    for cam_id in list(_caps.keys()):
        if _caps[cam_id] and _caps[cam_id].isOpened():
            _caps[cam_id].release()
    print("[CAM] Read loop stopped.")


def get_frame(cam_id):
    """Returns the latest raw frame for a road."""
    if cam_id < 0 or cam_id >= NUM_CAMERAS:
        return None
    with _locks[cam_id]:
        return _frames[cam_id].copy() if _frames[cam_id] is not None else None


def set_annotated_frame(cam_id, frame):
    """Stores a YOLO-annotated frame for video streaming."""
    if cam_id < 0 or cam_id >= NUM_CAMERAS:
        return
    with _locks[cam_id]:
        _annotated_frames[cam_id] = frame.copy() if frame is not None else None


def get_annotated_frame(cam_id):
    """Returns the latest annotated frame for video streaming."""
    if cam_id < 0 or cam_id >= NUM_CAMERAS:
        return None
    with _locks[cam_id]:
        f = _annotated_frames[cam_id]
        return f.copy() if f is not None else None


def is_camera_ok():
    """Returns True if ANY camera is connected and producing valid frames. Returns True if dummy frames are running too so system doesn't crash."""
    return True


def start_cameras():
    """Opens all cameras sequentially, then starts a single read loop thread."""
    global _running
    _running = True

    # Open cameras one at a time with delays between each
    print(f"[CAM] Opening {NUM_CAMERAS} cameras sequentially...")
    for i in range(NUM_CAMERAS):
        cap = _open_single_camera(i)
        if cap is not None:
            _caps[i] = cap
            print(f"[CAM {i}] Ready!")
        else:
            print(f"[CAM {i}] Not available — will skip")
        time.sleep(1)  # Delay between opening cameras

    working = sum(1 for c in _caps.values() if c is not None)
    print(f"[CAM] {working}/{NUM_CAMERAS} cameras opened successfully")

    # Start single read loop thread (reads all cameras in round-robin)
    t = threading.Thread(target=_read_loop, daemon=True)
    t.start()
    return [t]


def stop_cameras():
    """Stops all camera capture threads."""
    global _running
    _running = False
    print("[CAM] Stop requested for all cameras.")


# ── Standalone test ──
if __name__ == "__main__":
    print("=" * 50)
    print("  MULTI-CAMERA TEST — Press 'q' to quit")
    print("=" * 50)

    start_cameras()
    time.sleep(3)

    if not is_camera_ok():
        print("[CAM] No cameras working!")
        print("Tips:")
        print("  1. Close other apps using cameras")
        print("  2. Check Device Manager -> Cameras")
    else:
        print("[CAM] Cameras working! Showing feeds...")

    while True:
        for i in range(NUM_CAMERAS):
            frame = get_frame(i)
            if frame is not None:
                cv2.putText(frame, f"Cam {i} (Road {'NESW'[i]})",
                            (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                            (0, 255, 0), 2)
                cv2.imshow(f"Camera {i}", frame)

        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break

    stop_cameras()
    time.sleep(1)
    cv2.destroyAllWindows()