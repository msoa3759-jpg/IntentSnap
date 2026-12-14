from serial.tools import list_ports
ports = list(list_ports.comports())
print("Serial ports found:" if ports else "NO serial ports found - is the robot plugged in by USB and switched ON?")
for p in ports: print(f"  {p.device}  -  {p.description}")
print("\nThe ELEGOO robot usually shows as 'USB-SERIAL CH340' or 'Arduino Uno'.")
print("Put that COM name in config.py (serial_port).")
input("\nPress Enter to close...")
