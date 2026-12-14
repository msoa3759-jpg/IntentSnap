# Driver Intent AI - ELEGOO Smart Robot Car V4.0 (with camera) - WI-FI version

Educational prototype. Not a certified road-safety system.
The laptop talks to the robot through the ELEGOO camera module's own Wi-Fi.
(Written from ELEGOO's published firmware and forum posts - NOT yet tested on a real car.)

## 1. One-time PC setup
Double-click `setup.bat`. (The AI models are already in `models/`.)

## 2. Put the program on the robot's Arduino (USB, once)
1. Plug the robot in by USB. Set the shield switch to **Upload**.
2. Arduino IDE > File > Open > `elegoo_bridge/elegoo_bridge.ino`.
3. Select Board **Arduino Uno** and the robot's COM port. Click **Upload**.
4. NOTE: this replaces ELEGOO's phone-app program. To get the app working again later,
   upload ELEGOO's original `SmartRobotCarV4.0` sketch from their code package.

## 3. Connect over Wi-Fi
1. Unplug USB. Set the switch to **Cam** (Upload-Cam switch). Switch the robot on with its battery.
   Keep it STILL for 1 second (gyro calibration).
2. On the laptop join the Wi-Fi network called **ELEGOO-xxxxxx** (numbers differ per robot).
   If it asks for a password, check the kit manual. The laptop has no internet while joined.
3. Close the ELEGOO phone app - the module accepts only ONE connection at a time.

## 4. Test, then run
1. WHEELS OFF THE GROUND: `test_robot.bat`, press f / l / r / s.
   A side reversed? Swap HIGH/LOW for that side at the top of the sketch and upload again.
   Press `s` and turn the car left by hand: if yaw goes DOWN set GYRO_SIGN to -1.0 (see below).
2. `run.bat` = camera + voice + robot.

## If something is wrong
- Dashboard says `DISCONNECTED ... timed out`: laptop is not on the ELEGOO Wi-Fi, the phone app is
  connected, or the address in `config.py` (`wifi_host`, default 192.168.4.1) is different.
- Connects but the car never moves: the speed of the link between the camera module and the
  Arduino may not be 9600. Send me what the dashboard and test tool show.
- "Obstacle: not sent over Wi-Fi": the stock module may not pass distance readings back.
  The robot itself still stops at 15 cm. The laptop cannot warn earlier than that in this mode.

## Closed-loop driving (gyro)
- Forward = heading hold (stays straight despite tilted wheels / weaker motor).
- Left / right = steady turn speed (TURN_RATE_DPS in the sketch).
- No gyro found -> plain open-loop driving (telemetry `"gyro":0`).
- Wrong direction check: turn the car by hand to its LEFT; yaw must go UP, else GYRO_SIGN = -1.0.
- Tuning at the top of the sketch: wiggles -> lower KP_HEAD; slow drift -> raise KI_HEAD.

## Safety
- The camera module disconnects and stops the car if the laptop stops answering its heartbeat.
- The sketch stops the motors if no command arrives for 0.6 s, and at 15 cm from an obstacle.
- Red EMERGENCY STOP button / saying "stop" always stops it. Test in open space.

## Obstacle check before moving (new)
The robot checks the ultrasonic sensor itself, before and during every forward move:
- It reads the sensor 10 times a second, even when standing still.
- **Before moving forward** the last two readings must both be farther than `START_MIN_CM` (25 cm).
  If not, it REFUSES to move (dashboard: "ROBOT REFUSED TO MOVE: obstacle ahead", telemetry `"blocked":1`).
- **While moving** it stops at once if something comes closer than `HARD_STOP_CM` (15 cm).
- Turning left/right is still allowed, so the car can turn away from the obstacle. It restarts forward
  only after the path is farther than 25 cm again (25 vs 15 cm stops it from stuttering).
- Change `START_MIN_CM` / `HARD_STOP_CM` at the top of the sketch, then upload again.
- The sensor must look straight ahead. If it points sideways, change `SERVO_CENTER` (90 by default).
- Limits: it sees only straight ahead (not wheels' sides, low objects below the sensor, or soft/angled
  surfaces that don't reflect sound), and "nothing detected" is also what an unplugged sensor reports.
  Always test at low speed in an open space.

## 90-degree turns (new)
"left" / "right" now make the car turn **once, exactly 90 degrees**, then stop and wait.
- The turn is measured with the gyro, slows down near the end, and stops itself.
- **One spoken command = one turn.** To turn 180 degrees say "left" again (a new command).
  Repeats of the same command (the laptop sends it ~10 times a second) are ignored after the turn.
- Say "forward" afterwards and it drives straight in the new direction.
- A short head/voice hiccup during a turn does NOT stop it. "Stop", the red button, a lost
  connection (0.6 s) or a turn lasting over 4 s do stop it.
- Check the angle: mark the floor, say "left", measure. Turns short of 90 -> lower
  `TURN_STOP_MARGIN_DEG` (default 1.5); turns past 90 -> raise it. Both at the top of the sketch.
  Want another angle? Change `TURN_ANGLE_DEG`. Upload the sketch again after any change.
- Without a working gyro the car does a timed turn (`OPEN_LOOP_TURN_MS`, 700 ms). That is only
  approximate and must be calibrated by hand.

## Look first, then turn (new)
When you say "left" or "right" the robot does this:
1. It stands still and the **ultrasonic sensor swings toward the side you asked for**.
2. It measures that side at two angles (45 and 75 degrees out), the path the car sweeps while turning.
3. **Side clear** (farther than `TURN_CLEAR_CM`, 25 cm) -> the sensor looks ahead again and the car turns 90 degrees.
   **Side blocked** -> it does NOT turn (dashboard: "ROBOT REFUSED TO MOVE", telemetry `"blocked":1`).
- An obstacle straight AHEAD does not stop a turn. Only the side you are turning toward is checked.
- A refused command is not retried by itself. Remove the obstacle and say "left" / "right" again.
- The check adds about 1 second before the turn starts.
- The sensor looks ahead again before the car turns, and driving forward waits for fresh readings from the front.
- **Check the direction once** (wheels off the ground): say "left". The sensor must swing to the car's LEFT.
  If it swings to the right, change `#define SERVO_LEFT_SIGN` to `-1` in the sketch and upload again.
- Tune at the top of the sketch: `TURN_CLEAR_CM` (how much room is needed), `SIDE_CHECK_OFFSETS`
  (angles checked), `SERVO_SETTLE_MS` (time for the servo to arrive).
- Limits: it measures only the spots it looks at, not every corner of the car, and a missing/unplugged sensor
  reads as "clear". Test slowly in an open space.

## Dark window + turns with an obstacle in front
- The program window (dashboard) now has a black background with white text. Decision stays coloured
  (green = go, orange = wait, red = stop) so it is readable on black.
- Turning left/right behaves the same whether or not something is in front of the car: the laptop no
  longer blocks a turn because of a front obstacle. The robot looks toward the side it will turn to and
  decides there. Driving FORWARD is still stopped by a front obstacle, and "stop" / the red button still win.

## Turn steps and farther stop distances (new)
**Turn steps.** Say how many steps to choose how far to turn:

| You say | Turn |
|---|---|
| "one step" | 45 degrees |
| "two steps" | 90 degrees |
| "three steps" | 180 degrees |
| "four steps" | 360 degrees (full circle) |

- **Direction:** say it with the step ("left three steps", "right one step"), or just say the steps while
  your head is turned LEFT or RIGHT and the head decides. Plain "left" / "right" = 90 degrees.
- One spoken command = one turn. Say it again for another turn.
- Look-first check: for 45 and 90 degrees the sensor checks the side you turn toward. For 180 and 360
  it checks BOTH sides (about 2 seconds), because the car sweeps all the way round. Anything closer than
  `TURN_CLEAR_CM` (25 cm) on a checked side -> no turn. An obstacle straight ahead never blocks a turn.
- 360 turns take a few seconds and are measured with the gyro like the others.

**Stop distances (increased).**
- Robot (sketch): stops driving forward at `HARD_STOP_CM` = 30 cm (was 15); will not START driving
  forward unless the way is clear beyond `START_MIN_CM` = 40 cm (was 25).
- Laptop (`config.py`): STOP at `obstacle_stop_cm` = 35 cm (was 20), WAIT at `obstacle_wait_cm` = 50 cm (was 35).
- Upload the sketch again for the robot values to take effect.

## Robot camera box
The dashboard shows the robot's live camera under your webcam picture (Wi-Fi version, physical mode).
- The box now finds the camera address by itself (it reads the module's /Test page and tries common addresses). If it still says NO ROBOT CAMERA, the console window lists every address tried and its error; send me that list. You can also open http://192.168.4.1/Test in a browser while on the robot's Wi-Fi, find the stream address, and put it in `robot_camera_urls` in config.py.
- Switch it off with `robot_camera_enabled = False` in config.py if it ever makes the robot respond slowly.

## Driving straight
Re-upload the sketch (switch on Upload, then back to Cam). The dashboard row "Straight hold" must say ON (gyro); the car now learns its own sideways-pull correction and remembers it between moves.
- Says OFF: the gyro isn't being read, so only a fixed correction is used. Set FORWARD_TRIM in the sketch (try 15 if it pulls right, -15 if it pulls left).
- Still curves: tell me which way and how much per metre.

## Looking around before a turn
On every left/right/steps command the sensor ALWAYS swings first toward the turn side (for 180/360 the other side too). The car refuses to turn only if what it sees is 5 cm or closer (TURN_CLEAR_CM in the sketch). Re-upload the sketch after changing it.

## Distances
- Driving forward: the car won't start, and stops while driving, when something is 40 cm or closer (START_MIN_CM / HARD_STOP_CM in the sketch).
- Turning (standing still): it looks first and refuses only at 5 cm or closer (TURN_CLEAR_CM).

# Web app (phones and desktops)
`run_web.bat` finds the packages it needs by itself (this folder's .venv, or an older neighbouring folder's .venv; otherwise it installs them once, which needs internet) and starts a small hub on the laptop that is on the ELEGOO robot's Wi-Fi. The robot link and the Arduino sketch are unchanged.
- **Desktop:** the page opens at http://localhost:8080 (any browser; "Install" in the address bar makes it a desktop app).
- **Phone/tablet:** join the same Wi-Fi as the laptop, open the https:// address printed in the black window (also shown on the desktop page), accept the one-time certificate warning, press "Start camera & mic". Phones need https for camera/microphone. On iPhone use Share > Add to Home Screen; on Android the menu > Add to Home screen.
- **Input:** "This device" uses the phone/desktop camera and microphone (sent to the laptop, which runs the vision and speech models). "Laptop" uses the laptop's own webcam/microphone like the old window.
- The page shows the decision, robot camera, head/eye/voice status, obstacle info and a big EMERGENCY STOP (press again to release).
- Test without a robot: `run_web.bat --sim`.
- Notes: everything shares the robot's own Wi-Fi, which is slow; if the picture lags, use "Laptop" input. Anyone on that Wi-Fi can open the page and the robot's Wi-Fi has no password, so keep the hub off when not in use. Keep the phone screen on while driving (the page asks the phone to stay awake).

## Staying straight (self-recalibrating)
- The gyro holds the heading the car had when "forward" started and steers back to it if it is pushed off.
- The correction the car learns (its sideways pull) is saved in the Arduino's memory, so it starts straight next time even after power-off.
- While standing still the gyro re-zeroes itself, so slow gyro drift cannot build up.
- A wheel is never slowed below the point where it stalls; the other wheel speeds up instead.
- Check the dashboard row "Straight hold": it must say ON (gyro). If it says OFF the gyro is not being read and nothing can recalibrate.
- Re-upload the sketch (switch on Upload, then Cam) after updating.
