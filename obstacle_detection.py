import time
class ObstacleSensor:
    def __init__(self,cfg,serial_reader=None):
        self.cfg=cfg; self.serial_reader=serial_reader
        self.distance_cm=None; self.last_update=0.0; self.valid=False
    def update(self):
        now=time.time()
        if self.cfg.mode=="simulation":
            self.valid=self.distance_cm is not None; self.last_update=now; return self.distance_cm
        r=self.serial_reader
        if r and r.latest_json and now-getattr(r,"last_rx",0)<=self.cfg.sensor_max_age_seconds:
            d=r.latest_json.get("distance_cm")
            if isinstance(d,(int,float)) and d>=0:
                self.distance_cm=float(d); self.last_update=now; self.valid=True; return self.distance_cm
        if now-self.last_update>self.cfg.sensor_max_age_seconds: self.valid=False
        return self.distance_cm
    def status(self):
        if not self.valid or self.distance_cm is None: return "INVALID"
        if self.distance_cm<=self.cfg.obstacle_stop_cm: return "STOP"
        if self.distance_cm<=self.cfg.obstacle_wait_cm: return "WAIT"
        return "CLEAR"
