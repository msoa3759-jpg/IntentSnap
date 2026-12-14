"""Drive the robot by keyboard WITHOUT camera/voice. Wheels OFF the ground first!"""
import time, json
from config import Config
from robot_controller import RobotController
cfg = Config(); cfg.mode = "physical"
r = RobotController(cfg)
if not r.connected:
    print("NOT CONNECTED:", r.error); input("Press Enter..."); raise SystemExit
print("Connected. Keys: f=forward  l=left  r=right  s=stop(show yaw)  q=quit   (each move lasts 1 second). Keep the robot still 1 s after power-on.")
while True:
    k = input("> ").strip().lower()
    if k == "q": break
    m = {"f": "FORWARD", "l": "LEFT", "r": "RIGHT", "s": "STOP"}.get(k)
    if not m: continue
    t = time.time()
    while time.time() - t < (1.0 if m != "STOP" else 0.2):
        r.send(m); time.sleep(0.1)
    r.send("STOP")
    j = r.reader.latest_json if r.reader else {}
    if j: print(f"distance: {j.get('distance_cm')} cm   yaw: {j.get('yaw')} deg   gyro working: {'YES' if j.get('gyro') else 'NO (open loop)'}")
    else: print("no telemetry received (normal over Wi-Fi: the stock ELEGOO module may not send it back)")
r.close()
