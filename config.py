"""Central configuration for Driver Intent AI."""
from dataclasses import dataclass, field

@dataclass
class Config:
    mode: str = "physical"  # "physical" = real ELEGOO robot over USB.  "simulation" = no robot needed
    camera_index: int = 0
    camera_width: int = 640
    camera_height: int = 480

    vision_model_path: str = "models/face_landmarker.task"
    vosk_model_path: str = "models/vosk-model-small-en-us-0.15"

    head_left_threshold: float = -0.03
    head_right_threshold: float = 0.03
    gaze_threshold: float = 0.2
    vision_confidence_threshold: float = 0.55
    direction_smoothing: float = 0.65
    # Raw (un-mirrored) webcam: the driver's LEFT appears on the image RIGHT.
    # True = report directions from the driver's point of view. Flip if reversed.
    invert_direction: bool = True

    sample_rate: int = 16000
    block_size: int = 4000
    voice_confidence_threshold: float = 0.45
    command_expiry_seconds: float = 6.0
    command_phrases: dict = field(default_factory=lambda: {
        "forward": ["forward", "move forward", "go forward"],
        "left": ["left", "turn left"],
        "right": ["right", "turn right"],
        "stop": ["stop", "halt", "emergency stop"],
    })

    # Turn steps: say "one step" ... "four steps", optionally with a direction ("left three steps")
    step_phrases: dict = field(default_factory=lambda: {
        45:  ["one step", "1 step"],
        90:  ["two steps", "two step", "2 steps"],
        180: ["three steps", "three step", "3 steps"],
        360: ["four steps", "four step", "4 steps"],
    })
    default_turn_angle: int = 90   # plain "left" / "right" without a step

    obstacle_stop_cm: float = 40.0   # laptop: STOP forward driving at/below this distance (was 20)
    obstacle_wait_cm: float = 50.0   # laptop: WAIT (no forward) at/below this distance (was 35)
    sensor_max_age_seconds: float = 1.0

    serial_port: str = "COM3"   # <-- the ELEGOO robot's COM port (run find_port.bat to see it). "" = auto
    # How the laptop talks to the robot: "usb" (cable) or "wifi" (through the camera module)
    link: str = "wifi"
    wifi_host: str = "192.168.4.1"   # the ELEGOO camera module's address on its own Wi-Fi network
    wifi_port: int = 100
    # Live robot-camera box on the dashboard (needs link="wifi"; set False if it ever slows the robot's control)
    robot_camera_enabled: bool = True
    # Tried in order. If the box says NO ROBOT CAMERA, open http://192.168.4.1/Test in a browser and put the stream address here.
    robot_camera_urls: tuple = ("http://192.168.4.1:81/stream",)
    robot_camera_snapshot_url: str = "http://192.168.4.1/capture"
    # Web app (run_web.bat): phones and desktops open these addresses
    web_http_port: int = 8080     # this computer: http://localhost:8080
    web_https_port: int = 8443    # phones: https://<this computer's address>:8443 (camera/mic need https)
    serial_baud: int = 115200
    robot_speed: int = 60   # 0-100, ELEGOO motors need ~50+ to move
    turn_speed: int = 60

    def validate(self):
        if self.link not in ("usb", "wifi"):
            raise ValueError("link must be usb or wifi")
        if self.mode not in ("simulation", "physical"):
            raise ValueError("mode must be simulation or physical")
        if self.obstacle_stop_cm <= 0 or self.obstacle_wait_cm < self.obstacle_stop_cm:
            raise ValueError("invalid obstacle thresholds")
