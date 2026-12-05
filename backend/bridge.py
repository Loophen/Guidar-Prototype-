"""Bridge between the Python backend and the Arduino over USB serial.

Every 0.5 s it asks the server what the device should show and sends one
line to the Arduino:   A,<arrow -180..180>,<distance m>,<beep ms>\n
Arrived is sent as:    A,0,0,-1\n

Usage:  python3 backend/bridge.py COM3            (Windows)
        python3 backend/bridge.py /dev/ttyUSB0    (Linux/Mac)
        python3 backend/bridge.py --dry-run       (no Arduino, prints frames)

Needs pyserial for real hardware:  pip install pyserial
"""
import json
import os
import ssl
import sys
import time
import urllib.request

# If the server runs with HTTPS=1, start the bridge with BRIDGE_URL=https://localhost:8000
SERVER = os.environ.get("BRIDGE_URL", "http://localhost:8000")
# the server is on this same computer with a self-signed certificate, so don't verify it
_CTX = ssl._create_unverified_context() if SERVER.startswith("https") else None


def frame_line(frame):
    if frame.get("error"):
        return None
    if frame.get("arrived"):
        return "A,0,0,-1\n"
    return f"A,{frame['arrow']},{frame['distance_m']},{frame['beep_ms']}\n"


def main():
    args = sys.argv[1:]
    dry = "--dry-run" in args or not args
    port = next((a for a in args if not a.startswith("--")), None)
    ser = None
    if not dry:
        try:
            import serial
        except ImportError:
            sys.exit("pyserial missing: pip install pyserial (or use --dry-run)")
        ser = serial.Serial(port, 9600, timeout=1)
        time.sleep(2)  # Arduino resets when the port opens
    while True:
        try:
            with urllib.request.urlopen(SERVER + "/api/device-frame", timeout=2, context=_CTX) as r:
                line = frame_line(json.load(r))
        except OSError as e:
            print("server not reachable:", e)
            line = None
        if line:
            if ser:
                ser.write(line.encode())
            else:
                print("would send:", line.strip())
        time.sleep(0.5)


if __name__ == "__main__":
    main()
