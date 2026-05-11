import requests
import json
import time
import threading
import socket
import os
import sys

# Fix Windows console encoding
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

# -- ESP32 Configuration --
# Change this IP to match your ESP32's IP address.
# Check the ESP32 Serial Monitor after upload -- it will print its IP.
# If USE_STATIC_IP is true in the Arduino code, it will be 192.168.1.200
ESP32_IP   = os.environ.get("ESP32_IP", "10.128.153.12")
ESP32_PORT = 80
BASE_URL   = f"http://{ESP32_IP}:{ESP32_PORT}"
TIMEOUT    = 5  # seconds

# Signal state constants
RED    = "red"
YELLOW = "yellow"
GREEN  = "green"

SIGNAL_IDS = {
    0: "SIGNAL_1",
    1: "SIGNAL_2",
    2: "SIGNAL_3",
    3: "SIGNAL_4",
}

# -- Connection state --
_esp32_connected = False
_last_error = ""
_last_success_time = 0
_lock = threading.Lock()
_scan_done = False

# Use a session for connection reuse (keep-alive)
session = requests.Session()
session.headers.update({"Content-Type": "application/json", "Connection": "close"})


def is_connected():
    """Returns True if ESP32 was reachable recently (within 15 seconds)."""
    if _last_success_time > 0 and (time.time() - _last_success_time) < 15:
        return True
    return _esp32_connected


def get_last_error():
    """Returns the last communication error message."""
    return _last_error


def set_esp32_ip(ip):
    """Update the ESP32 IP address at runtime."""
    global ESP32_IP, BASE_URL
    ESP32_IP = ip
    BASE_URL = f"http://{ESP32_IP}:{ESP32_PORT}"
    print(f"[COMM] ESP32 IP updated to: {ESP32_IP}")


def _quick_port_check(ip, port=80, timeout=0.5):
    """Fast TCP port check to see if something is listening."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((ip, port))
        sock.close()
        return result == 0
    except Exception:
        return False


def scan_for_esp32(subnet_prefix=None):
    """
    Scans the local network to find the ESP32.
    Checks common IPs first, then does a broader scan.
    Returns the IP if found, None otherwise.
    """
    global _scan_done

    if _scan_done:
        return None

    # First, try the configured IP
    print(f"[SCAN] Trying configured IP: {ESP32_IP}...")
    if _quick_port_check(ESP32_IP):
        try:
            r = requests.get(f"http://{ESP32_IP}/status", timeout=2)
            if r.status_code == 200 and "ESP32" in r.text:
                print(f"[SCAN] OK - Found ESP32 at configured IP: {ESP32_IP}")
                _scan_done = True
                return ESP32_IP
        except Exception:
            pass

    # Try common static IPs
    common_ips = [
        "192.168.1.200", "192.168.0.200", "192.168.1.100",
        "192.168.0.100", "10.0.0.200", "10.124.15.12",
    ]

    for ip in common_ips:
        if ip == ESP32_IP:
            continue
        if _quick_port_check(ip):
            try:
                r = requests.get(f"http://{ip}/status", timeout=2)
                if r.status_code == 200 and "ESP32" in r.text:
                    print(f"[SCAN] OK - Found ESP32 at: {ip}")
                    set_esp32_ip(ip)
                    _scan_done = True
                    return ip
            except Exception:
                pass

    # If a subnet prefix is given, scan it
    if subnet_prefix:
        print(f"[SCAN] Scanning {subnet_prefix}.1-254 ...")
        for i in range(1, 255):
            ip = f"{subnet_prefix}.{i}"
            if _quick_port_check(ip, timeout=0.15):
                try:
                    r = requests.get(f"http://{ip}/status", timeout=1.5)
                    if r.status_code == 200 and "ESP32" in r.text:
                        print(f"[SCAN] OK - Found ESP32 at: {ip}")
                        set_esp32_ip(ip)
                        _scan_done = True
                        return ip
                except Exception:
                    pass

    _scan_done = True
    print("[SCAN] FAIL - ESP32 not found on network")
    return None


def send_signal_state(states):
    """
    Sends signal states to ESP32.
    Gracefully handles connection failures -- logs warning but never crashes.
    """
    global _esp32_connected, _last_error, _last_success_time

    payload = {
        "signals": [
            {"id": SIGNAL_IDS[i], "state": states[i]}
            for i in range(min(4, len(states)))
        ]
    }

    try:
        r = requests.post(f"{BASE_URL}/signal", json=payload, headers={"Connection": "close"}, timeout=TIMEOUT)
        with _lock:
            _esp32_connected = (r.status_code == 200)
            _last_error = "" if _esp32_connected else f"HTTP {r.status_code}"

        if _esp32_connected:
            _last_success_time = time.time()
        return _esp32_connected

    except requests.exceptions.ConnectionError:
        with _lock:
            _esp32_connected = False
            _last_error = "Connection refused -- ESP32 not reachable"
        return False

    except requests.exceptions.Timeout:
        with _lock:
            _esp32_connected = False
            _last_error = "Timeout -- ESP32 too slow to respond"
        return False

    except Exception as e:
        with _lock:
            _esp32_connected = False
            _last_error = str(e)
        print(f"[COMM] ERROR: {e}")
        return False


def get_esp32_status():
    """Gets status from ESP32. Returns dict or None."""
    global _esp32_connected, _last_error
    try:
        r = session.get(f"{BASE_URL}/status", timeout=TIMEOUT)
        if r.status_code == 200:
            with _lock:
                _esp32_connected = True
                _last_error = ""
            return r.json()
    except Exception as e:
        with _lock:
            _esp32_connected = False
            _last_error = str(e)
    return None


def check_connection():
    """
    Checks ESP32 connectivity.
    First tries direct connection, then scans the network.
    Returns True/False.
    """
    global _esp32_connected

    # Attempt 1: Direct connection to configured IP
    for attempt in range(3):
        print(f"[COMM] Connection attempt {attempt + 1}/3 to {ESP32_IP}...")
        status = get_esp32_status()
        if status is not None:
            print(f"[COMM] OK - ESP32 connected at {ESP32_IP}")
            if "ip" in status:
                print(f"[COMM]   Device IP: {status['ip']}")
            if "commands" in status:
                print(f"[COMM]   Commands processed: {status['commands']}")
            return True
        time.sleep(1)

    # Attempt 2: Scan common IPs & Auto-detect local subnet
    print("[COMM] Direct connection failed. Scanning network...")
    
    subnet_prefix = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # connect to a public IP to get the active local IP
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        subnet_prefix = ".".join(local_ip.split(".")[:-1])
    except Exception:
        pass

    found_ip = scan_for_esp32(subnet_prefix)
    if found_ip:
        status = get_esp32_status()
        if status is not None:
            return True

    return False


def set_all_red():
    """Emergency: set all signals to red."""
    return send_signal_state([RED, RED, RED, RED])


def set_green(road_index):
    """Sets one road to green, rest to red."""
    s = [RED] * 4
    if 0 <= road_index < 4:
        s[road_index] = GREEN
    return send_signal_state(s)


# -- Test --
if __name__ == "__main__":
    print("=" * 56)
    print("  ESP32 COMMUNICATOR TEST")
    print("=" * 56)

    if len(sys.argv) > 1:
        set_esp32_ip(sys.argv[1])
        print(f"\n[TEST] Using custom IP: {ESP32_IP}")
    else:
        print(f"\n[TEST] Default ESP32 IP: {ESP32_IP}")
        print("[TEST] To use a different IP, run: python communicator.py <IP>")

    print(f"[TEST] Target URL: {BASE_URL}")
    print(f"[TEST] Checking connection...\n")

    if check_connection():
        print("\n[TEST] OK - ESP32 connected!")
        print("[TEST] Running signal test sequence...\n")

        print("[TEST] -> Signal 1 (North) GREEN")
        set_green(0)
        time.sleep(2)

        print("[TEST] -> Signal 2 (East) GREEN")
        set_green(1)
        time.sleep(2)

        print("[TEST] -> Signal 3 (South) GREEN")
        set_green(2)
        time.sleep(2)

        print("[TEST] -> Signal 4 (West) GREEN")
        set_green(3)
        time.sleep(2)

        print("[TEST] -> All RED")
        set_all_red()

        print("\n[TEST] OK - Test complete!")
    else:
        print(f"\n[TEST] FAIL - ESP32 not reachable!")
        print(f"[TEST] Last error: {get_last_error()}")
        print(f"\n[TEST] TROUBLESHOOTING:")
        print(f"  1. Is the ESP32 powered on and connected to WiFi?")
        print(f"  2. Open Arduino IDE Serial Monitor (115200 baud)")
        print(f"     -- It will show the ESP32's IP address")
        print(f"  3. Make sure your PC and ESP32 are on the SAME WiFi network")
        print(f"  4. Try: python communicator.py <ESP32_IP_FROM_SERIAL>")
        print(f"  5. Try opening http://<ESP32_IP>/ in your browser")