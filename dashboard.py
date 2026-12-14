import tkinter as tk
import cv2, PIL.Image, PIL.ImageTk
from robot_camera import fit_box

ROBOT_BOX = (320, 240)

# Dark theme: black background, white text
BG = "black"
FG = "white"
DECISION_COLORS = {"STOP": "#ff4d4d", "WAIT": "#ffb020"}   # bright on black; anything else (PASS) = green
PASS_COLOR = "#3dff7a"

ROWS = ["Head direction", "Gaze estimate", "Yaw / Gaze values", "Face detected", "Vision confidence",
        "Voice command", "Heard", "Voice confidence", "Turn angle", "Combined intent", "Decision", "Reason",
        "Obstacle distance", "Obstacle status", "Robot connection", "Movement", "Straight hold", "Mode", "System status"]
KEYS = ["head_direction", "gaze_direction", "values", "face", "vision_confidence",
        "voice_command", "heard", "voice_confidence", "turn_angle", "combined_intent", "decision", "reason",
        "obstacle_cm", "obstacle_status", "robot_connection", "movement", "straight", "mode", "status"]

class Dashboard:
    def __init__(self, app):
        self.app = app; self.root = app.root
        self.root.title("Driver Intent AI"); self.root.geometry("1250x800")
        self.root.configure(bg=BG)
        left = tk.Frame(self.root, bg=BG)
        left.grid(row=0, column=0, rowspan=len(ROWS) + 1, padx=8, pady=8, sticky="n")
        self.video = tk.Label(left, bg=BG); self.video.pack()
        tk.Label(left, text="ROBOT CAMERA", bg=BG, fg=FG, font=("Segoe UI", 9, "bold")).pack(pady=(8, 0))
        self.robot_video = tk.Label(left, bg=BG); self.robot_video.pack()
        self.labels = {}
        for i, n in enumerate(ROWS):
            tk.Label(self.root, text=n + ":", bg=BG, fg=FG, font=("Segoe UI", 10)).grid(row=i, column=1, sticky="w", padx=6)
            v = tk.Label(self.root, text="--", bg=BG, fg=FG, font=("Segoe UI", 11, "bold"), anchor="w", wraplength=360, justify="left")
            v.grid(row=i, column=2, sticky="w"); self.labels[n] = v
        tk.Button(self.root, text="EMERGENCY STOP", bg="red", fg="white", activebackground="#cc0000", activeforeground="white",
                  font=("Segoe UI", 14, "bold"), command=app.trigger_emergency_stop
                  ).grid(row=len(ROWS), column=1, columnspan=2, pady=12, sticky="ew")

    def update_robot_cam(self, frame, status, live):
        box = fit_box(frame, ROBOT_BOX[0], ROBOT_BOX[1], text=status, live=live)
        img = PIL.ImageTk.PhotoImage(PIL.Image.fromarray(cv2.cvtColor(box, cv2.COLOR_BGR2RGB)))
        self.robot_video.configure(image=img); self.robot_video.image = img

    def update(self, frame, s):
        if frame is not None:
            # Mirror for display only, so moving your head left moves the picture left
            img = PIL.ImageTk.PhotoImage(PIL.Image.fromarray(cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)))
            self.video.configure(image=img); self.video.image = img
        for name, key in zip(ROWS, KEYS):
            self.labels[name].configure(text=str(s.get(key, "--")), fg=FG)
        color = DECISION_COLORS.get(s.get("decision"), PASS_COLOR)
        self.labels["Decision"].configure(fg=color)
