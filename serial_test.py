import serial
import time

PORT = "COM3"

try:
    ser = serial.Serial()
    ser.port = PORT
    ser.baudrate = 115200
    ser.timeout = 1
    ser.open()

    print("SUCCESS: Opened", PORT)
    time.sleep(2)

    ser.write(b"FORWARD\n")
    print("Sent: FORWARD")

    time.sleep(3)

    ser.write(b"STOP\n")
    print("Sent: STOP")

    ser.close()
    print("Test finished")

except Exception as e:
    print("ERROR:", repr(e))

input("Press Enter to close...")