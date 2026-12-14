"""The 'brain' of the web app: the same decision loop as main.py, without any desktop window.

Camera pictures and microphone audio come either from a browser (phone / desktop, sent over the network)
or from this computer's own webcam and microphone. Everything after that (vision, voice, intent engine,
robot link, obstacle logic) is the existing code, unchanged. The robot protocol and the Arduino sketch are untouched.
"""
import threading, time
import cv2, numpy as np
from config import Config
from vision import VisionModule, UNCERTAIN
from voice import VoiceModule
from intent_engine import IntentEngine, DecisionInput
from obstacle_detection import ObstacleSensor
from robot_controller import RobotController
from robot_camera import RobotCamera, fit_box
from v2v_core import V2VSystem

FRAME_STALE_S = 1.5     # no picture for this long = vision treated as UNCERTAIN (the car waits)
AUDIO_STALE_S = 1.5


class LaptopInput:
    """Uses the webcam and microphone of the computer that runs the hub (like the old desktop window)."""
    def __init__(self, brain):
        self.b = brain; self.running = False; self.stream = None; self.cap_thread = None

    def start(self):
        self.running = True
        self.cap_thread = threading.Thread(target=self._camera, daemon=True); self.cap_thread.start()
        try:
            import sounddevice as sd
            cfg = self.b.cfg
            self.stream = sd.RawInputStream(samplerate=cfg.sample_rate, blocksize=cfg.block_size, dtype="int16", channels=1,
                                            callback=lambda indata, f, t, s: self.b._set_audio(bytes(indata)))
            self.stream.start()
        except Exception as e:
            self.b.input_note = "laptop microphone unavailable: " + str(e)

    def _camera(self):
        cap = cv2.VideoCapture(self.b.cfg.camera_index)
        if not cap.isOpened():
            self.b.input_note = "laptop camera unavailable"; return
        while self.running:
            ok, f = cap.read()
            if not ok: time.sleep(0.05); continue
            self.b._set_frame(f); time.sleep(0.03)
        cap.release()

    def stop(self):
        self.running = False
        if self.stream:
            try: self.stream.stop(); self.stream.close()
            except Exception: pass
            self.stream = None


class Brain:
    def __init__(self, cfg=None, sim=False, load_models=True):
        self.cfg = cfg or Config()
        if sim: self.cfg.mode = "simulation"
        self.cfg.validate()
        self.engine = IntentEngine()
        self.robot = RobotController(self.cfg)
        self.sensor = ObstacleSensor(self.cfg, getattr(self.robot, "reader", None))
        self.robot_cam = None
        if self.cfg.link == "wifi" and self.cfg.mode == "physical" and self.cfg.robot_camera_enabled:
            self.robot_cam = RobotCamera(self.cfg.robot_camera_urls, self.cfg.robot_camera_snapshot_url)
        self.vision = None; self.voice = None
        self.vision_status = "not loaded"; self.voice_status = "not loaded"; self.input_note = ""
        self.vr = {"head_direction": UNCERTAIN, "gaze_direction": UNCERTAIN, "confidence": 0.0, "face_detected": False}
        self.vr_t = 0.0
        self.emergency = False
        self.source = "browser"            # "browser" (phone / desktop) or "laptop"
        self.laptop = None
        self.frames_in = 0; self.audio_bytes_in = 0; self.last_frame_t = 0.0; self.last_audio_t = 0.0
        self.sim_distance = 100.0; self.distance_note = ""
        self.info = {}
        self.v2v = V2VSystem(); self.v2v.start()          # virtual second car + V2V arbiter (gate is OFF until switched on in the V2V page)
        self.running = True; self.state = {}
        self._pending = None; self._pending_ev = threading.Event(); self._lock = threading.Lock()
        if load_models: self._load()
        threading.Thread(target=self._vision_worker, daemon=True).start()
        threading.Thread(target=self._tick_loop, daemon=True).start()

    # ------------------------------------------------------------ models
    def _load(self):
        c = self.cfg
        try:
            self.vision = VisionModule(c.vision_model_path, c.head_left_threshold, c.head_right_threshold,
                                       c.vision_confidence_threshold, c.direction_smoothing, c.invert_direction, c.gaze_threshold)
            self.vision_status = "vision OK"
        except Exception as e:
            self.vision_status = "VISION FAILED: " + str(e); print(self.vision_status)
        try:
            self.voice = VoiceModule(c); self.voice.load(); self.voice.start_external()
            self.voice_status = "voice OK"
        except Exception as e:
            self.voice = None; self.voice_status = "VOICE FAILED: " + str(e); print(self.voice_status)

    # ------------------------------------------------------------ inputs
    def _set_frame(self, img):
        self.frames_in += 1; self.last_frame_t = time.time()
        self._pending = img; self._pending_ev.set()

    def submit_frame(self, jpeg_bytes):
        """A picture from the driver's browser. Returns True if it was used."""
        if self.source != "browser": return False
        img = cv2.imdecode(np.frombuffer(jpeg_bytes, np.uint8), cv2.IMREAD_COLOR)
        if img is None: return False
        self._set_frame(img); return True

    def _set_audio(self, data):
        self.audio_bytes_in += len(data); self.last_audio_t = time.time()
        if self.voice: self.voice.feed(data)

    def submit_audio(self, pcm16_bytes):
        """16 kHz, 16-bit, mono audio from the driver's browser."""
        if self.source != "browser": return False
        self._set_audio(pcm16_bytes); return True

    def set_source(self, name):
        if name not in ("browser", "laptop") or name == self.source: return self.source
        if self.laptop: self.laptop.stop(); self.laptop = None
        self.source = name; self.input_note = ""
        self.vr = {"head_direction": UNCERTAIN, "gaze_direction": UNCERTAIN, "confidence": 0.0, "face_detected": False}
        self.last_frame_t = 0.0; self.last_audio_t = 0.0
        if name == "laptop":
            self.laptop = LaptopInput(self); self.laptop.start()
        return self.source

    def _vision_worker(self):
        while self.running:
            if not self._pending_ev.wait(0.5): continue
            self._pending_ev.clear()
            img, self._pending = self._pending, None
            if img is None or not self.vision: continue
            try:
                self.vr = self.vision.process_frame(img); self.vr_t = time.time()
            except Exception as e:
                self.vision_status = "VISION ERROR: " + str(e)

    # ------------------------------------------------------------ controls
    def trigger_emergency_stop(self):
        self.emergency = True; self.robot.emergency_stop()

    def release_emergency(self):
        self.emergency = False

    # ------------------------------------------------------------ decision loop (same rules as main.py)
    def _tick_loop(self):
        while self.running:
            t0 = time.time()
            try: self._tick()
            except Exception as e:
                self.input_note = "tick error: " + str(e)
            time.sleep(max(0.0, 0.1 - (time.time() - t0)))

    def _tick(self):
        cfg = self.cfg; now = time.time()
        self.robot.try_reconnect()
        if cfg.mode == "simulation":
            self.sensor.distance_cm = self.sim_distance; self.sensor.valid = True
        else:
            self.sensor.update()
            self.distance_note = ""
            if not self.sensor.valid and cfg.link == "wifi":
                self.sensor.distance_cm = 100.0; self.sensor.valid = True
                self.distance_note = f"not sent over Wi-Fi (robot stops itself at {int(cfg.obstacle_stop_cm)} cm)"
        fresh = (now - self.last_frame_t) < FRAME_STALE_S
        vr = self.vr if fresh else {"head_direction": UNCERTAIN, "gaze_direction": UNCERTAIN, "confidence": 0.0, "face_detected": False}
        voice = self.voice.get_result() if self.voice else {"command": "UNKNOWN", "confidence": 0.0, "text": ""}
        cmd = str(voice.get("command", "UNKNOWN")).upper()
        age = now - voice["timestamp"] if voice.get("timestamp") else 999
        d = self.engine.decide(DecisionInput(
            head_direction=vr.get("head_direction", UNCERTAIN), gaze_direction=vr.get("gaze_direction", UNCERTAIN),
            voice_command=cmd, voice_confidence=voice.get("confidence", 0),
            turn_angle=int(voice.get("angle") or cfg.default_turn_angle),
            voice_reliable=voice.get("confidence", 0) >= cfg.voice_confidence_threshold and cmd not in ("UNKNOWN", "EXPIRED"),
            obstacle_cm=self.sensor.distance_cm, sensor_valid=self.sensor.valid,
            robot_connected=self.robot.connected or cfg.mode == "simulation",
            emergency_stop=self.emergency, command_age_seconds=age, command_expiry_seconds=cfg.command_expiry_seconds,
            obstacle_stop_cm=cfg.obstacle_stop_cm, obstacle_wait_cm=cfg.obstacle_wait_cm,
            vision_confidence=vr.get("confidence", 0), vision_confidence_threshold=cfg.vision_confidence_threshold))
        # V2V: tell the simulation what the driver wants, and let it BLOCK movement (it can never add movement)
        mv, d_state, d_reason = d.movement, d.state, d.reason
        if d_reason == "Robot disconnected" and self.robot.error: d_reason = "Robot disconnected: " + self.robot.error[:70]
        v2v_blocked = False
        try:
            self.v2v.set_emergency(self.emergency)
            self.v2v.driver_command(d.movement if not self.emergency else "STOP")
            v2v_ok, v2v_why = self.v2v.gate(d.movement)
        except Exception as e:
            v2v_ok, v2v_why = (not self.v2v.gate_on), "V2V error: " + str(e)
        if not v2v_ok and mv != "STOP":
            mv, d_state, d_reason, v2v_blocked = "STOP", ("STOP" if d_state == "STOP" else "WAIT"), v2v_why, True
        if self.emergency:
            self.robot.send("STOP", state="E")
        else:
            seq = int(voice.get("timestamp", 0) * 1000) % 1000000 if d.movement in ("LEFT", "RIGHT") else None
            self.robot.send(mv, seq=seq, hard=(d_state == "STOP"), angle=d.angle,
                            state=("V" if v2v_blocked else {"PASS": "G", "WAIT": "W"}.get(d_state, "S")))
        rj = self.robot.reader.latest_json if self.robot.reader else {}
        obstacle_status = ("LOOKING AROUND before turning..." if rj.get("look")
                           else f"ROBOT REFUSED TO MOVE: obstacle (front {rj.get('front', '?')} cm, turn side {rj.get('side', '?')} cm)" if rj.get("blocked")
                           else "ROBOT-SIDE ONLY" if self.distance_note else self.sensor.status())
        straight = ("--" if "gyro" not in rj else (f"ON (gyro), learned trim {rj.get('trim', 0)}" if rj.get("gyro")
                                                    else "OFF - gyro not working, car may drift"))
        self.state = {
            "decision": d_state, "reason": d_reason, "v2v_blocked": v2v_blocked, "v2v_gate": self.v2v.gate_on, "movement": self.robot.current_movement, "intent": d.movement,
            "head": vr.get("head_direction", "--"), "gaze": vr.get("gaze_direction", "--"),
            "values": f"yaw {vr.get('yaw', 0)} / gaze {vr.get('gaze_value', 0)}",
            "face": bool(vr.get("face_detected")), "vision_conf": vr.get("confidence", 0),
            "heard": voice.get("text", "") or "", "voice_cmd": cmd, "voice_conf": voice.get("confidence", 0),
            "turn_angle": int(voice.get("angle") or 0),
            "obstacle": self.distance_note or (f"{self.sensor.distance_cm:.0f} cm" if self.sensor.distance_cm is not None else "--"),
            "obstacle_status": obstacle_status, "straight": straight,
            "robot": ("SIMULATION" if cfg.mode == "simulation" else ("CONNECTED" if self.robot.connected else "DISCONNECTED " + self.robot.error)),
            "robot_ok": cfg.mode == "simulation" or bool(self.robot.connected),
            "mode": cfg.mode.upper(), "emergency": self.emergency, "source": self.source,
            "cam_active": fresh, "mic_active": (now - self.last_audio_t) < AUDIO_STALE_S,
            "frames_in": self.frames_in, "audio_kb": int(self.audio_bytes_in / 1024),
            "status": f"{self.vision_status} | {self.voice_status}" + (f" | {self.input_note}" if self.input_note else ""),
            "info": self.info, "t": now}

    # ------------------------------------------------------------ robot camera picture for the web page
    def robot_cam_jpeg(self):
        if self.robot_cam: frame, status = self.robot_cam.get()
        else: frame, status = None, "camera preview off (USB link or simulation)"
        box = fit_box(frame, 480, 360, text=status, live=frame is not None)
        ok, buf = cv2.imencode(".jpg", box, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
        return buf.tobytes() if ok else b""

    def shutdown(self):
        self.running = False; self.emergency = True
        try: self.robot.emergency_stop()
        except Exception: pass
        self.v2v.stop()
        if self.laptop: self.laptop.stop()
        if self.robot_cam: self.robot_cam.stop()
        if self.voice: self.voice.stop()
        if self.vision:
            try: self.vision.close()
            except Exception: pass
        try: self.robot.close()
        except Exception: pass
