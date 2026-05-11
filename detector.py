from ultralytics import YOLO
import cv2
import numpy as np

# Load YOLOv8 small model
model = YOLO("yolov8s.pt")

# Vehicle classes in YOLO COCO dataset
VEHICLE_CLASSES = {
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck"
}

# Classes that could be an emergency vehicle (large vehicles)
EMERGENCY_CANDIDATE_CLASSES = {5: "bus", 7: "truck", 2: "car"}

# Emergency keywords to look for via OCR on vehicle body
EMERGENCY_KEYWORDS = ["ambulance", "emergency", "fire", "police", "rescue", "108"]

# Color thresholds for emergency vehicle detection (HSV)
# Red + White dominant = likely ambulance
# Pure Red = likely fire truck
EMERGENCY_COLOR_RATIO_THRESHOLD = 0.15  # 15% of bounding box must be emergency color


def _detect_emergency_colors(frame, box):
    """
    Checks if the bounding box region contains emergency vehicle colors.
    Looks for red + white (ambulance) or red (fire truck) dominance.
    Returns a confidence score 0.0 - 1.0
    """
    x1, y1, x2, y2 = map(int, box)
    h, w = frame.shape[:2]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)

    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return 0.0

    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    total_pixels = crop.shape[0] * crop.shape[1]
    if total_pixels == 0:
        return 0.0

    # Red color mask (HSV wraps around for red)
    lower_red1 = np.array([0, 70, 50])
    upper_red1 = np.array([10, 255, 255])
    lower_red2 = np.array([170, 70, 50])
    upper_red2 = np.array([180, 255, 255])
    red_mask = cv2.inRange(hsv, lower_red1, upper_red1) | cv2.inRange(hsv, lower_red2, upper_red2)

    # White color mask
    lower_white = np.array([0, 0, 200])
    upper_white = np.array([180, 30, 255])
    white_mask = cv2.inRange(hsv, lower_white, upper_white)

    # Blue color mask (police / some ambulances)
    lower_blue = np.array([100, 70, 50])
    upper_blue = np.array([130, 255, 255])
    blue_mask = cv2.inRange(hsv, lower_blue, upper_blue)

    red_ratio = np.count_nonzero(red_mask) / total_pixels
    white_ratio = np.count_nonzero(white_mask) / total_pixels
    blue_ratio = np.count_nonzero(blue_mask) / total_pixels

    # Ambulance: red + white dominant
    if red_ratio > 0.08 and white_ratio > 0.15:
        return min(1.0, (red_ratio + white_ratio) * 1.5)

    # Fire truck: heavily red
    if red_ratio > 0.25:
        return min(1.0, red_ratio * 2.0)

    # Police: blue + white
    if blue_ratio > 0.10 and white_ratio > 0.10:
        return min(1.0, (blue_ratio + white_ratio) * 1.2)

    return 0.0


def detect(frame):
    """
    Runs YOLOv8 detection on a single frame.

    Returns:
        vehicle_count (int)          — number of vehicles detected
        emergency_detected (bool)    — True if emergency vehicle found
        annotated_frame              — frame with bounding boxes drawn
        vehicle_boxes (list)         — list of (x1, y1, x2, y2) for each vehicle
        emergency_type (str)         — type of emergency vehicle detected
    """
    if frame is None:
        return 0, False, None, [], ""

    results = model(frame, verbose=False)[0]

    vehicle_count = 0
    emergency_detected = False
    emergency_type = ""
    vehicle_boxes = []
    best_emergency_score = 0.0

    for box in results.boxes:
        cls_id = int(box.cls[0])
        cls_name = model.names[cls_id].lower()
        confidence = float(box.conf[0])
        coords = box.xyxy[0].cpu().numpy()  # [x1, y1, x2, y2]

        # Count vehicles
        if cls_id in VEHICLE_CLASSES and confidence > 0.35:
            vehicle_count += 1
            vehicle_boxes.append(tuple(coords))

        # Check if this could be an emergency vehicle
        if cls_id in EMERGENCY_CANDIDATE_CLASSES and confidence > 0.3:
            color_score = _detect_emergency_colors(frame, coords)

            if color_score > EMERGENCY_COLOR_RATIO_THRESHOLD:
                if color_score > best_emergency_score:
                    best_emergency_score = color_score
                    emergency_detected = True

                    if color_score > 0.4:
                        emergency_type = "ambulance"
                    else:
                        emergency_type = "emergency_vehicle"

    # Draw bounding boxes on frame
    annotated_frame = results.plot()

    # Draw emergency vehicle alert on annotated frame
    if emergency_detected and annotated_frame is not None:
        cv2.putText(annotated_frame, f"!! {emergency_type.upper()} DETECTED !!",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                    (0, 0, 255), 2)
        cv2.rectangle(annotated_frame, (5, 5),
                      (annotated_frame.shape[1] - 5, annotated_frame.shape[0] - 5),
                      (0, 0, 255), 3)

    return vehicle_count, emergency_detected, annotated_frame, vehicle_boxes, emergency_type


def detect_with_emergency_ocr(frame, ocr_func=None):
    """
    Enhanced detection — runs YOLO + color analysis + OCR for emergency text.
    ocr_func: function(frame_crop) -> list of detected text strings

    Returns same as detect() but with improved emergency detection.
    """
    vehicle_count, emergency_detected, annotated_frame, vehicle_boxes, emergency_type = detect(frame)

    # If no emergency found by color, try OCR on large vehicle crops
    if not emergency_detected and ocr_func is not None and frame is not None:
        results = model(frame, verbose=False)[0]

        for box in results.boxes:
            cls_id = int(box.cls[0])
            confidence = float(box.conf[0])

            if cls_id in EMERGENCY_CANDIDATE_CLASSES and confidence > 0.3:
                coords = box.xyxy[0].cpu().numpy()
                x1, y1, x2, y2 = map(int, coords)
                h, w = frame.shape[:2]
                x1, y1 = max(0, x1), max(0, y1)
                x2, y2 = min(w, x2), min(h, y2)

                crop = frame[y1:y2, x1:x2]
                if crop.size == 0:
                    continue

                texts = ocr_func(crop)
                for text in texts:
                    text_lower = text.lower()
                    for keyword in EMERGENCY_KEYWORDS:
                        if keyword in text_lower:
                            emergency_detected = True
                            emergency_type = keyword
                            print(f"[DETECT] Emergency text found: '{text}' → {keyword}")
                            break
                    if emergency_detected:
                        break
            if emergency_detected:
                break

    return vehicle_count, emergency_detected, annotated_frame, vehicle_boxes, emergency_type


# ── Test: run directly to test detection ──
if __name__ == "__main__":
    import time
    from camera import start_cameras, get_frame, stop_cameras

    print("=" * 50)
    print("  DETECTOR TEST — Press 'q' to quit")
    print("=" * 50)

    start_cameras()
    time.sleep(3)

    while True:
        frame = get_frame(0)
        if frame is not None:
            count, emergency, annotated, boxes, etype = detect(frame)

            status = f"Vehicles: {count}"
            if emergency:
                status += f" | !! EMERGENCY: {etype} !!"

            print(f"[DETECT] {status}")

            if annotated is not None:
                cv2.imshow("Detector Test", annotated)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    stop_cameras()
    cv2.destroyAllWindows()