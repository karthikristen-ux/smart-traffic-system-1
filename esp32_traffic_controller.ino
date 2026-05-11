/*
 * ═══════════════════════════════════════════════════════════════
 *   SMART TRAFFIC SYSTEM — ESP32 Traffic Light Controller
 *   FINAL POLISHED VERSION — Connects to Python Backend
 * ═══════════════════════════════════════════════════════════════
 *
 *  REQUIRED LIBRARIES (Arduino IDE Library Manager):
 *    1. ArduinoJson  (by Benoit Blanchon, v6 or v7)
 *    2. WiFi         (built-in for ESP32)
 *    3. WebServer    (built-in for ESP32)
 *
 *  BOARD SETUP:
 *    - Board Manager → Install "esp32 by Espressif Systems"
 *    - Board        → "ESP32 Dev Module"
 *    - Upload Speed → 115200
 *    - Port         → Your COM port (e.g. COM3, COM5)
 *
 *  WIRING:
 *    Signal 1 (North): RED=GPIO26, YELLOW=GPIO27, GREEN=GPIO14
 *    Signal 2 (East):  RED=GPIO25, YELLOW=GPIO33, GREEN=GPIO32
 *    Signal 3 (South): RED=GPIO2,  YELLOW=GPIO4,  GREEN=GPIO21
 *    Signal 4 (West):  RED=GPIO23, YELLOW=GPIO22, GREEN=GPIO19
 *    Status LED:       GPIO15
 *
 *  HOW IT WORKS:
 *    The ESP32 runs a web server on port 80.
 *    The Python backend (app.py) auto-discovers this device on
 *    the network and sends signal commands via POST /signal.
 *    The backend checks GET /status and looks for "ESP32" in
 *    the response to confirm this is the traffic controller.
 *
 * ═══════════════════════════════════════════════════════════════
 */

#include <WiFi.h>
#include <WebServer.h>
#include <ArduinoJson.h>

// ═══════════════════════════════════════════════════════
// ██  WiFi CONFIGURATION — CHANGE THESE TO YOUR NETWORK
// ═══════════════════════════════════════════════════════
const char* WIFI_SSID     = "A";           // ← Your WiFi name
const char* WIFI_PASSWORD = "12345678";    // ← Your WiFi password

// ═══════════════════════════════════════════════════════
// ██  STATIC IP (Optional — set to true for fixed IP)
// ═══════════════════════════════════════════════════════
const bool USE_STATIC_IP = false;
IPAddress STATIC_IP(192, 168, 1, 200);
IPAddress GATEWAY(192, 168, 1, 1);
IPAddress SUBNET(255, 255, 255, 0);
IPAddress DNS_PRIMARY(8, 8, 8, 8);

// ═══════════════════════════════════════════════════════
// ██  GPIO PIN DEFINITIONS — MATCH YOUR WIRING
// ═══════════════════════════════════════════════════════
struct TrafficSignal {
    uint8_t redPin;
    uint8_t yellowPin;
    uint8_t greenPin;
    String  state;
    String  name;
};

TrafficSignal signals[4] = {
    {26, 27, 14, "red", "SIGNAL_1"},  // North  — R:26 Y:27 G:14
    {25, 33, 32, "red", "SIGNAL_2"},  // East   — R:25 Y:33 G:32
    { 2,  4, 21, "red", "SIGNAL_3"},  // South  — R:2  Y:4  G:21
    {23, 22, 19, "red", "SIGNAL_4"},  // West   — R:23 Y:22 G:19
};

// ═══════════════════════════════════════════════════════
// ██  WEB SERVER & STATE
// ═══════════════════════════════════════════════════════
WebServer server(80);

unsigned long lastCommandTime = 0;
unsigned long commandCount = 0;
bool systemConnected = false;
unsigned long bootTime = 0;

#define STATUS_LED 15  // GPIO15 for status LED (avoids conflict with GPIO2)

// Forward declarations
void setSignalLED(int index, String state);
void addCORSHeaders();
void handleCORS();
void handleSignalPost();
void handleStatusGet();
void handleRoot();
void connectWiFi();
void setupRoutes();

// ═══════════════════════════════════════════════════════
// ██  SETUP
// ═══════════════════════════════════════════════════════
void setup() {
    Serial.begin(115200);
    delay(500);

    Serial.println();
    Serial.println("================================================");
    Serial.println("  SMART TRAFFIC SYSTEM - ESP32 Controller");
    Serial.println("================================================");

    // Initialize status LED
    pinMode(STATUS_LED, OUTPUT);
    digitalWrite(STATUS_LED, LOW);

    // Initialize all traffic signal pins — start ALL RED
    for (int i = 0; i < 4; i++) {
        pinMode(signals[i].redPin,    OUTPUT);
        pinMode(signals[i].yellowPin, OUTPUT);
        pinMode(signals[i].greenPin,  OUTPUT);
        setSignalLED(i, "red");
        Serial.printf("  [INIT] %s -> pins R:%d Y:%d G:%d\n",
            signals[i].name.c_str(),
            signals[i].redPin, signals[i].yellowPin, signals[i].greenPin);
    }

    Serial.println();

    // Connect to WiFi
    connectWiFi();

    // Setup HTTP routes
    setupRoutes();

    // Start server
    server.begin();
    bootTime = millis();

    Serial.println();
    Serial.println("================================================");
    Serial.println("  SERVER RUNNING!");
    Serial.printf("  IP Address: %s\n", WiFi.localIP().toString().c_str());
    Serial.println("  Port: 80");
    Serial.println();
    Serial.println("  Python backend will auto-discover this device.");
    Serial.printf("  Or set ESP32_IP = \"%s\" in communicator.py\n", WiFi.localIP().toString().c_str());
    Serial.println("================================================");
    Serial.println();

    digitalWrite(STATUS_LED, HIGH);
}

// ═══════════════════════════════════════════════════════
// ██  MAIN LOOP
// ═══════════════════════════════════════════════════════
void loop() {
    server.handleClient();

    // Blink status LED based on connection state
    static unsigned long lastBlink = 0;
    unsigned long now = millis();

    if (now - lastBlink > 1000) {
        lastBlink = now;

        // Connected if we received a command within the last 10 seconds
        systemConnected = (lastCommandTime > 0 && (now - lastCommandTime) < 10000);

        if (systemConnected) {
            digitalWrite(STATUS_LED, HIGH);  // Solid ON = Python connected
        } else {
            digitalWrite(STATUS_LED, !digitalRead(STATUS_LED));  // Blink = waiting
        }
    }

    // Auto-reconnect WiFi if lost
    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("[WIFI] Connection lost! Reconnecting...");
        connectWiFi();
    }

    delay(2);  // Prevent watchdog issues
}

// ═══════════════════════════════════════════════════════
// ██  WiFi CONNECTION
// ═══════════════════════════════════════════════════════
void connectWiFi() {
    Serial.printf("[WIFI] Connecting to '%s'", WIFI_SSID);

    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);

    if (USE_STATIC_IP) {
        WiFi.config(STATIC_IP, GATEWAY, SUBNET, DNS_PRIMARY);
        Serial.printf(" (static IP: %s)", STATIC_IP.toString().c_str());
    }

    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    int attempts = 0;
    while (WiFi.status() != WL_CONNECTED && attempts < 40) {
        delay(500);
        Serial.print(".");
        attempts++;
        digitalWrite(STATUS_LED, attempts % 2);
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.println();
        Serial.printf("[WIFI] Connected! IP: %s\n", WiFi.localIP().toString().c_str());
        Serial.printf("[WIFI]   MAC: %s\n", WiFi.macAddress().c_str());
        Serial.printf("[WIFI]   RSSI: %d dBm\n", WiFi.RSSI());
    } else {
        Serial.println();
        Serial.println("[WIFI] Failed to connect! Restarting...");
        delay(5000);
        ESP.restart();
    }
}

// ═══════════════════════════════════════════════════════
// ██  HTTP ROUTES
// ═══════════════════════════════════════════════════════
void setupRoutes() {
    // POST /signal — Receive signal states from Python backend
    server.on("/signal", HTTP_POST, handleSignalPost);

    // GET /status — Return current status (used by backend auto-discovery)
    server.on("/status", HTTP_GET, handleStatusGet);

    // GET / — Simple info page
    server.on("/", HTTP_GET, handleRoot);

    // GET /ping — Connectivity check
    server.on("/ping", HTTP_GET, []() {
        server.send(200, "text/plain", "pong");
    });

    // POST /allred — Emergency all-red
    server.on("/allred", HTTP_POST, []() {
        for (int i = 0; i < 4; i++) {
            setSignalLED(i, "red");
        }
        server.send(200, "application/json", "{\"status\":\"ok\",\"message\":\"All RED\"}");
        Serial.println("[CMD] ALL RED activated!");
    });

    // CORS preflight
    server.on("/signal", HTTP_OPTIONS, handleCORS);
    server.on("/status", HTTP_OPTIONS, handleCORS);

    // 404
    server.onNotFound([]() {
        server.send(404, "application/json",
            "{\"error\":\"Not found\",\"endpoints\":[\"/signal\",\"/status\",\"/ping\"]}");
    });
}

// ═══════════════════════════════════════════════════════
// ██  POST /signal — Backend sends signal commands here
// ═══════════════════════════════════════════════════════
//  Expected JSON from Python backend:
//  {
//    "signals": [
//      {"id": "SIGNAL_1", "state": "green"},
//      {"id": "SIGNAL_2", "state": "red"},
//      {"id": "SIGNAL_3", "state": "red"},
//      {"id": "SIGNAL_4", "state": "red"}
//    ]
//  }
void handleSignalPost() {
    addCORSHeaders();

    if (!server.hasArg("plain")) {
        server.send(400, "application/json", "{\"error\":\"No body\"}");
        return;
    }

    String body = server.arg("plain");

    // Parse JSON
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, body);

    if (err) {
        Serial.printf("[ERROR] JSON parse failed: %s\n", err.c_str());
        server.send(400, "application/json",
            "{\"error\":\"Invalid JSON: " + String(err.c_str()) + "\"}");
        return;
    }

    // Process signal states
    JsonArray signalArray = doc["signals"].as<JsonArray>();
    if (signalArray.isNull()) {
        server.send(400, "application/json", "{\"error\":\"Missing 'signals' array\"}");
        return;
    }

    int updated = 0;
    for (JsonObject sig : signalArray) {
        String id    = sig["id"].as<String>();
        String state = sig["state"].as<String>();

        for (int i = 0; i < 4; i++) {
            if (signals[i].name == id) {
                setSignalLED(i, state);
                updated++;
                break;
            }
        }
    }

    lastCommandTime = millis();
    commandCount++;

    // Log to serial
    Serial.printf("[CMD] #%lu -> ", commandCount);
    for (int i = 0; i < 4; i++) {
        Serial.printf("%s:%s ", signals[i].name.c_str(), signals[i].state.c_str());
    }
    Serial.println();

    // Send response
    String response = "{\"status\":\"ok\",\"updated\":" + String(updated) + "}";
    server.send(200, "application/json", response);
}

// ═══════════════════════════════════════════════════════
// ██  GET /status — Backend auto-discovery uses this
// ═══════════════════════════════════════════════════════
//  IMPORTANT: Response MUST contain "ESP32" in the text.
//  The Python communicator.py checks for "ESP32" in the
//  response to confirm this is the traffic controller.
void handleStatusGet() {
    addCORSHeaders();

    JsonDocument doc;
    doc["device"]    = "ESP32_TRAFFIC_CONTROLLER";
    doc["uptime_ms"] = millis() - bootTime;
    doc["wifi_rssi"] = WiFi.RSSI();
    doc["ip"]        = WiFi.localIP().toString();
    doc["commands"]  = commandCount;
    doc["connected"] = systemConnected;

    JsonArray signalArray = doc["signals"].to<JsonArray>();
    for (int i = 0; i < 4; i++) {
        JsonObject sig = signalArray.add<JsonObject>();
        sig["id"]    = signals[i].name;
        sig["state"] = signals[i].state;
    }

    String output;
    serializeJson(doc, output);
    server.send(200, "application/json", output);
}

// ═══════════════════════════════════════════════════════
// ██  GET / — Root Info Page
// ═══════════════════════════════════════════════════════
void handleRoot() {
    String html = "<!DOCTYPE html><html><head>";
    html += "<meta charset='UTF-8'><title>ESP32 Traffic Controller</title>";
    html += "<style>body{font-family:monospace;background:#111;color:#0f0;padding:20px}";
    html += "h1{color:#0ff}table{border-collapse:collapse;margin:10px 0}";
    html += "td,th{border:1px solid #333;padding:8px;text-align:left}";
    html += ".red{color:#f33}.yellow{color:#ff0}.green{color:#0f0}</style></head><body>";
    html += "<h1>ESP32 Traffic Controller</h1>";
    html += "<p>Device: ESP32 | IP: " + WiFi.localIP().toString() + "</p>";
    html += "<p>Uptime: " + String((millis() - bootTime) / 1000) + "s | Commands: " + String(commandCount) + "</p>";
    html += "<p>Python Backend: " + String(systemConnected ? "CONNECTED" : "WAITING") + "</p>";
    html += "<table><tr><th>Signal</th><th>State</th></tr>";
    for (int i = 0; i < 4; i++) {
        String stateUpper = signals[i].state;
        stateUpper.toUpperCase();
        html += "<tr><td>" + signals[i].name + "</td>";
        html += "<td class='" + signals[i].state + "'>" + stateUpper + "</td></tr>";
    }
    html += "</table>";
    html += "<p>WiFi RSSI: " + String(WiFi.RSSI()) + " dBm</p>";
    html += "<hr><p style='color:#666'>API: GET /status, POST /signal, GET /ping</p>";
    html += "</body></html>";
    server.send(200, "text/html", html);
}

// ═══════════════════════════════════════════════════════
// ██  CORS HEADERS
// ═══════════════════════════════════════════════════════
void addCORSHeaders() {
    server.sendHeader("Access-Control-Allow-Origin", "*");
    server.sendHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
    server.sendHeader("Access-Control-Allow-Headers", "Content-Type");
}

void handleCORS() {
    addCORSHeaders();
    server.send(204);
}

// ═══════════════════════════════════════════════════════
// ██  SET SIGNAL LED
// ═══════════════════════════════════════════════════════
void setSignalLED(int index, String state) {
    if (index < 0 || index >= 4) return;

    state.toLowerCase();

    // Turn off all LEDs for this signal first
    digitalWrite(signals[index].redPin,    LOW);
    digitalWrite(signals[index].yellowPin, LOW);
    digitalWrite(signals[index].greenPin,  LOW);

    // Turn on the correct LED
    if (state == "red") {
        digitalWrite(signals[index].redPin, HIGH);
    } else if (state == "yellow") {
        digitalWrite(signals[index].yellowPin, HIGH);
    } else if (state == "green") {
        digitalWrite(signals[index].greenPin, HIGH);
    }

    signals[index].state = state;
}
