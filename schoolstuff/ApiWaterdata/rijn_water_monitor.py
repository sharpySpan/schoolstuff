"""
Multi-River Water Level Monitor -> ESP32 Motor Controller  (40-motor edition)
=============================================================================
Fetches live water levels from Dutch rivers via Rijkswaterstaat (ddlpy)
and drives up to 40 relay motors via an ESP32.

Motors are arranged in a configurable grid.  Each motor has:
  - a threshold (0–1200 cm NAP) — the level at which it activates
  - a side label ("water" or "land") — purely for display / physical meaning

Only CONNECTED_MOTORS are actually used; the rest are defined but skipped.
Edit MOTORS below (or use the interactive config builder) to set up your rig.

Usage:
  python rijn_water_monitor.py            -> live API + real ESP32
  python rijn_water_monitor.py --demo     -> oscillating fake levels, no ESP needed
  python rijn_water_monitor.py --mock     -> live API, prints instead of serial
  python rijn_water_monitor.py --diagnose -> show which stations match the API
  python rijn_water_monitor.py --port /dev/tty.usbserial-XXXX
"""

import argparse
import math
import sys
import time
import logging
from typing import Optional
from datetime import datetime, timedelta

import pandas as pd
import ddlpy

try:
    import serial
    import serial.tools.list_ports
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

# ─── MOTOR CONFIGURATION ──────────────────────────────────────────────────────
#
# Define all 40 motor slots here.
# Each entry:
#   label     - unique name sent to ESP32 (e.g. "M01")
#   row / col - physical position in your relay grid
#   side      - "water" or "land" (visual only — your physical label)
#   threshold - water level in cm NAP at which this motor activates (0–1200)
#   connected - set to False to skip a motor that isn't wired up yet
#
# Thresholds are evenly spaced by default (0 → 1200 in 40 steps ≈ 30.8 cm each).
# Adjust any threshold individually to suit your installation.
#
# TIP: Use the interactive config builder in Claude to visually edit this list,
# then paste the exported snippet here.

def _make_motors(total=40, cols=5, connected=10):
    """Generate the default 40-motor config. Edit individual entries as needed."""
    motors = []
    step = 1200 / (total - 1)
    for i in range(total):
        row = i // cols
        col = i % cols
        motors.append({
            "label":     f"M{i+1:02d}",
            "row":       row,
            "col":       col,
            "side":      "water" if col % 2 == 0 else "land",
            "threshold": round(i * step),
            "connected": i < connected,
        })
    return motors

MOTORS = _make_motors(total=40, cols=5, connected=10)

# ─── GRID LAYOUT ──────────────────────────────────────────────────────────────

GRID_COLS = 5     # how many columns in your physical relay grid
TOTAL_MOTORS = 40

# ─── STATIONS ─────────────────────────────────────────────────────────────────

MONITOR_STATIONS = [
    "lobith.bovenrijn.haven", "lobith.bovenrijn.tolkamer",
    "arnhem.nederrijn", "huissen.nederrijn",
    "amerongen.boven", "amerongen.beneden",
    "nijmegen.waal", "tiel.waal", "tiel.sluis.waal",
    "andel.waal", "sintandries.waalboven", "sintandries.waalbeneden",
    "almen", "zutphen", "deventer", "olst", "wijhe", "katerveer.beneden",
    "borgharen.boven", "borgharen.beneden", "maasbracht",
    "belfeld.boven", "arcen", "boxmeer", "beugen",
    "megen.maas", "andel.maas", "sintandries.maas", "shertogenbosch.empel.maas",
    "culemborg", "amerongen.eckenwiel", "schoonhoven", "vreeswijk.beneden",
    "dordrecht.oudemaas.benedenmerwede", "alblasserdam", "alblasserdam.pijlstoep",
    "benedenleeuwen", "bovenleeuwen",
    "amsterdam.surinamekade", "amsterdam.schellingwouderbrug",
    "gouda",
    "harlingen.waddenzee", "delfzijl",
    "ijmuiden.buitenhaven", "ijmuiden.semafoor", "ijmuiden.havenhoofd.zuid",
]

STATION_NAMES = {
    "lobith.bovenrijn.haven":            "Lobith — Haven",
    "lobith.bovenrijn.tolkamer":         "Lobith — Tolkamer",
    "arnhem.nederrijn":                  "Arnhem",
    "huissen.nederrijn":                 "Huissen",
    "amerongen.boven":                   "Amerongen — Boven",
    "amerongen.beneden":                 "Amerongen — Beneden",
    "nijmegen.waal":                     "Nijmegen",
    "tiel.waal":                         "Tiel",
    "tiel.sluis.waal":                   "Tiel — Sluis",
    "andel.waal":                        "Andel (Waal)",
    "sintandries.waalboven":             "Sint Andries — Boven (Waal)",
    "sintandries.waalbeneden":           "Sint Andries — Beneden (Waal)",
    "almen":                             "Almen",
    "zutphen":                           "Zutphen",
    "deventer":                          "Deventer",
    "olst":                              "Olst",
    "wijhe":                             "Wijhe",
    "katerveer.beneden":                 "Katerveer",
    "borgharen.boven":                   "Borgharen — Boven",
    "borgharen.beneden":                 "Borgharen — Beneden",
    "maasbracht":                        "Maasbracht",
    "belfeld.boven":                     "Belfeld",
    "arcen":                             "Arcen",
    "boxmeer":                           "Boxmeer",
    "beugen":                            "Beugen",
    "megen.maas":                        "Megen",
    "andel.maas":                        "Andel (Maas)",
    "sintandries.maas":                  "Sint Andries (Maas)",
    "shertogenbosch.empel.maas":         "Den Bosch — Empel",
    "culemborg":                         "Culemborg",
    "amerongen.eckenwiel":               "Amerongen — Eckenwiel",
    "schoonhoven":                       "Schoonhoven",
    "vreeswijk.beneden":                 "Vreeswijk",
    "dordrecht.oudemaas.benedenmerwede": "Dordrecht",
    "alblasserdam":                      "Alblasserdam",
    "alblasserdam.pijlstoep":            "Alblasserdam — Pijlstoep",
    "benedenleeuwen":                    "Beneden-Leeuwen",
    "bovenleeuwen":                      "Boven-Leeuwen",
    "amsterdam.surinamekade":            "Amsterdam — Surinamekade",
    "amsterdam.schellingwouderbrug":     "Amsterdam — Schellingwouderbrug",
    "gouda":                             "Gouda",
    "harlingen.waddenzee":               "Harlingen",
    "delfzijl":                          "Delfzijl",
    "ijmuiden.buitenhaven":              "IJmuiden — Buitenhaven",
    "ijmuiden.semafoor":                 "IJmuiden — Semafoor",
    "ijmuiden.havenhoofd.zuid":          "IJmuiden — Havenhoofd Zuid",
}

STATION_RIVER = {
    "lobith.bovenrijn.haven":            "Bovenrijn",
    "lobith.bovenrijn.tolkamer":         "Bovenrijn",
    "arnhem.nederrijn":                  "Nederrijn",
    "huissen.nederrijn":                 "Nederrijn",
    "amerongen.boven":                   "Nederrijn",
    "amerongen.beneden":                 "Nederrijn",
    "nijmegen.waal":                     "Waal",
    "tiel.waal":                         "Waal",
    "tiel.sluis.waal":                   "Waal",
    "andel.waal":                        "Waal",
    "sintandries.waalboven":             "Waal",
    "sintandries.waalbeneden":           "Waal",
    "almen":                             "IJssel",
    "zutphen":                           "IJssel",
    "deventer":                          "IJssel",
    "olst":                              "IJssel",
    "wijhe":                             "IJssel",
    "katerveer.beneden":                 "IJssel",
    "borgharen.boven":                   "Maas",
    "borgharen.beneden":                 "Maas",
    "maasbracht":                        "Maas",
    "belfeld.boven":                     "Maas",
    "arcen":                             "Maas",
    "boxmeer":                           "Maas",
    "beugen":                            "Maas",
    "megen.maas":                        "Maas",
    "andel.maas":                        "Maas",
    "sintandries.maas":                  "Maas",
    "shertogenbosch.empel.maas":         "Maas",
    "culemborg":                         "Lek",
    "amerongen.eckenwiel":               "Lek",
    "schoonhoven":                       "Lek",
    "vreeswijk.beneden":                 "Lek",
    "dordrecht.oudemaas.benedenmerwede": "Delta",
    "alblasserdam":                      "Delta",
    "alblasserdam.pijlstoep":            "Delta",
    "benedenleeuwen":                    "Delta",
    "bovenleeuwen":                      "Delta",
    "amsterdam.surinamekade":            "Amsterdam",
    "amsterdam.schellingwouderbrug":     "Amsterdam",
    "gouda":                             "Hollandse IJssel",
    "harlingen.waddenzee":               "Waddenzee",
    "delfzijl":                          "Eems",
    "ijmuiden.buitenhaven":              "Noordzee",
    "ijmuiden.semafoor":                 "Noordzee",
    "ijmuiden.havenhoofd.zuid":          "Noordzee",
}

SERIAL_PORT        = None
SERIAL_BAUD        = 115200
STATION_DISPLAY_S  = 30
API_REFRESH_CYCLES = 4

logging.getLogger("ddlpy").setLevel(logging.WARNING)

# ─── HELPERS ──────────────────────────────────────────────────────────────────

def alert_label(level: float) -> str:
    if level >= 1100: return "[E] EMERGENCY"
    if level >= 900:  return "[H] HIGH ALERT"
    if level >= 700:  return "[A] ELEVATED"
    if level >= 400:  return "[W] WATCH"
    return "[N] NORMAL"


def connected_motors():
    """Return only motors with connected=True, sorted by threshold."""
    return [m for m in MOTORS if m.get("connected", True)]


def get_motor_states(level_cm: float) -> dict:
    """Return {label: bool} for every connected motor."""
    return {m["label"]: level_cm >= m["threshold"] for m in connected_motors()}

# ─── DISPLAY ──────────────────────────────────────────────────────────────────

def print_motor_grid(station: str, level_cm: float, states: dict, slot: int, total: int):
    """Print a 2D relay grid showing which motors are active."""
    river = STATION_RIVER.get(station, "")
    name  = STATION_NAMES.get(station, station)

    cms = connected_motors()
    active_count = sum(1 for m in cms if states.get(m["label"]))

    print(f"\n  Station [{slot:02d}/{total:02d}]  {river:16s}  {name}")
    print(f"  Water level : {int(level_cm)} cm NAP  |  {alert_label(level_cm)}")
    print(f"  Motors active: {active_count}/{len(cms)}")

    # Build a row→col lookup
    grid: dict[tuple, dict] = {}
    for m in cms:
        grid[(m["row"], m["col"])] = m

    if not grid:
        print("  (no motors connected)")
        return

    max_row = max(r for r, c in grid) + 1
    max_col = max(c for r, c in grid) + 1
    cell_w  = 14

    header = "  +" + (("-" * cell_w + "+") * max_col)
    print(header)
    for r in range(max_row):
        row_cells = ""
        for c in range(max_col):
            m = grid.get((r, c))
            if m:
                on  = states.get(m["label"], False)
                tag = "[ON] " if on else "[off]"
                row_cells += f" {m['label']}({m['side'][:1].upper()}) {tag}|"
            else:
                row_cells += " " * cell_w + "|"
        print(f"  |{row_cells}")
        print(header)

    # Side legend
    sides = sorted({m["side"] for m in cms})
    print("  Legend: " + "  ".join(f"{s[0].upper()}={s}" for s in sides))


def print_river_table(river_data: dict):
    total = len(MONITOR_STATIONS)
    found = sum(1 for s in MONITOR_STATIONS if river_data.get(s))
    print(f"\n  +================================================================+")
    print(f"  |  WATER LEVELS — DUTCH RIVERS  ({found}/{total} stations OK)           |")
    print(f"  +=========================+===========+=======+==================+")
    print(f"  | Station                 | River     | Level | Alert            |")
    print(f"  +=========================+===========+=======+==================+")

    current_river = None
    for station in MONITOR_STATIONS:
        river = STATION_RIVER.get(station, "")
        if river != current_river:
            current_river = river
            print(f"  | {('-- ' + river + ' --'):23s}|           |       |                  |")
        data  = river_data.get(station)
        short = STATION_NAMES.get(station, station)[:23]
        if data:
            lv = data["level"]
            print(f"  | {short:23s}| {river:9s} | {int(lv):5d} | {alert_label(lv):16s} |")
        else:
            print(f"  | {short:23s}| {river:9s} |   --- | no data          |")
    print(f"  +=========================+===========+=======+==================+")

# ─── DDL API ──────────────────────────────────────────────────────────────────

def get_water_levels_for_stations() -> dict:
    result = {}
    print("[DDL] Fetching from Rijkswaterstaat...")
    try:
        locations = ddlpy.locations()
        selected = locations.loc[
            locations.index.isin(MONITOR_STATIONS)
            & (locations["ProcesType"] == "meting")
            & (locations["Grootheid.Code"] == "WATHTE")
            & (locations["Hoedanigheid.Code"] == "NAP")
        ]
        selected = selected[~selected.index.duplicated(keep="first")]
        matched  = set(selected.index.tolist())
        missing  = [s for s in MONITOR_STATIONS if s not in matched]
        if missing:
            print(f"[DDL] Not matched ({len(missing)}): {', '.join(missing)}")

        end   = datetime.now()
        start = end - timedelta(days=7)

        for idx, row in selected.iterrows():
            try:
                m = ddlpy.measurements(row, start_date=start, end_date=end)
                if not m.empty:
                    val = m.iloc[-1]["Meetwaarde.Waarde_Numeriek"]
                    if pd.notna(val):
                        result[idx] = {"level": float(val), "timestamp": str(m.index[-1])}
                        print(f"[DDL] OK  {idx:45s} {val:7.1f} cm")
                    else:
                        result[idx] = None
                else:
                    result[idx] = None
            except Exception as e:
                print(f"[DDL] ERR {idx}: {e}")
                result[idx] = None
    except Exception as e:
        print(f"[DDL] Location fetch error: {e}")
    return result


def diagnose():
    print("[Diagnose] Loading all DDL locations...")
    locations = ddlpy.locations()
    print(f"\n{'Station':<45} {'Matched':<8} {'ProcesType':<12} {'Grootheid':<12} {'Hoedanigheid'}")
    print("-" * 100)
    for station in MONITOR_STATIONS:
        rows = locations.loc[locations.index == station] if station in locations.index else pd.DataFrame()
        if rows.empty:
            print(f"{station:<45} MISSING")
        else:
            for _, r in rows.iterrows():
                match = (
                    r.get("ProcesType") == "meting"
                    and r.get("Grootheid.Code") == "WATHTE"
                    and r.get("Hoedanigheid.Code") == "NAP"
                )
                tag = "OK " if match else "---"
                print(f"{station:<45} {tag:<8} "
                      f"{r.get('ProcesType','?'):<12} "
                      f"{r.get('Grootheid.Code','?'):<12} "
                      f"{r.get('Hoedanigheid.Code','?')}")

# ─── SERIAL ───────────────────────────────────────────────────────────────────

def find_serial_port() -> Optional[str]:
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        return None
    preferred_paths    = ("/dev/tty.usb", "/dev/tty.SLAB", "/dev/tty.wch",
                          "/dev/tty.CP", "/dev/ttyUSB")
    preferred_keywords = ("cp210", "ch340", "ftdi", "usb serial", "silicon labs", "esp32")
    for p in ports:
        dev  = (p.device or "").lower()
        desc = (p.description or "").lower()
        if dev.startswith(preferred_paths) or any(k in desc for k in preferred_keywords):
            print(f"[Serial] Auto-detected: {p.device} - {p.description}")
            return p.device
    for p in ports:
        if "bluetooth" not in (p.description or "").lower():
            print(f"[Serial] Fallback: {p.device} - {p.description}")
            return p.device
    return ports[0].device


def send_to_esp32(ser, level_cm: float):
    """Send the water level; the ESP32 handles all motor threshold logic."""
    msg = f"WATER:{int(round(level_cm))}\n"
    ser.write(msg.encode("ascii"))
    ser.flush()
    print(f"[Serial] Sent >> {msg.strip()}")

# ─── DEMO ─────────────────────────────────────────────────────────────────────

def demo_levels(t: float) -> dict:
    result = {}
    for i, station in enumerate(MONITOR_STATIONS):
        # oscillate across the full 0–1200 range
        level = 600 + math.sin(t + i * 0.7) * 500 + math.sin((t + i) * 2.1) * 100
        level = max(0.0, min(1200.0, level))
        result[station] = {"level": level, "timestamp": datetime.now().isoformat()}
    return result

# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo",     action="store_true")
    parser.add_argument("--mock",     action="store_true")
    parser.add_argument("--verbose",  action="store_true")
    parser.add_argument("--diagnose", action="store_true")
    parser.add_argument("--port",     type=str)
    args = parser.parse_args()

    if args.diagnose:
        diagnose()
        return

    if args.verbose:
        logging.getLogger("ddlpy").setLevel(logging.DEBUG)

    cms = connected_motors()
    print(f"[Config] {len(cms)}/{TOTAL_MOTORS} motors connected.")
    print(f"[Config] Thresholds: {cms[0]['threshold']} cm → {cms[-1]['threshold']} cm")
    for m in cms:
        print(f"         {m['label']:5s} row={m['row']} col={m['col']} side={m['side']:5s} threshold={m['threshold']:4d} cm")

    use_serial = not args.demo and not args.mock
    ser = None
    if use_serial:
        if not SERIAL_AVAILABLE:
            print("pyserial missing: pip install pyserial")
            sys.exit(1)
        port = args.port or SERIAL_PORT or find_serial_port()
        if not port:
            print("No serial port found.")
            sys.exit(1)
        ser = serial.Serial(port, SERIAL_BAUD, timeout=2)
        time.sleep(2)
        print(f"[Serial] Connected: {port}")

    t = 0.0
    rotation_count = 0
    total = len(MONITOR_STATIONS)

    print(f"\n[Monitor] {total} stations | {STATION_DISPLAY_S}s per station")
    print(f"[Monitor] Full rotation ≈ {total * STATION_DISPLAY_S // 60}m {total * STATION_DISPLAY_S % 60}s")
    print("[Monitor] Fetching initial water levels...")

    river_data = demo_levels(t) if args.demo else get_water_levels_for_stations()
    t += 0.35
    print_river_table(river_data)

    def active_stations(data):
        return [s for s in MONITOR_STATIONS if data.get(s)]

    active = active_stations(river_data)
    print(f"[Monitor] {len(active)}/{total} stations have data.")

    station_index = 0

    try:
        while True:
            if not active:
                print("[Monitor] No stations with data. Retrying in 60s...")
                time.sleep(60)
                river_data = demo_levels(t) if args.demo else get_water_levels_for_stations()
                t += 0.35
                active = active_stations(river_data)
                print_river_table(river_data)
                continue

            station = active[station_index]
            data    = river_data[station]
            level   = data["level"]
            states  = get_motor_states(level)
            print_motor_grid(station, level, states, station_index + 1, len(active))

            if use_serial:
                send_to_esp32(ser, level)
            else:
                print(f"[Mock] Would send WATER:{int(level)}")

            station_index += 1

            if station_index >= len(active):
                station_index   = 0
                rotation_count += 1
                if rotation_count % API_REFRESH_CYCLES == 0:
                    print(f"\n[Monitor] {rotation_count} rotations — refreshing API data...")
                    river_data = demo_levels(t) if args.demo else get_water_levels_for_stations()
                    t += 0.35
                    print_river_table(river_data)
                    active = active_stations(river_data)
                else:
                    left = API_REFRESH_CYCLES - (rotation_count % API_REFRESH_CYCLES)
                    print(f"\n[Monitor] Rotation {rotation_count} done. Refresh in {left} rotation(s).")

            print(f"  Next station in {STATION_DISPLAY_S}s...\n")
            time.sleep(STATION_DISPLAY_S)

    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        if ser:
            ser.close()


if __name__ == "__main__":
    main()