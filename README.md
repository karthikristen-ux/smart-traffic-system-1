# Smart Traffic Management System

## Project Overview
This project is an intelligent, camera-based traffic management system designed to optimize traffic light timings using computer vision. It detects vehicle congestion, recognizes emergency vehicles, logs license plates, and communicates with ESP32-based hardware controllers to dynamically change traffic signals. 

This repository contains the backend logic (Flask), the computer vision modules (YOLOv8 + OCR), the web dashboard, and the ESP32 hardware firmware.

**Target Audience:** Senior Developer & Embedded Engineer.

---

## 🚦 Future Architecture: 8-Signal Road Pattern
> [!IMPORTANT]  
> **Expansion Note for Engineers:** 
> While the current codebase and hardware firmware (`esp32_traffic_controller.ino`) are set up for a standard 4-way intersection (4 signals: North, East, South, West), the complete design involves a **double intersection with 8 signals in total**. 
> 
> **Road Pattern:** As per the attached road pattern, the layout consists of a main road intersecting with two parallel cross streets, requiring two sets of 4-way traffic signals (8 signals). 
> 
> **Next Steps for Embedded/Senior Engineers:**
> - **Hardware:** The ESP32 will need to handle 8 signals (24 LEDs total: 8 Red, 8 Yellow, 8 Green). This will require using shift registers, I2C port expanders (e.g., PCF8574), or multiple ESP32 nodes communicating together.
> - **Software:** `app.py`, `communicator.py`, and `signal_logic.py` need to be expanded from processing 4 video feeds/zones to 8 zones, coordinating the signal logic across the two adjacent intersections to prevent gridlocks.

---

## Current System Capabilities
1. **Dynamic Signal Timing:** Adjusts green lights based on vehicle count detected by cameras.
2. **Emergency Vehicle Override:** Uses OCR and object detection to spot emergency vehicles (e.g., ambulances) and preemptively turns the light green for their path.
3. **License Plate Logging:** Crops vehicles from the camera feed and uses OCR to log license plates into a SQLite database.
4. **Hardware Integration:** Communicates over HTTP/REST to an ESP32 microcontroller, which switches the physical LED traffic lights.
5. **Live Web Dashboard:** A Flask-based web interface to view live video streams, signal states, system stats, and recent events.

---

## Codebase Structure

### Backend & Core Logic
- **`app.py`**: The main Flask application. It runs the backend server, hosts the dashboard, and manages the background processing loop that ties camera feeds, detection, and hardware communication together.
- **`camera.py`**: Handles video capture using OpenCV. Supports multiple camera streams.
- **`detector.py`**: Contains the YOLOv8 object detection logic to count vehicles and identify potential emergency vehicles.
- **`ocr.py`**: Handles Optical Character Recognition (OCR) to extract text from license plates and to confirm emergency vehicle signage.
- **`signal_logic.py`**: The brain for the traffic lights. It calculates which road should get the green light based on current congestion levels and emergency vehicle presence.
- **`communicator.py`**: Manages HTTP communication between the Python backend and the ESP32 hardware.

### Hardware (ESP32)
- **`esp32_traffic_controller.ino`**: The C++ firmware for the ESP32 microcontroller. Currently hosts a lightweight web server, connects to WiFi, and toggles GPIO pins to control the Red/Yellow/Green LEDs based on the JSON commands it receives.

### Frontend & Database
- **`dashboard.html`**: The UI dashboard for monitoring the traffic system.
- **`database.py`**: SQLite database operations for logging events, plates, and signal changes (`traffic.db`).
- **`testcam.py`**: A utility script to test camera feeds before running the full system.

---

## Setup & Running the System

1. **Install Dependencies:**
   Ensure Python 3.x is installed, along with OpenCV, Flask, Requests, and YOLO (Ultralytics).
   
2. **Hardware Setup (Current Phase):**
   - Flash `esp32_traffic_controller.ino` onto an ESP32.
   - Connect LEDs to the assigned GPIO pins (refer to the top of the `.ino` file).
   - Ensure the ESP32 and the computer running Python are on the same WiFi network.

3. **Run the Application:**
   ```bash
   python app.py
   ```
4. **Access Dashboard:**
   Open a web browser and navigate to `http://127.0.0.1:5000`
