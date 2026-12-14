import cv2, threading, time, tkinter as tk
from config import Config
from vision import VisionModule, UNCERTAIN
from voice import VoiceModule
from intent_engine import IntentEngine, DecisionInput
from obstacle_detection import ObstacleSensor
from robot_controller import RobotController
from dashboard import Dashboard
from robot_camera import RobotCamera

class App:
    def __init__(self):
        self.cfg = Config(); self.root = tk.Tk(); self.dashboard = Dashboard(self)
        self.engine = IntentEngine(); self.robot = RobotController(self.cfg)
        self.sensor = ObstacleSensor(self.cfg, getattr(self.robot, "reader", None))
        self.vision = None; self.voice = None; self.emergency = False
        self.running = True; self.frame = None
        self.camera_status = "starting..."; self.vision_status = "not loaded"; self.voice_status = "not loaded"
        self.vr = {"head_direction": UNCERTAIN, "gaze_direction": UNCERTAIN, "confidence": 0.0, "face_detected": False}
        self.sim_distance = 100.0; self.distance_note = ""
        self.robot_cam = None
        if self.cfg.link == "wifi" and self.cfg.mode == "physical" and self.cfg.robot_camera_enabled:
            self.robot_cam = RobotCamera(self.cfg.robot_camera_urls, self.cfg.robot_camera_snapshot_url)
        self._load()
        threading.Thread(target=self._camera, daemon=True).start()
        self.root.after(100, self._tick)
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)

    def _load(self):
        try:
            c = self.cfg
            self.vision = VisionModule(c.vision_model_path, c.head_left_threshold, c.head_right_threshold,
                                       c.vision_confidence_threshold, c.direction_smoothing, c.invert_direction, c.gaze_threshold)
            self.vision_status = "vision OK"
        except Exception as e:
            self.vision_status = "VISION FAILED: " + str(e); print(self.vision_status)
        try:
            self.voice = VoiceModule(self.cfg); self.voice.load(); self.voice.start()
            self.voice_status = "voice OK"
        except Exception as e:
            self.voice = None; self.voice_status = "VOICE FAILED: " + str(e); print(self.voice_status)

    def _open_camera(self):
        for backend in (getattr(cv2, "CAP_DSHOW", 0), 0):
            cap = cv2.VideoCapture(self.cfg.camera_index, backend)
            if cap.isOpened(): return cap
            cap.release()
        return None

    def _camera(self):
        cap = self._open_camera()
        if cap is None:
            self.camera_status = "CAMERA FAILED (try camera_index 1 in config.py)"; print(self.camera_status); return
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg.camera_width); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg.camera_height)
        self.camera_status = "camera OK"
        while self.running:
            ok, f = cap.read()
            if not ok: time.sleep(0.05); continue
            self.frame = f
            if self.vision:
                try: self.vr = self.vision.process_frame(f)
                except Exception as e:
                    self.vision_status = "VISION ERROR: " + str(e); print(self.vision_status)
            time.sleep(0.01)
        cap.release()

    def trigger_emergency_stop(self):
        self.emergency = True; self.robot.emergency_stop()

    def _tick(self):
        self.robot.try_reconnect()
        if self.cfg.mode == "simulation":
            self.sensor.distance_cm = self.sim_distance; self.sensor.valid = True
        else:
            self.sensor.update()   # real ultrasonic data from the robot; no data = STOP
            self.distance_note = ""
            if not self.sensor.valid and self.cfg.link == "wifi":
                # The stock ELEGOO Wi-Fi module may not pass distance readings back to the laptop.
                # The robot's own sketch still stops the car at 40 cm, so keep driving but say so.
                self.sensor.distance_cm = 100.0; self.sensor.valid = True
                self.distance_note = "not sent over Wi-Fi (robot stops itself at 40 cm)"
        voice = self.voice.get_result() if self.voice else {"command": "UNKNOWN", "confidence": 0.0, "text": ""}
        cmd = str(voice.get("command", "UNKNOWN")).upper()
        age = time.time() - voice["timestamp"] if voice.get("timestamp") else 999
        d = self.engine.decide(DecisionInput(
            head_direction=self.vr.get("head_direction", UNCERTAIN),
            gaze_direction=self.vr.get("gaze_direction", UNCERTAIN),
            voice_command=cmd, voice_confidence=voice.get("confidence", 0),
            turn_angle=int(voice.get("angle") or self.cfg.default_turn_angle),
            voice_reliable=voice.get("confidence", 0) >= self.cfg.voice_confidence_threshold and cmd not in ("UNKNOWN", "EXPIRED"),
            obstacle_cm=self.sensor.distance_cm, sensor_valid=self.sensor.valid,
            robot_connected=self.robot.connected or self.cfg.mode == "simulation",
            emergency_stop=self.emergency, command_age_seconds=age,
            command_expiry_seconds=self.cfg.command_expiry_seconds,
            obstacle_stop_cm=self.cfg.obstacle_stop_cm, obstacle_wait_cm=self.cfg.obstacle_wait_cm,
            vision_confidence=self.vr.get("confidence", 0),
            vision_confidence_threshold=self.cfg.vision_confidence_threshold))
        if not self.emergency:
            # every spoken left/right gets its own number, so the robot turns 90 degrees ONCE per command
            seq = int(voice.get("timestamp", 0) * 1000) % 1000000 if d.movement in ("LEFT", "RIGHT") else None
            self.robot.send(d.movement, seq=seq, hard=(d.state == "STOP"), angle=d.angle,
                            state={"PASS": "G", "WAIT": "W"}.get(d.state, "S"))
        rj = self.robot.reader.latest_json if self.robot.reader else {}
        obstacle_status = ("LOOKING AROUND before turning..." if rj.get("look")
                           else f"ROBOT REFUSED TO MOVE: obstacle (front {rj.get('front', '?')} cm, turn side {rj.get('side', '?')} cm)" if rj.get("blocked")
                           else "ROBOT-SIDE ONLY" if self.distance_note else self.sensor.status())
        s = {"head_direction": self.vr.get("head_direction", "--"), "gaze_direction": self.vr.get("gaze_direction", "--"),
             "values": f"yaw {self.vr.get('yaw', 0)}  /  gaze {self.vr.get('gaze_value', 0)}",
             "face": "YES" if self.vr.get("face_detected") else "NO FACE SEEN",
             "vision_confidence": self.vr.get("confidence", "--"), "voice_command": cmd,
             "heard": voice.get("text", "") or "(nothing yet)", "voice_confidence": voice.get("confidence", "--"),
             "turn_angle": (str(voice.get("angle")) + " degrees") if voice.get("angle") else "--",
             "combined_intent": d.movement, "decision": d.state, "reason": d.reason,
             "obstacle_cm": self.distance_note or (f"{self.sensor.distance_cm:.1f} cm" if self.sensor.distance_cm is not None else "--"),
             "obstacle_status": obstacle_status,
             "robot_connection": "CONNECTED (simulation)" if self.cfg.mode == "simulation" else ("CONNECTED" if self.robot.connected else "DISCONNECTED " + self.robot.error),
             "movement": self.robot.current_movement,
             "straight": ("--" if "gyro" not in rj else (f"ON (gyro), learned trim {rj.get('trim', 0)}" if rj.get("gyro") else "OFF - gyro not working, car may drift")), "mode": self.cfg.mode.upper(),
             "status": f"{self.camera_status} | {self.vision_status} | {self.voice_status}"}
        self.dashboard.update(self.frame, s)
        if self.robot_cam:
            rf, rs = self.robot_cam.get(); self.dashboard.update_robot_cam(rf, rs, rf is not None)
        else:
            self.dashboard.update_robot_cam(None, "camera preview off (USB / simulation)", False)
        self.root.after(100, self._tick)

    def shutdown(self):
        self.running = False
        if self.robot_cam: self.robot_cam.stop()
        self.emergency = True; self.robot.emergency_stop()
        if self.voice: self.voice.stop()
        if self.vision: self.vision.close()
        self.robot.close(); self.root.destroy()

if __name__ == "__main__": App().root.mainloop()
