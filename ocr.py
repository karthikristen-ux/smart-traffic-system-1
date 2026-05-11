import easyocr
import cv2
import re
import numpy as np

# Initialize EasyOCR reader (English)
# gpu=False for laptop without dedicated GPU — set to True if you have CUDA
print("[OCR] Loading EasyOCR model (this may take a moment on first run)...")
reader = easyocr.Reader(['en'], gpu=False)
print("[OCR] EasyOCR ready.")

# ── Plate patterns ──
# Indian format: TN09AB1234, KA05MN5678, MH01AB0001
INDIAN_PLATE = re.compile(r'^[A-Z]{2}\d{2}[A-Z]{1,2}\d{4}$')
# Relaxed: any 6-12 char alphanumeric string
GENERIC_PLATE = re.compile(r'^[A-Z0-9]{6,12}$')


def _clean_text(text):
    """Cleans raw OCR text — removes spaces, special chars, uppercases."""
    text = text.upper().strip()
    text = re.sub(r'[^A-Z0-9]', '', text)
    return text


def _is_valid_plate(text):
    """Checks if cleaned text looks like a number plate."""
    if len(text) < 6 or len(text) > 12:
        return False
    # Indian format preferred
    if INDIAN_PLATE.match(text):
        return True
    # Generic alphanumeric plate (relaxed)
    if GENERIC_PLATE.match(text) and any(c.isdigit() for c in text) and any(c.isalpha() for c in text):
        return True
    return False


def _preprocess_for_ocr(image):
    """
    Preprocesses an image crop for better OCR accuracy.
    Returns a list of processed images to try.
    """
    results = []

    # Original grayscale
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    results.append(gray)

    # Contrast enhancement (CLAHE)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    results.append(enhanced)

    # Thresholding
    _, thresh = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    results.append(thresh)

    # Denoise
    denoised = cv2.fastNlMeansDenoising(enhanced, h=10)
    results.append(denoised)

    return results


def extract_plate_from_crop(frame, box):
    """
    Extracts a number plate from a cropped vehicle bounding box region.
    box = (x1, y1, x2, y2) from YOLO detection.
    Returns plate string if found, None otherwise.
    """
    if frame is None:
        return None

    x1, y1, x2, y2 = map(int, box)
    h, w = frame.shape[:2]

    # Add padding
    pad = 10
    x1 = max(0, x1 - pad)
    y1 = max(0, y1 - pad)
    x2 = min(w, x2 + pad)
    y2 = min(h, y2 + pad)

    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return None

    # Focus on lower portion of vehicle (where plates usually are)
    crop_h = crop.shape[0]
    plate_region = crop[int(crop_h * 0.5):, :]  # Bottom half
    if plate_region.size == 0:
        plate_region = crop

    # Try OCR on multiple preprocessed versions
    for processed in _preprocess_for_ocr(plate_region):
        try:
            ocr_results = reader.readtext(processed)
            for (bbox, text, confidence) in ocr_results:
                if confidence < 0.3:
                    continue
                cleaned = _clean_text(text)
                if _is_valid_plate(cleaned):
                    print(f"[OCR] ✓ Plate: {cleaned} (conf: {confidence:.2f})")
                    return cleaned
        except Exception as e:
            continue

    return None


def extract_plates_from_detections(frame, vehicle_boxes):
    """
    Runs OCR on all vehicle bounding boxes.
    Returns list of detected plate strings.
    """
    plates = []
    for box in vehicle_boxes:
        plate = extract_plate_from_crop(frame, box)
        if plate and plate not in plates:
            plates.append(plate)
    return plates


def extract_plate_from_frame(frame):
    """
    Fallback: runs OCR on the entire frame.
    Less accurate but works when no bounding boxes available.
    """
    if frame is None:
        return None

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    try:
        results = reader.readtext(gray)
        for (bbox, text, confidence) in results:
            if confidence < 0.4:
                continue
            cleaned = _clean_text(text)
            if _is_valid_plate(cleaned):
                print(f"[OCR] ✓ Plate (full frame): {cleaned} (conf: {confidence:.2f})")
                return cleaned
    except Exception:
        pass

    return None


def detect_emergency_text(frame_crop):
    """
    Scans a vehicle crop for emergency keywords like AMBULANCE, FIRE, POLICE.
    Used by detector.py for emergency vehicle identification.
    Returns list of text strings found.
    """
    if frame_crop is None or frame_crop.size == 0:
        return []

    texts = []
    try:
        gray = cv2.cvtColor(frame_crop, cv2.COLOR_BGR2GRAY)
        results = reader.readtext(gray)
        for (bbox, text, confidence) in results:
            if confidence > 0.3:
                texts.append(text.strip())
    except Exception:
        pass

    return texts


# ── Test: run directly to test OCR ──
if __name__ == "__main__":
    import time
    from camera import start_cameras, get_frame, stop_cameras

    print("=" * 50)
    print("  OCR TEST — Show a number plate to the camera!")
    print("  Press 'q' to quit")
    print("=" * 50)

    start_cameras()
    time.sleep(3)

    while True:
        frame = get_frame(0)
        if frame is not None:
            plate = extract_plate_from_frame(frame)

            display = frame.copy()
            if plate:
                cv2.putText(display, f"PLATE: {plate}", (10, 40),
                            cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            else:
                cv2.putText(display, "No plate detected", (10, 40),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

            cv2.imshow("OCR Test", display)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    stop_cameras()
    cv2.destroyAllWindows()