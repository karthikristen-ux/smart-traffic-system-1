"""
Camera Diagnostic Tool v2 — finds which camera works.
"""
import cv2
import numpy as np
import time
import sys

# Fix Windows encoding
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

print("=" * 60)
print("  CAMERA DIAGNOSTIC TOOL v2")
print("=" * 60)

backends = [
    ("DSHOW",  cv2.CAP_DSHOW),
    ("MSMF",   cv2.CAP_MSMF),
    ("ANY",    cv2.CAP_ANY),
]

found = []

for idx in range(3):
    for bname, backend in backends:
        print(f"\nTesting index={idx}, backend={bname}...", flush=True)
        
        cap = cv2.VideoCapture(idx, backend)
        
        if not cap.isOpened():
            print(f"  -> Not opened")
            cap.release()
            continue
        
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        
        # Try MJPG codec
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        
        # Extended warm up
        print(f"  -> Opened! Warming up (30 frames)...", flush=True)
        for i in range(30):
            ret, _ = cap.read()
            time.sleep(0.1)
        
        # Try multiple reads
        valid_count = 0
        black_count = 0
        for attempt in range(10):
            ret, frame = cap.read()
            if ret and frame is not None:
                mean_val = np.mean(frame)
                h, w = frame.shape[:2]
                if mean_val > 8:
                    valid_count += 1
                    print(f"  -> Frame {attempt}: {w}x{h}, brightness={mean_val:.1f} [VALID]")
                else:
                    black_count += 1
                    print(f"  -> Frame {attempt}: {w}x{h}, brightness={mean_val:.1f} [BLACK]")
            else:
                print(f"  -> Frame {attempt}: no frame returned")
            time.sleep(0.2)
        
        if valid_count > 0:
            print(f"  -> WORKING! ({valid_count}/10 valid frames)")
            found.append((idx, bname, backend))
        elif black_count > 0:
            print(f"  -> Opens but returns BLACK frames ({black_count}/10)")
        
        cap.release()
        time.sleep(1)

print("\n" + "=" * 60)
if found:
    best = found[0]
    print(f"  BEST CAMERA: index={best[0]}, backend={best[1]}")
    print("=" * 60)
    
    # Show live preview
    print("  Showing live feed... Press 'q' to quit.")
    cap = cv2.VideoCapture(best[0], best[2])
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    time.sleep(2)
    
    while True:
        ret, frame = cap.read()
        if ret and frame is not None:
            cv2.putText(frame, f"WORKING: idx={best[0]} {best[1]}", 
                       (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            cv2.imshow("Camera Working!", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break
    cap.release()
    cv2.destroyAllWindows()
else:
    print("  NO WORKING CAMERA!")
    print("=" * 60)
    print()
    print("  Your camera opens but returns BLACK frames.")
    print("  This usually means:")
    print()
    print("  1. ANOTHER APP is using the camera right now")
    print("     -> Close Chrome tabs with camera access")
    print("     -> Close Zoom, Teams, Discord, OBS, etc.")
    print("     -> Close any other Python script using camera")
    print()
    print("  2. Camera PRIVACY settings block access")
    print("     -> Windows Settings > Privacy > Camera")
    print("     -> Make sure 'Allow apps to access camera' is ON")
    print("     -> Make sure 'Allow desktop apps' is ON")
    print()
    print("  3. Camera DRIVER issue")
    print("     -> Device Manager > Cameras > right-click > Update driver")
    print("     -> Or try: Disable, then Re-enable")
    print()
    print("  4. Try RESTARTING your laptop")
    print()
    print("  After fixing, run this script again!")