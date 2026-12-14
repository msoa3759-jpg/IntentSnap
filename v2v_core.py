"""Virtual V2V (vehicle-to-vehicle) intent communication for Driver Intent AI.

Car 1 = the physical ELEGOO robot (shown as a digital twin on the intersection).
Car 2 = a virtual car that drives by itself on the laptop.

Both cars broadcast what they intend to do (approach side + manoeuvre), the arbiter checks whether their paths
cross and whether they would be in the crossing at the same time, and then gives each car PROCEED or WAIT.
The WAIT/PROCEED decision of Car 1 can be applied to the real robot (it can only ever REMOVE movement, never add it).

Safety rules (always on):
  * a conflict -> the yielding car WAITS (it stops before the stop line)
  * V2V link lost, module stalled, or anything uncertain/erroring -> STOP
  * STOP beats everything, and the emergency stop freezes both cars
  * this is a classroom simulation: it does not guarantee real-world road safety

Priority rules, in this order (see Arbiter._choose):
  R1  a car that can no longer stop before the crossing is already committed and goes first
  R2  straight / right turn goes before a left turn
  R3  at a crossing of roads, yield to the car coming from your right
  R4  otherwise the car that arrives first goes first
  R5  exact tie: the physical car waits (the safer choice)
"""
import bisect, math, threading, time
from collections import deque

# ---- geometry (metres of the simulated intersection) ----
LANE = 1.5           # lane centre, right-hand traffic
HALF = 3.0           # half width of the crossing box
SPAWN = 14.0         # cars start this far from the centre
S_IN = SPAWN - HALF  # path distance where a car reaches the crossing box
CAR_L, CAR_W = 2.4, 1.2
CONFLICT_DIST = 2.6  # paths closer than this share a conflict zone
COLLISION_DIST = 2.0 # used by the tests: centres closer than this = crash
MARGIN = 0.6
TIME_MARGIN = 1.0    # s, extra time gap required between two cars in the same crossing
A_ACC, A_BRAKE = 2.5, 4.0
S_STOP = S_IN - CAR_L / 2 - MARGIN   # a waiting car stops with its centre here (nose ~0.6 m before the stop line)
COMM_TIMEOUT = 0.6   # s without a heartbeat = link lost
HANG = 2.0           # s the physical car's intent is remembered after the last go command

HEAD = {"S": (0.0, 1.0), "N": (0.0, -1.0), "E": (-1.0, 0.0), "W": (1.0, 0.0)}   # direction of travel when coming FROM that side
SIDE = {"S": "South", "N": "North", "E": "East", "W": "West"}
RANK = {"STRAIGHT": 2, "RIGHT": 2, "LEFT": 1}
GO_MOVES = ("FORWARD", "LEFT", "RIGHT")

SCENARIOS = {
    "left_vs_straight": dict(title="Left turn vs oncoming straight", m1="LEFT", a2="N", m2="STRAIGHT", delay=0.0,
                             text="Car 1 turns left while Car 2 drives straight from the opposite side."),
    "crossing_right": dict(title="Crossing roads: car from the right", m1="STRAIGHT", a2="E", m2="STRAIGHT", delay=0.0,
                           text="Both go straight; Car 2 comes from Car 1's right, so Car 1 yields."),
    "crossing_left": dict(title="Crossing roads: car from the left", m1="STRAIGHT", a2="W", m2="STRAIGHT", delay=0.0,
                          text="Both go straight; Car 2 comes from Car 1's left, so Car 2 yields."),
    "merge": dict(title="Merge into the same lane", m1="LEFT", a2="N", m2="RIGHT", delay=0.0,
                  text="Both turn into the same exit lane; the right turn goes first."),
    "no_conflict": dict(title="No conflict: both may go", m1="RIGHT", a2="N", m2="STRAIGHT", delay=0.0,
                        text="Car 1 turns right, Car 2 drives straight: the paths never cross."),
    "late_arrival": dict(title="Car 2 arrives later", m1="LEFT", a2="N", m2="STRAIGHT", delay=4.0,
                         text="Car 2 appears 4 s later; Car 1 may already be past the crossing."),
}


def _right(h): return (h[1], -h[0])
def _left(h): return (-h[1], h[0])


class Path:
    def __init__(self, pts):
        self.pts = pts
        self.cum = [0.0]
        for i in range(1, len(pts)):
            self.cum.append(self.cum[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
        self.length = self.cum[-1]

    def xy(self, s):
        s = max(0.0, min(self.length, s))
        i = bisect.bisect_right(self.cum, s) - 1
        i = max(0, min(len(self.pts) - 2, i))
        seg = self.cum[i + 1] - self.cum[i]
        t = 0.0 if seg <= 0 else (s - self.cum[i]) / seg
        return (self.pts[i][0] + (self.pts[i + 1][0] - self.pts[i][0]) * t, self.pts[i][1] + (self.pts[i + 1][1] - self.pts[i][1]) * t)

    def at(self, s):
        x, y = self.xy(s)
        x2, y2 = self.xy(s + 0.15)
        x1, y1 = self.xy(s - 0.15)
        return x, y, math.atan2(y2 - y1, x2 - x1)


_PATHS = {}
def get_path(approach, maneuver):
    key = (approach, maneuver)
    if key in _PATHS: return _PATHS[key]
    h = HEAD[approach]; r = _right(h)
    he = _left(h) if maneuver == "LEFT" else _right(h) if maneuver == "RIGHT" else h
    re = _right(he)
    start = (-h[0] * SPAWN + r[0] * LANE, -h[1] * SPAWN + r[1] * LANE)
    p0 = (-h[0] * HALF + r[0] * LANE, -h[1] * HALF + r[1] * LANE)
    p2 = (he[0] * HALF + re[0] * LANE, he[1] * HALF + re[1] * LANE)
    end = (he[0] * SPAWN + re[0] * LANE, he[1] * SPAWN + re[1] * LANE)
    def line(p, q, n): return [(p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n) for i in range(n + 1)]
    pts = line(start, p0, 110)
    if maneuver in ("LEFT", "RIGHT"):
        dx, dy = p2[0] - p0[0], p2[1] - p0[1]
        a = dx * h[0] + dy * h[1]
        c = (p0[0] + a * h[0], p0[1] + a * h[1])
        for i in range(1, 61):
            t = i / 60.0
            pts.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p2[0],
                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p2[1]))
    else:
        pts += line(p0, p2, 60)[1:]
    pts += line(p2, end, 110)[1:]
    _PATHS[key] = Path(pts)
    return _PATHS[key]


_ZONES = {}
def conflict_zone(pa_key, pb_key):
    """Where do the two paths come close? Returns (a1, b1, a2, b2, cx, cy) in path distances, or None."""
    k = (pa_key, pb_key)
    if k in _ZONES: return _ZONES[k]
    pa, pb = get_path(*pa_key), get_path(*pb_key)
    A = [(i * 0.25, pa.xy(i * 0.25)) for i in range(int(pa.length / 0.25) + 1)]
    B = [(i * 0.25, pb.xy(i * 0.25)) for i in range(int(pb.length / 0.25) + 1)]
    near = [(sa, sb, (xa + xb) / 2, (ya + yb) / 2) for sa, (xa, ya) in A for sb, (xb, yb) in B
            if math.hypot(xa - xb, ya - yb) < CONFLICT_DIST]
    z = None
    if near:
        z = (min(n[0] for n in near), max(n[0] for n in near), min(n[1] for n in near), max(n[1] for n in near),
             sum(n[2] for n in near) / len(near), sum(n[3] for n in near) / len(near))
    _ZONES[k] = z
    _ZONES[(pb_key, pa_key)] = None if z is None else (z[2], z[3], z[0], z[1], z[4], z[5])
    return z


class Car:
    def __init__(self, cid, label, physical, vnom):
        self.id, self.label, self.physical, self.vnom = cid, label, physical, vnom
        self.reset("S" if cid == 1 else "N", "STRAIGHT", 0.0)

    def reset(self, approach, maneuver, delay):
        self.approach, self.maneuver, self.delay = approach, maneuver, delay
        self.path = get_path(approach, maneuver)
        self.s = 0.0; self.v = 0.0
        self.status = "IDLE"; self.decision = "IDLE"; self.reason = ""; self.rule = ""
        self.go_until = -1.0; self.manual_go = False; self.turn_t = -99.0
        self.started = (self.id == 2 and delay <= 0)
        self.done_t = None

    @property
    def done(self): return self.s >= self.path.length - 0.01

    @property
    def inside(self): return self.s >= S_IN - 0.01 and not self.done

    def key(self): return (self.approach, self.maneuver)

    def pose(self):
        x, y, th = self.path.at(self.s)
        return x, y, th


class V2VSystem:
    def __init__(self, scenario="left_vs_straight"):
        self.lock = threading.RLock()
        self.cars = {1: Car(1, "CAR 1 - ELEGOO (physical)", True, 2.5), 2: Car(2, "CAR 2 - virtual", False, 3.0)}
        self.t = 0.0; self.gate_on = False; self.link_down = False; self.emergency = False
        self.loop = True
        self.last_rx = 0.0; self.owner = None; self.conflict = {"active": False}
        self.reasoning = ["Waiting for a vehicle to declare its intention."]
        self.log = deque(maxlen=120); self._last_hb = -9.0; self._last_dec = {}
        self.scenario = scenario; self.running = False; self.thread = None
        self.last_step_wall = time.time(); self.force_error = False
        self.set_scenario(scenario)

    # ------------------------------------------------------------ control API
    def _log(self, frm, to, typ, payload=None):
        self.log.append({"t": round(self.t, 2), "wall": time.strftime("%H:%M:%S"), "from": frm, "to": to, "type": typ, "payload": payload or {}})

    def set_scenario(self, key):
        with self.lock:
            sc = SCENARIOS.get(key)
            if not sc: return False
            self.scenario = key
            self._restart(sc["m1"], sc["a2"], sc["m2"], sc["delay"], keep_speed=True)
            self._log("SYSTEM", "ALL", "SCENARIO", {"name": sc["title"]})
            return True

    def configure_car2(self, approach=None, maneuver=None, speed=None, delay=None):
        with self.lock:
            c2 = self.cars[2]
            a = approach if approach in ("N", "E", "W") else c2.approach
            m = maneuver if maneuver in RANK else c2.maneuver
            if speed is not None: c2.vnom = max(1.0, min(6.0, float(speed)))
            d = c2.delay if delay is None else max(0.0, min(15.0, float(delay)))
            self.scenario = "custom"
            self._restart(self.cars[1].maneuver, a, m, d, keep_speed=True)

    def _restart(self, m1, a2, m2, delay, keep_speed=False):
        c1, c2 = self.cars[1], self.cars[2]
        c1.reset("S", m1, 0.0); c2.reset(a2, m2, delay)
        self.owner = None; self.conflict = {"active": False}; self._last_dec = {}
        self.reasoning = ["Waiting for a vehicle to declare its intention."]

    def reset(self): self.set_scenario(self.scenario if self.scenario in SCENARIOS else "left_vs_straight")

    def set_gate(self, on):
        with self.lock: self.gate_on = bool(on); self._log("SYSTEM", "CAR1", "GATE", {"apply_to_physical_car": self.gate_on})

    def set_link(self, up):
        with self.lock:
            self.link_down = not up
            if up: self.last_rx = self.t
            self._log("SYSTEM", "ALL", "LINK_RESTORED" if up else "LINK_CUT", {})

    def set_emergency(self, on):
        with self.lock: self.emergency = bool(on)

    def manual_go(self, go, maneuver=None):
        """Test without the driver AI: tell Car 1 to go (or hold)."""
        with self.lock:
            c1 = self.cars[1]
            if maneuver in RANK and not c1.inside and maneuver != c1.maneuver:
                c1.maneuver = maneuver; c1.path = get_path(c1.approach, maneuver)
            c1.manual_go = bool(go)

    def driver_command(self, movement):
        """Called every tick by the Driver Intent AI with what the driver asked the car to do (before any V2V blocking)."""
        with self.lock:
            c1 = self.cars[1]
            if movement in GO_MOVES:
                c1.go_until = self.t + HANG
                m = None
                if movement == "LEFT": m, c1.turn_t = "LEFT", self.t
                elif movement == "RIGHT": m, c1.turn_t = "RIGHT", self.t
                elif self.t - c1.turn_t > 4.0: m = "STRAIGHT"
                if m and not c1.inside and m != c1.maneuver:
                    c1.maneuver = m; c1.path = get_path(c1.approach, m)

    def gate(self, movement):
        """The physical car's permission. Returns (allowed, reason). Only ever blocks, never adds movement."""
        with self.lock:
            if not self.gate_on or movement not in GO_MOVES: return True, ""
            if time.time() - self.last_step_wall > 1.0: return False, "V2V stopped updating: default STOP"
            c1 = self.cars[1]
            if self.emergency: return False, "V2V: emergency stop"
            if c1.decision == "PROCEED": return True, ""
            if c1.decision == "WAIT": return False, "V2V WAIT: " + c1.reason
            return False, "V2V " + c1.decision + ": " + (c1.reason or "not sure, stopping")

    # ------------------------------------------------------------ simulation step
    def _comm_ok(self):
        if self.link_down: return False
        self.last_rx = self.t
        return True

    def _intent_known(self, c):
        if c.done: return False
        if c.id == 2: return c.started
        return c.manual_go or self.t < c.go_until or c.inside

    def _go_allowed(self, c):
        if c.id == 2: return c.started
        return c.manual_go or self.t < c.go_until or c.inside

    def _committed(self, c, za):
        front = c.s + CAR_L / 2
        stop_d = c.v * c.v / (2 * A_BRAKE) + 0.2
        return front + stop_d >= za - 0.5 - 0.0

    def _times(self, c, z):
        a = z[0] - CAR_L / 2 - MARGIN; b = z[1] + CAR_L / 2 + MARGIN
        return max(0.0, a - c.s) / c.vnom, max(0.0, b - c.s) / c.vnom, a, b

    def _arbitrate(self, comm):
        c1, c2 = self.cars[1], self.cars[2]
        for c in (c1, c2):
            c.decision = "PROCEED" if self._intent_known(c) else "IDLE"; c.reason = "" if c.decision == "IDLE" else "clear"; c.rule = ""
        self.conflict = {"active": False}
        if self.force_error: raise RuntimeError("forced error")
        if not comm:
            for c in (c1, c2):
                c.decision = "STOP"; c.reason = "V2V link lost: default STOP"; c.rule = "SAFETY"
            self.conflict = {"active": False, "link_lost": True}
            self.reasoning = ["The V2V link is lost. Without the other vehicle's intention the system cannot be sure: both vehicles STOP."]
            return
        k1, k2 = self._intent_known(c1), self._intent_known(c2)
        if not (k1 and k2):
            self.owner = None
            self.reasoning = ["Only one vehicle has declared an intention: no conflict is possible, it may proceed." if (k1 or k2)
                              else "Waiting for a vehicle to declare its intention."]
            return
        z = conflict_zone(c1.key(), c2.key())
        if z is None:
            self.owner = None
            self.reasoning = [f"Car 1 ({c1.maneuver} from {SIDE[c1.approach]}) and Car 2 ({c2.maneuver} from {SIDE[c2.approach]}) never cross paths.",
                              "No conflict: both vehicles PROCEED."]
            for c in (c1, c2): c.reason = "paths do not cross"
            return
        z2 = (z[2], z[3], z[0], z[1], z[4], z[5])
        t1 = self._times(c1, z); t2 = self._times(c2, z2)
        overlap = (t1[0] < t2[1] + TIME_MARGIN) and (t2[0] < t1[1] + TIME_MARGIN)
        owner = self.cars.get(self.owner) if self.owner else None
        if owner is not None:
            zo = z if owner.id == 1 else z2
            if owner.done or owner.s - CAR_L / 2 - 0.4 > zo[1]:
                owner = None; self.owner = None
        info = {"active": False, "x": z[4], "y": z[5]}
        if not overlap and owner is None:
            self.reasoning = [f"Paths cross at the centre, but Car 1 needs {t1[0]:.1f}-{t1[1]:.1f} s and Car 2 {t2[0]:.1f}-{t2[1]:.1f} s: the time windows do not overlap.",
                              "No conflict right now: both vehicles PROCEED."]
            for c in (c1, c2): c.reason = "time windows do not overlap"
            self.conflict = dict(info); return
        if owner is None:
            owner, rule = self._choose(c1, c2, z, z2, t1, t2)
            self.owner = owner.id; self.owner_rule = rule
        else: rule = getattr(self, "owner_rule", "")
        loser = c2 if owner.id == 1 else c1
        tl = t1 if loser.id == 1 else t2; to = t2 if loser.id == 1 else t1
        owner.decision, owner.reason, owner.rule = "PROCEED", "has priority (" + rule.split(":")[0] + ")", rule.split(":")[0]
        loser.decision, loser.reason, loser.rule = "WAIT", rule.split(":", 1)[1].strip() if ":" in rule else rule, rule.split(":")[0]
        info.update(active=True, rule=rule, owner=owner.id, loser=loser.id)
        self.conflict = info
        self.reasoning = [
            f"Car 1 ({c1.maneuver} from {SIDE[c1.approach]}) and Car 2 ({c2.maneuver} from {SIDE[c2.approach]}) would be in the crossing together.",
            f"Estimated crossing time: Car 1 {t1[0]:.1f} to {t1[1]:.1f} s, Car 2 {t2[0]:.1f} to {t2[1]:.1f} s from now. Overlap detected.",
            f"Decision by {rule}",
            f"Car {owner.id} PROCEEDS. Car {loser.id} WAITS until Car {owner.id} has cleared the crossing."]

    def _choose(self, a, b, za, zb, ta, tb):
        ca, cb = self._committed(a, za[0]), self._committed(b, zb[0])
        if ca != cb:
            w = a if ca else b
            return w, f"R1: Car {w.id} is already committed and cannot stop before the crossing"
        if RANK[a.maneuver] != RANK[b.maneuver]:
            w = a if RANK[a.maneuver] > RANK[b.maneuver] else b
            return w, f"R2: a {w.maneuver.lower()} movement goes before a left turn: the other car waits"
        ha, hb = HEAD[a.approach], HEAD[b.approach]
        if abs(ha[0] * hb[0] + ha[1] * hb[1]) < 0.5:        # roads cross at right angles
            ra, rb = _right(ha), _right(hb)
            b_on_a_right = (-hb[0] * ra[0] - hb[1] * ra[1]) > 0.5
            a_on_b_right = (-ha[0] * rb[0] - ha[1] * rb[1]) > 0.5
            if b_on_a_right and not a_on_b_right: return b, "R3: yield to the car coming from the right"
            if a_on_b_right and not b_on_a_right: return a, "R3: yield to the car coming from the right"
        if abs(ta[0] - tb[0]) > 0.4:
            w = a if ta[0] < tb[0] else b
            return w, f"R4: Car {w.id} arrives first ({min(ta[0], tb[0]):.1f} s vs {max(ta[0], tb[0]):.1f} s)"
        w = b if a.physical else a
        return w, "R5: tie, the physical car waits (safest choice)"

    def _target_speed(self, c):
        if c.decision == "STOP" or self.emergency: return 0.0, A_BRAKE * 2
        if not self._go_allowed(c): return 0.0, A_BRAKE * 2
        if c.decision == "WAIT" or c.decision == "IDLE":
            if c.s <= S_IN - CAR_L / 2:
                return min(c.vnom, math.sqrt(2 * 0.8 * A_BRAKE * max(0.0, S_STOP - c.s))), A_BRAKE
            return 0.0, A_BRAKE
        return c.vnom, A_BRAKE

    def _move(self, dt):
        for c in self.cars.values():
            if c.id == 2 and not c.started:
                c.delay -= dt
                if c.delay <= 0: c.started = True; self._log("CAR2", "CAR1", "HELLO", {"approach": c.approach, "maneuver": c.maneuver})
                continue
            if c.done: continue
            tgt, a = self._target_speed(c)
            if c.v < tgt: c.v = min(tgt, c.v + A_ACC * dt)
            else: c.v = max(tgt, c.v - a * dt)
            c.s = min(c.path.length, c.s + c.v * dt)
            if c.done: c.done_t = self.t
            if c.decision == "STOP": c.status = "STOPPED"
            elif c.done: c.status = "CLEARED"
            elif c.inside: c.status = "CROSSING" if c.s < S_IN + HALF * 2 + 0.5 else "LEAVING"
            elif c.decision == "WAIT" and c.v < 0.1: c.status = "WAITING"
            elif c.v > 0.05: c.status = "APPROACHING"
            else: c.status = "IDLE" if not self._intent_known(c) else "READY"

    def _announce(self):
        for c in self.cars.values():
            if not self._intent_known(c): continue
            sig = (c.approach, c.maneuver)
            if self._last_dec.get(("intent", c.id)) != sig:
                self._last_dec[("intent", c.id)] = sig
                z = conflict_zone(self.cars[1].key(), self.cars[2].key()) if self._intent_known(self.cars[1]) and self._intent_known(self.cars[2]) else None
                eta = round(max(0.0, S_IN - c.s - CAR_L / 2) / c.vnom, 1)
                self._log(f"CAR{c.id}", f"CAR{3 - c.id}", "INTENT", {"from": SIDE[c.approach], "maneuver": c.maneuver, "eta_s": eta, "speed": round(c.vnom, 1)})
            dsig = (c.decision, c.rule)
            if self._last_dec.get(("dec", c.id)) != dsig and c.decision != "IDLE":
                self._last_dec[("dec", c.id)] = dsig
                self._log("ARBITER", f"CAR{c.id}", c.decision, {"reason": c.reason})
        if self.t - self._last_hb >= 2.0:
            self._last_hb = self.t
            self._log("CAR1", "CAR2", "HEARTBEAT", {"link": "DOWN" if self.link_down else "OK"})

    def _housekeeping(self):
        if not self.loop: return
        c1, c2 = self.cars[1], self.cars[2]
        if c2.done and self.t - (c2.done_t or self.t) > 3.0:
            c2.reset(c2.approach, c2.maneuver, 2.0); self.owner = None
        if c1.done and self.t - (c1.done_t or self.t) > 3.0:
            c1.reset("S", c1.maneuver, 0.0); self.owner = None

    def step(self, dt):
        with self.lock:
            self.t += dt
            try:
                comm = self._comm_ok()
                self._arbitrate(comm)
            except Exception as e:
                for c in self.cars.values(): c.decision = "STOP"; c.reason = "uncertain, default STOP (" + str(e) + ")"; c.rule = "SAFETY"
                self.conflict = {"active": False, "error": True}
                self.reasoning = ["The system is not sure what is happening, so both vehicles STOP."]
            self._move(dt)
            self._announce()
            self._housekeeping()
            self.last_step_wall = time.time()

    # ------------------------------------------------------------ thread + snapshot
    def start(self):
        if self.running: return
        self.running = True
        def loop():
            last = time.time()
            while self.running:
                now = time.time(); dt = min(0.2, now - last); last = now
                try: self.step(dt)
                except Exception: pass
                time.sleep(0.04)
        self.thread = threading.Thread(target=loop, daemon=True); self.thread.start()

    def stop(self): self.running = False

    def snapshot(self):
        with self.lock:
            cars = []
            for c in self.cars.values():
                x, y, th = c.pose()
                p = c.path
                prev = [[round(p.xy(i * 0.5)[0], 2), round(p.xy(i * 0.5)[1], 2)] for i in range(int(p.length / 0.5) + 1)]
                cars.append({"id": c.id, "label": c.label, "physical": c.physical, "x": round(x, 3), "y": round(y, 3), "th": round(th, 4),
                             "s": round(c.s, 2), "v": round(c.v, 2), "vnom": c.vnom, "approach": c.approach, "side": SIDE[c.approach],
                             "maneuver": c.maneuver, "status": c.status, "decision": c.decision, "reason": c.reason, "rule": c.rule,
                             "declared": self._intent_known(c), "started": c.started, "delay": round(max(0.0, c.delay), 1), "path": prev,
                             "len": CAR_L, "wid": CAR_W})
            return {"t": round(self.t, 2), "scenario": self.scenario, "scenarios": {k: {"title": v["title"], "text": v["text"]} for k, v in SCENARIOS.items()},
                    "gate": self.gate_on, "link_ok": not self.link_down, "emergency": self.emergency, "conflict": self.conflict,
                    "reasoning": list(self.reasoning), "cars": cars, "log": list(self.log)[-40:],
                    "manual_go": self.cars[1].manual_go, "loop": self.loop,
                    "note": "Simulation only. A simulated decision does not guarantee real-world road safety."}

    def command(self, body):
        """JSON command from the web page."""
        cmd = body.get("cmd", "")
        if cmd == "scenario": return self.set_scenario(body.get("name", ""))
        if cmd == "gate": self.set_gate(body.get("on")); return True
        if cmd == "link": self.set_link(bool(body.get("up"))); return True
        if cmd == "go": self.manual_go(bool(body.get("go")), body.get("maneuver")); return True
        if cmd == "car2": self.configure_car2(body.get("approach"), body.get("maneuver"), body.get("speed"), body.get("delay")); return True
        if cmd == "reset": self.reset(); return True
        if cmd == "loop": self.loop = bool(body.get("on")); return True
        return False
