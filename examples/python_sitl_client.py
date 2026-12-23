# -*- coding: utf-8 -*-
"""
Example external Python SITL autopilot client for CODE UAV TO PASS.
Run CODE UAV TO PASS -> Settings (or Lab) -> enable SITL UDP Bridge, then run:
    python examples/python_sitl_client.py
Uses only Python standard library sockets.
"""

import json
import socket
import time

CMD_ADDR = ("127.0.0.1", 14551)
TEL_PORT = 14552


def send_cmd(sock: socket.socket, payload: dict):
    sock.sendto(json.dumps(payload).encode("utf-8"), CMD_ADDR)
    print("TX ->", payload)


def main():
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", TEL_PORT))
    rx.settimeout(2.0)
    try:
        send_cmd(tx, {"cmd": "QUICK_TAKEOFF", "alt": 18.0})
        t0 = time.monotonic()
        while time.monotonic() - t0 < 8.0:
            try:
                data, _ = rx.recvfrom(4096)
                tel = json.loads(data.decode("utf-8"))
                print(f"RX <- mode={tel['mode']} pos=({tel['x_m']:.1f}, {tel['y_m']:.1f}, {tel['z_m']:.1f}m) soc={tel['soc_pct']}%")
            except socket.timeout:
                print("Waiting for CODE UAV TO PASS telemetry on 127.0.0.1:14552...")
        send_cmd(tx, {"cmd": "GOTO", "x": 340.0, "y": 225.0, "alt": 20.0})
        time.sleep(3.0)
        send_cmd(tx, {"cmd": "RTL"})
    finally:
        tx.close()
        rx.close()


if __name__ == "__main__":
    main()
