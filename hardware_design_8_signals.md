# 8-Signal Traffic Controller (Breadboard Direct Connection)

Since you are using Traffic Light LED modules and want to connect them directly via a breadboard to the ESP32 without extra chips, we have to wire them in **parallel** (often mistakenly called series on a breadboard) so that pairs of traffic lights share the same ESP32 pins.

An ESP32 does not have 24 output pins, so you cannot control 8 signals *completely independently* without extra chips. However, for a double intersection, you can **pair them up!** 

## How "Pairing" Works on a Breadboard
You will group the 8 signals into 4 pairs. For example, the two "North" facing signals will both light up Green at the exact same time. 

You connect the `Red` pin of Module 1 and the `Red` pin of Module 5 into the same row on the breadboard, and then run a single wire from that row to the ESP32.

### 🛒 What You Need
1. **Microcontroller:** 1x ESP32
2. **LEDs/Signals:** 8x Traffic Light Modules
3. **Breadboard & Jumper Wires**

---

## 🔌 Connection Diagram (Direct to ESP32)

We will use the **original 4-signal ESP32 code** (`esp32_traffic_controller.ino`). You are just wiring 2 modules to every ESP32 pin.

### Pair 1 (North Signals - Modules 1 & 5)
Tie their pins together on the breadboard, then wire to ESP32:
- **Red Pins** ➜ ESP32 GPIO **26**
- **Yellow Pins** ➜ ESP32 GPIO **27**
- **Green Pins** ➜ ESP32 GPIO **14**
- **GND Pins** ➜ ESP32 **GND**

### Pair 2 (East Signals - Modules 2 & 6)
Tie their pins together on the breadboard, then wire to ESP32:
- **Red Pins** ➜ ESP32 GPIO **25**
- **Yellow Pins** ➜ ESP32 GPIO **33**
- **Green Pins** ➜ ESP32 GPIO **32**
- **GND Pins** ➜ ESP32 **GND**

### Pair 3 (South Signals - Modules 3 & 7)
Tie their pins together on the breadboard, then wire to ESP32:
- **Red Pins** ➜ ESP32 GPIO **2**
- **Yellow Pins** ➜ ESP32 GPIO **4**
- **Green Pins** ➜ ESP32 GPIO **21**
- **GND Pins** ➜ ESP32 **GND**

### Pair 4 (West Signals - Modules 4 & 8)
Tie their pins together on the breadboard, then wire to ESP32:
- **Red Pins** ➜ ESP32 GPIO **23**
- **Yellow Pins** ➜ ESP32 GPIO **22**
- **Green Pins** ➜ ESP32 GPIO **19**
- **GND Pins** ➜ ESP32 **GND**

---

### ⚠️ Important Notes for this Setup:
1. **Power Draw:** You are powering 8 LEDs at the exact same time (2 greens, 6 reds). The ESP32 GPIO pins can supply about 20-40mA each. Two LEDs on one pin will draw about 20-30mA together, which is safe, but make sure your traffic light modules have built-in resistors (almost all do).
2. **Software:** Because the hardware is "duplicating" the signal, you do NOT need new Arduino code. You can use the original `esp32_traffic_controller.ino`. The software thinks it's controlling 4 signals, but your breadboard wiring makes it magically control 8!
3. **True Series Warning:** Do not connect them in literal electrical series (Red pin of Module 1 connected to GND of Module 2). They must be connected in **parallel** on the breadboard (Red to Red, Yellow to Yellow, Green to Green, GND to GND).
