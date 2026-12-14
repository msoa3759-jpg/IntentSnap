import json, time, threading, socket

class TcpLink:
    """Makes the Wi-Fi socket to the ELEGOO camera module (ESP32) look like a serial port.
    The ESP32 passes our bytes on to the Arduino. It also sends '{Heartbeat}' about once a
    second and DISCONNECTS (and stops the car) if we do not answer with '{Heartbeat}'."""
    def __init__(self, host, port, timeout=5.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(0.2)
        try: self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except Exception: pass
        self.buf = ""; self.lock = threading.Lock(); self.last_hb = 0.0
    def write(self, data):
        with self.lock: self.sock.sendall(data)
    def readline(self):
        """Returns one telemetry message ({"distance_cm":...}) or b"" if nothing yet."""
        try: chunk = self.sock.recv(512)
        except socket.timeout: chunk = None
        if chunk == b"": raise ConnectionError("robot closed the connection")
        if chunk: self.buf += chunk.decode(errors="ignore")
        while True:
            end = self.buf.find("}")
            if end < 0:
                if len(self.buf) > 2000: self.buf = ""
                return b""
            start = self.buf.find("{")
            msg = self.buf[start:end + 1] if 0 <= start < end else ""
            self.buf = self.buf[end + 1:]
            if "Heartbeat" in msg:                                  # keep the connection alive,
                if time.time() - self.last_hb >= 0.4:               # but at most ~2/s: the module may echo our
                    self.last_hb = time.time(); self.write(b"{Heartbeat}")   # reply back, which must not ping-pong forever
            elif "distance_cm" in msg: return (msg + "\n").encode()
            # anything else = the ESP32 echoing our own commands: ignore
    def close(self):
        try: self.sock.close()
        except Exception: pass

class SerialReader:
    def __init__(self, ser, on_lost=None):
        self.ser = ser; self.latest_json = {}; self.running = True; self.last_rx = 0.0; self.on_lost = on_lost
        threading.Thread(target=self._loop, daemon=True).start()
    def _loop(self):
        while self.running:
            try:
                line = self.ser.readline()
                if line:
                    try:
                        d = json.loads(line.decode().strip())
                        if isinstance(d, dict) and "distance_cm" in d:    # only robot telemetry
                            self.latest_json = d; self.last_rx = time.time()
                    except Exception: pass
            except ConnectionError as e:                           # the car closed the Wi-Fi link
                self.running = False
                if self.on_lost: self.on_lost(str(e))
            except Exception: time.sleep(0.1)

class RobotController:
    def __init__(self, cfg):
        self.cfg = cfg; self.ser = None; self.reader = None; self.connected = False
        self.current_movement = "STOP"; self.mode = cfg.mode; self.error = ""
        self.wifi = getattr(cfg, "link", "usb") == "wifi"
        self._last_move = "STOP"; self._seq = 0
        if cfg.mode == "physical": self._connect()
    def _connect(self):
        try:
            if self.wifi:
                self.ser = TcpLink(self.cfg.wifi_host, self.cfg.wifi_port)
            else:
                import serial
                port = self.cfg.serial_port
                if not port:
                    from serial.tools import list_ports
                    ports = [p.device for p in list_ports.comports()]
                    if not ports: raise IOError("No serial ports found")
                    port = ports[0]
                self.ser = serial.Serial(port, self.cfg.serial_baud, timeout=0.2)
                time.sleep(2.0)  # Arduino UNO reboots when the port opens
                self.ser.reset_input_buffer()
            self.reader = SerialReader(self.ser, self._lost); self.connected = True; self.error = ""
        except Exception as e:
            self.connected = False; self.error = str(e)
    def _lost(self, why):
        self.connected = False; self.current_movement = "STOP"; self.error = why
        try: self.ser.close()
        except Exception: pass
    def try_reconnect(self):
        """Called from the main loop: if the link is down, retry every 2 s in the background (never blocks)."""
        if self.mode != "physical" or self.connected: return
        if getattr(self, "_retrying", False) or time.time() - getattr(self, "_last_try", 0) < 2.0: return
        self._retrying = True; self._last_try = time.time()
        def run():
            try:
                if self.reader: self.reader.running = False
                self._connect()
            finally:
                self._retrying = False; self._last_try = time.time()
        threading.Thread(target=run, daemon=True).start()
    def send(self, movement, seq=None, hard=True, angle=None, state=None):
        """seq = number of the spoken command (the robot turns ONCE 90 degrees per new number).
        hard=False = 'soft' stop from a short head/voice hiccup: a turn in progress is allowed to finish."""
        if seq is None:
            if movement != self._last_move: self._seq = (self._seq + 1) % 1000000
            seq = self._seq
        self._last_move = movement
        if self.mode == "simulation":
            self.current_movement = movement; return {"ok": True, "simulated": True}
        if not self.connected:
            self.current_movement = "STOP"; return {"ok": False, "error": "not connected"}
        try:
            d = {"cmd": movement.lower()}                     # only send what the robot needs (short messages)
            if movement == "FORWARD": d["speed"] = self.cfg.robot_speed
            elif movement in ("LEFT", "RIGHT"):
                d["turn_speed"] = self.cfg.turn_speed; d["seq"] = int(seq) % 1000000
                if angle: d["ang"] = int(angle)               # 45 / 90 / 180 / 360 degrees
            if not hard: d["hard"] = 0
            if state: d["st"] = state                          # G/W/S/V/E: what the AI decided (shown on the car's screen)
            msg = json.dumps(d, separators=(",", ":"))
            self.ser.write((msg + ("" if self.wifi else "\n")).encode())
            self.current_movement = movement; return {"ok": True, "simulated": False}
        except Exception as e:
            self.connected = False; self.current_movement = "STOP"; self.error = str(e); return {"ok": False, "error": str(e)}
    def emergency_stop(self): return self.send("STOP")
    def close(self):
        self.send("STOP")
        if self.ser:
            try: self.ser.close()
            except Exception: pass
        self.connected = False
