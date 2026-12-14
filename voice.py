import os,json,queue,threading,time
class VoiceModule:
    def __init__(self,cfg):
        self.cfg=cfg; self.model=None; self.rec=None; self.stream=None
        self.q=queue.Queue(); self.running=False
        self.last={"command":"UNKNOWN","text":"","confidence":0.0,"angle":0,"timestamp":0.0}
        self.lock=threading.Lock()
    def load(self):
        if not os.path.isdir(self.cfg.vosk_model_path):
            raise FileNotFoundError("Missing Vosk model: "+self.cfg.vosk_model_path)
        from vosk import Model,KaldiRecognizer
        self.model=Model(self.cfg.vosk_model_path)
        # Restrict recognition to our command phrases: far more accurate than free speech
        try:
            self.rec=KaldiRecognizer(self.model,self.cfg.sample_rate,json.dumps(self.grammar()))
        except Exception:
            self.rec=KaldiRecognizer(self.model,self.cfg.sample_rate)
    def grammar(self):
        c=self.cfg
        phrases=set(p for ps in c.command_phrases.values() for p in ps)
        steps=[p for ps in c.step_phrases.values() for p in ps]
        phrases.update(steps)
        for d in ("left","right","turn left","turn right"):
            for st in steps: phrases.add(d+" "+st)
        phrases={p for p in phrases if all(w.isalpha() for w in p.split())}   # the speech model says "one", not "1"
        words={w for p in phrases for w in p.split()}
        return sorted(phrases|words)+["[unk]"]
    def start(self):
        import sounddevice as sd
        self.stream=sd.RawInputStream(samplerate=self.cfg.sample_rate,blocksize=self.cfg.block_size,
            dtype="int16",channels=1,callback=self._cb)
        self.running=True; self.stream.start()
        threading.Thread(target=self._loop,daemon=True).start()
    def _cb(self,indata,frames,t,s): self.q.put(bytes(indata))
    # --- used by the web app: audio arrives from a browser (16 kHz, 16-bit mono) instead of the laptop microphone
    def start_external(self):
        if self.running: return
        self.running=True; threading.Thread(target=self._loop,daemon=True).start()
    def feed(self,data):
        if self.q.qsize()<60: self.q.put(bytes(data))   # drop audio rather than fall behind
    def _loop(self):
        while self.running:
            try: data=self.q.get(timeout=0.5)
            except queue.Empty: continue
            if self.rec.AcceptWaveform(data):
                text=json.loads(self.rec.Result()).get("text","").strip()
                if text:
                    cmd,conf,angle=self.parse_full(text)
                    if cmd=="UNKNOWN": continue  # ignore noise so a valid command stays until it expires
                    with self.lock: self.last={"command":cmd,"text":text,"confidence":conf,"angle":angle,"timestamp":time.time()}
    def parse(self,text):
        cmd,conf,_=self.parse_full(text); return cmd,conf
    def parse_full(self,text):
        """Returns (command, confidence, turn_angle).
        STOP | LEFT | RIGHT | TURN (a step with no direction: the head decides) | FORWARD | UNKNOWN"""
        t=text.lower(); c=self.cfg
        if any(p in t for p in c.command_phrases.get("stop",[])): return "STOP",0.95,0
        angle=0
        for a,ps in c.step_phrases.items():
            if any(p in t for p in ps): angle=int(a); break
        has_left=any(p in t for p in c.command_phrases.get("left",[]))
        has_right=any(p in t for p in c.command_phrases.get("right",[]))
        if has_left and has_right: return "UNKNOWN",0.0,0
        if has_left: return "LEFT",0.8,angle or c.default_turn_angle
        if has_right: return "RIGHT",0.8,angle or c.default_turn_angle
        if angle: return "TURN",0.8,angle
        if any(p in t for p in c.command_phrases.get("forward",[])): return "FORWARD",0.8,0
        return "UNKNOWN",0.0,0
    def get_result(self,now=None):
        now=now or time.time()
        with self.lock: r=dict(self.last)
        if r["timestamp"] and now-r["timestamp"]>self.cfg.command_expiry_seconds:
            r["command"]="EXPIRED"; r["confidence"]=0.0
        return r
    def stop(self):
        self.running=False
        if self.stream:
            try: self.stream.stop(); self.stream.close()
            except Exception: pass
