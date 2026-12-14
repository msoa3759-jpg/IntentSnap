# Upload this file to CyberPi using mBlock/Makeblock software.
# It receives JSON commands from the laptop over USB serial and returns
# ultrasonic distance readings as JSON lines.
import json,time
from cyberpi import ultrasonic,motor
import serial

SPEED=40
TURN=35

def drive(cmd):
    if cmd=="forward": motor.move(SPEED,SPEED)
    elif cmd=="left": motor.move(-TURN,TURN)
    elif cmd=="right": motor.move(TURN,-TURN)
    else: motor.stop()

while True:
    line=serial.readline()
    if line:
        try:
            data=json.loads(line)
            drive(str(data.get("cmd","stop")).lower())
        except Exception:
            drive("stop")
    try:
        d=ultrasonic.get_distance()
        print(json.dumps({"distance_cm":d}))
    except Exception:
        print(json.dumps({"distance_cm":None}))
    time.sleep(0.05)
