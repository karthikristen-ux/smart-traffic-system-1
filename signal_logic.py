import time
import threading

# ── Configuration ──
NUM_ROADS        = 4
MIN_GREEN_TIME   = 10   # seconds — minimum green per road
MAX_GREEN_TIME   = 60   # seconds — maximum green per road
TOTAL_CYCLE_TIME = 120  # seconds — total cycle across all 4 roads
CONGESTION_LIMIT = 10   # vehicles — threshold to trigger congestion alert
YELLOW_TIME      = 3    # seconds — yellow light duration
CYCLE_INTERVAL   = 1    # seconds — how often we re-evaluate

# Road names
ROAD_NAMES = ["North", "East", "South", "West"]

# ── State ──
_lock = threading.Lock()

current_green_road    = 0
ambulance_override    = False
ambulance_road        = -1
ambulance_type        = ""
manual_override       = False
manual_green_road     = 0
all_red_override      = False
green_times           = [30, 30, 30, 30]
vehicle_counts        = [0, 0, 0, 0]
congestion_alerts     = [False, False, False, False]
signal_state          = ["green", "red", "red", "red"]

# Cycling state
_last_switch_time     = time.time()
_current_green_start  = time.time()


def compute_green_times(counts):
    """
    Computes proportional green time for each road based on vehicle count.
    """
    total = sum(counts)
    if total == 0:
        equal = TOTAL_CYCLE_TIME // NUM_ROADS
        return [equal] * NUM_ROADS

    times = []
    for c in counts:
        t = int((c / total) * TOTAL_CYCLE_TIME)
        t = max(t, MIN_GREEN_TIME)
        t = min(t, MAX_GREEN_TIME)
        times.append(t)
    return times


def check_congestion(counts):
    """
    Checks if any road exceeds the congestion threshold.
    """
    global congestion_alerts
    congested = []
    for i, c in enumerate(counts):
        if c >= CONGESTION_LIMIT:
            congested.append(i)
            if not congestion_alerts[i]:
                congestion_alerts[i] = True
                print(f"[ALERT] ⚠ Congestion on {ROAD_NAMES[i]} road! ({c} vehicles)")
        else:
            congestion_alerts[i] = False
    return congested


def set_ambulance_override(road_index, etype="ambulance"):
    """Activates ambulance/emergency override for the given road."""
    global ambulance_override, ambulance_road, ambulance_type
    with _lock:
        ambulance_override = True
        ambulance_road = road_index
        ambulance_type = etype
    print(f"[EMERGENCY] 🚨 {etype.upper()} detected on {ROAD_NAMES[road_index]}! Override → GREEN")


def clear_ambulance_override():
    """Clears ambulance override and resumes normal operation."""
    global ambulance_override, ambulance_road, ambulance_type
    with _lock:
        ambulance_override = False
        ambulance_road = -1
        ambulance_type = ""
    print("[INFO] Emergency cleared. Resuming normal signal cycle.")


def set_manual_override(road_index):
    """Activates manual override for the given road."""
    global manual_override, manual_green_road
    with _lock:
        manual_override = True
        manual_green_road = road_index
    print(f"[MANUAL] Manual override: {ROAD_NAMES[road_index]} set to GREEN.")


def clear_manual_override():
    """Clears manual override and resumes auto mode."""
    global manual_override, all_red_override
    with _lock:
        manual_override = False
        all_red_override = False
    print("[INFO] Manual override cleared. Resuming auto mode.")

def set_all_red_override():
    """Forces all signals to red."""
    global all_red_override, manual_override
    with _lock:
        all_red_override = True
        manual_override = False
    print("[MANUAL] ALL RED override activated.")


def _compute_signal_state():
    """Computes the current signal state based on all overrides and cycling."""
    global signal_state
    state = ["red"] * NUM_ROADS

    if all_red_override:
        pass # state is already all red
    elif ambulance_override and 0 <= ambulance_road < NUM_ROADS:
        state[ambulance_road] = "green"
    elif manual_override and 0 <= manual_green_road < NUM_ROADS:
        state[manual_green_road] = "green"
    else:
        state[current_green_road] = "green"

    signal_state = state
    return state


def update(counts, ambulance_flags, emergency_types=None):
    """
    Main update function — called every processing cycle.
    Takes vehicle counts and ambulance flags from detector.
    Returns current signal state.
    """
    global vehicle_counts, green_times, current_green_road
    global _last_switch_time, _current_green_start

    vehicle_counts = counts[:]

    # Check emergency vehicles on any road
    for i, flag in enumerate(ambulance_flags):
        if flag:
            etype = "ambulance"
            if emergency_types and i < len(emergency_types) and emergency_types[i]:
                etype = emergency_types[i]
            set_ambulance_override(i, etype)
            return _compute_signal_state()

    # Clear ambulance if no longer detected
    if ambulance_override:
        clear_ambulance_override()

    # Check congestion
    check_congestion(counts)

    # Compute green times
    green_times = compute_green_times(counts)

    # Auto-cycle: switch to next road when green time expires
    now = time.time()
    elapsed = now - _current_green_start
    current_allotted = green_times[current_green_road]

    if elapsed >= current_allotted and not manual_override and not all_red_override:
        current_green_road = (current_green_road + 1) % NUM_ROADS
        _current_green_start = now
        _last_switch_time = now
        print(f"[SIGNAL] Cycling → {ROAD_NAMES[current_green_road]} GREEN "
              f"(allotted {green_times[current_green_road]}s)")

    return _compute_signal_state()


def get_status():
    """Returns full system status as a dictionary for dashboard."""
    with _lock:
        return {
            "current_green_road": current_green_road,
            "road_names": ROAD_NAMES,
            "green_times": green_times[:],
            "vehicle_counts": vehicle_counts[:],
            "ambulance_override": ambulance_override,
            "ambulance_road": ambulance_road,
            "ambulance_type": ambulance_type,
            "manual_override": manual_override,
            "congestion_alerts": congestion_alerts[:],
            "signal_state": signal_state[:]
        }


def get_signal_state():
    """Returns the signal state list."""
    return signal_state[:]


# ── Test ──
if __name__ == "__main__":
    print("=" * 50)
    print("  SIGNAL LOGIC TEST")
    print("=" * 50)

    test_scenarios = [
        ([5, 2, 8, 1],  [False, False, False, False], "Normal traffic"),
        ([3, 0, 12, 4], [False, False, False, False], "Congestion on South"),
        ([2, 6, 3, 1],  [False, True,  False, False], "Ambulance on East"),
        ([7, 3, 5, 9],  [False, False, False, False], "Heavy West traffic"),
    ]

    for counts, amb_flags, description in test_scenarios:
        print(f"\n--- {description} ---")
        state = update(counts, amb_flags)
        status = get_status()
        print(f"  Counts : {counts}")
        print(f"  Signals: {dict(zip(ROAD_NAMES, state))}")
        print(f"  Green times: {dict(zip(ROAD_NAMES, green_times))}")
        time.sleep(0.5)