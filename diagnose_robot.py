"""Finds out exactly why the laptop cannot connect to the robot. Run diagnose_robot.bat while on the ROBOT's Wi-Fi."""
import socket, subprocess, sys, time, re, urllib.request
from config import Config
c = Config(); host, port = c.wifi_host, c.wifi_port
print(f"Checking the robot at {host}:{port}\n")

def step(name, ok, tip=""):
    print(("[ OK ] " if ok else "[FAIL] ") + name)
    if not ok and tip: print("       -> " + tip)
    return ok

# 1) laptop has an address on the robot network
try: out = subprocess.run(["ipconfig"], capture_output=True, text=True).stdout
except Exception: out = ""
ips = re.findall(r"IPv4[^:]*:\s*([\d.]+)", out)
on_net = [i for i in ips if i.startswith(host.rsplit(".", 1)[0] + ".")]
print("Laptop addresses:", ", ".join(ips) or "unknown")
step("Laptop is on the robot's network (address starts with %s.)" % host.rsplit(".", 1)[0], bool(on_net) or not ips,
     "Join the Wi-Fi called ELEGOO-xxxxxx (not your home Wi-Fi), then run this again.")

# 2) module answers on the web page / camera port
def http(url):
    try:
        with urllib.request.urlopen(url, timeout=3) as r: r.read(200); return True
    except Exception as e: return isinstance(e, urllib.error.HTTPError)
step("Robot camera module answers on http://%s/" % host, http("http://%s/" % host),
     "Car off, wrong Wi-Fi, or the ESP32 module is not running. Restart the car, wait 20 s, rejoin its Wi-Fi.")

# 3) the control port
s = socket.socket(); s.settimeout(4); err = ""
try: s.connect((host, port)); opened = True
except Exception as e: opened = False; err = str(e)
step(f"Control port {port} accepts a connection", opened,
     "Something else holds the car's single connection (CLOSE the ELEGOO phone app and any other Python/app window), or the car must be restarted. Error: " + err)
if opened:
    # 4) does it talk to us?
    s.settimeout(0.5); got = b""; t = time.time()
    while time.time() - t < 6:
        try:
            d = s.recv(512)
            if d == b"": break
            got += d
            if b"Heartbeat" in d: s.sendall(b"{Heartbeat}")
        except socket.timeout: pass
        except Exception: break
    txt = got.decode(errors="ignore")
    print("Received from the car:", repr(txt[:200]) if txt else "(nothing)")
    step("Car sends heartbeat/telemetry", bool(txt),
         "Connected but silent. The ESP32 may be running the wrong firmware, or the Arduino shield switch is on the wrong side (Cam/Upload).")
    s.close()
print("\nSend a photo or copy of this whole window to Claude if something says FAIL.")
