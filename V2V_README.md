# V2V Intent Communication (simulation)

One physical ELEGOO car + one virtual car on the laptop exchange intent, detect an
intersection conflict and the AI decides WAIT / PROCEED for the physical car.

## Files
- `v2v_core.py`  geometry, paths, conflict zones, messages, priority rules R1-R5, safety gate
- `web_core.py`  Brain: applies the V2V gate to the real robot every 0.1 s
- `web_app.py`   endpoints `/api/v2v`, `/api/v2v/cmd`
- `web/v2v.html` the dashboard (top-down intersection, decisions, reasoning, message log)
- `tests/test_v2v.py` 13 tests: `python tests/test_v2v.py`

## Run (Windows)
1. `python web_app.py` (add `--sim` to test without the car)
2. Open http://localhost:8080/v2v.html  (or the V2V chip on the main page)
3. Real car: join the car's Wi-Fi (ELEGOO-xxxx), upload `elegoo_bridge.ino`, run without `--sim`.
   Switch on "Apply V2V decisions to the physical car" - the robot then stops whenever Car 1 must WAIT.

## Rules (in order)
R1 committed car goes first - R2 straight/right before left - R3 yield to the car on your right -
R4 first to arrive goes first - R5 tie: physical car waits.
Safety: conflict = no move, link lost = STOP, any error/uncertainty = STOP, E-STOP always wins.
V2V can only stop the car, never start or steer it.

## Stages
1 geometry + virtual car - 2 intent messages - 3 conflict + rules - 4 gate on the real car - 5 dashboard + scenarios.

## Test procedure
Press each scenario, then GO on Car 1 and LAUNCH CAR 2. Expected: left-vs-straight -> Car 1 WAIT;
car from right -> Car 1 WAIT; car from left -> Car 2 WAIT; merge -> right turn first; no-conflict -> both PROCEED;
late arrival -> Car 1 PROCEED. Then CUT V2V LINK (everything STOPS) and EMERGENCY STOP (everything STOPS).
Automated sweep: no collisions in all manoeuvre pairs, delays and speeds; without the arbiter 21/108 crash.

## Honest limits
Simulation only; no real-world safety claim. Car 2 is virtual and follows its declared path.
The physical car's position is estimated, not measured (no localisation sensor). Untested on hardware.
