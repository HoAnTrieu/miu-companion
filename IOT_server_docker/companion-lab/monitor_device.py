"""Bounded local serial check; opening COM6 may reset ESP32."""
import argparse
import time

import serial


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="COM6")
    parser.add_argument("--seconds", type=int, default=90)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 300:
        parser.error("seconds must be in 1..300")
    with serial.Serial(args.port, 115200, timeout=1) as device, open(
            args.output, "w", encoding="utf-8") as log:
        print(f"Serial monitor started on {args.port}; opening port can reset ESP32.", flush=True)
        stop = time.monotonic() + args.seconds
        while time.monotonic() < stop:
            line = device.readline()
            if line:
                text = line.decode("utf-8", errors="backslashreplace").rstrip()
                log.write(text + "\n")
                log.flush()
                print(text.encode("ascii", "backslashreplace").decode("ascii"), flush=True)


if __name__ == "__main__":
    main()
