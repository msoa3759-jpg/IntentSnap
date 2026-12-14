import threading, time, urllib.request
import numpy as np, cv2

class RobotCamera:
    """Reads the ELEGOO robot's camera over Wi-Fi (MJPEG stream) in the background.
    Tries each stream address in turn; if none streams it falls back to polling single snapshots."""
    def __init__(self, stream_urls, snapshot_url=None):
        self.stream_urls = list(stream_urls); self.snapshot_url = snapshot_url
        self.frame = None; self.last = 0.0; self.status = "connecting..."; self.running = True
        threading.Thread(target=self._loop, daemon=True).start()

    def get(self):
        """(frame or None, status text). A frame older than 3 seconds counts as lost."""
        if self.frame is not None and time.time() - self.last > 3.0: return None, "signal lost"
        return self.frame, self.status

    def stop(self): self.running = False

    def _open(self, url): return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "DriverIntentAI"}), timeout=3)

    def _stream(self, url):
        with self._open(url) as r:
            buf = b""; self.status = "live"
            while self.running:
                chunk = r.read1(8192)
                if not chunk: raise ConnectionError("stream closed")
                buf += chunk
                while True:
                    a = buf.find(b"\xff\xd8")
                    if a < 0: buf = buf[-2:]; break
                    b = buf.find(b"\xff\xd9", a + 2)
                    if b < 0: buf = buf[a:]; break
                    img = cv2.imdecode(np.frombuffer(buf[a:b + 2], np.uint8), cv2.IMREAD_COLOR); buf = buf[b + 2:]
                    if img is not None: self.frame = img; self.last = time.time()
                if len(buf) > 3_000_000: buf = b""

    def _snapshots(self, n=40):
        for _ in range(n):
            if not self.running: return
            with self._open(self.snapshot_url) as r: data = r.read()
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if img is not None: self.frame = img; self.last = time.time(); self.status = "live (snapshots)"
            time.sleep(0.15)

    def _discover(self):
        """Ask the module's own web pages where the picture comes from, plus common ELEGOO/ESP32 addresses."""
        import re
        from urllib.parse import urlparse, urljoin
        base_url = (self.stream_urls + [self.snapshot_url or ""])[0] or "http://192.168.4.1"
        pu = urlparse(base_url); host = pu.hostname or "192.168.4.1"; root = f"http://{host}"
        found = []
        for page in (root + "/Test", root + "/", root + ":81/"):
            try:
                with self._open(page) as r: html = r.read(200000).decode("utf-8", "ignore")
            except Exception: continue
            for m in re.findall(r"""(?:src|href)\s*=\s*["']([^"']+)["']|["'](https?://[^"'\s<>]+)["']|["'](:?\d*/[A-Za-z0-9_./-]*(?:stream|capture|jpg|mjpeg|video)[A-Za-z0-9_./-]*)["']""", html):
                u = next((x for x in m if x), "")
                if not re.search(r"stream|capture|jpg|mjpe?g|video|snapshot|:81", u, re.I) or u.endswith((".js", ".css", ".ico")): continue
                found.append(urljoin(page, u) if not u.startswith(":") else root + u)
        defaults = [root + ":81/stream", root + "/stream", root + ":81/", root + "/capture", root + "/jpg", root + "/Test"]
        seen, out = set(), []
        for u in self.stream_urls + found + defaults + ([self.snapshot_url] if self.snapshot_url else []):
            if u and u not in seen: seen.add(u); out.append(u)
        return out

    def _try(self, url):
        """Return True if this address gives pictures (stream or single JPEG). Raises on failure."""
        with self._open(url) as r:
            ctype = (r.headers.get("Content-Type") or "").lower()
            if "multipart" in ctype or "mjpeg" in ctype or "octet" in ctype:
                self._stream_from(r); return True
            data = r.read(2_000_000)
            if "image" in ctype or data[:2] == b"\xff\xd8":
                img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                if img is not None:
                    self.frame = img; self.last = time.time(); self.snap_url = url; return True
            raise ValueError("not a picture (" + (ctype.split(";")[0] or "unknown type") + ")")

    def _stream_from(self, r):
        buf = b""; self.status = "live"
        while self.running:
            chunk = r.read1(8192)
            if not chunk: raise ConnectionError("stream closed")
            buf += chunk
            while True:
                a = buf.find(b"\xff\xd8")
                if a < 0: buf = buf[-2:]; break
                b = buf.find(b"\xff\xd9", a + 2)
                if b < 0: buf = buf[a:]; break
                img = cv2.imdecode(np.frombuffer(buf[a:b + 2], np.uint8), cv2.IMREAD_COLOR); buf = buf[b + 2:]
                if img is not None: self.frame = img; self.last = time.time()
            if len(buf) > 3_000_000: buf = b""

    def _loop(self):
        self.snap_url = None; self.good_url = None; self.fast_fails = 0
        while self.running:
            if self.good_url and self.fast_fails < 5:            # it worked before: just reconnect to the same address
                try:
                    self.snap_url = None
                    if self._try(self.good_url):
                        self.fast_fails = 0
                        if self.snap_url:
                            while self.running: self._try(self.good_url); time.sleep(0.15)
                except Exception as e:
                    self.fast_fails += 1; self.status = f"reconnecting to the robot camera ({type(e).__name__})..."
                time.sleep(min(2.0, 0.3 * (self.fast_fails + 1))); continue
            self.fast_fails = 0
            self.status = "looking for the camera address..."
            results = []
            for url in self._discover():
                if not self.running: return
                try:
                    if self._try(url):
                        self.good_url = url
                        if self.snap_url:   # single-picture address: keep polling it
                            self.status = "live (snapshots)"
                            while self.running:
                                self._try(url); time.sleep(0.15)
                        else: print("[robot camera] stream ended, retrying"); break
                except Exception as e:
                    msg = f"{url} -> {getattr(e, 'code', '') or type(e).__name__}"
                    results.append(msg); self.status = f"connecting... {msg}"
                    if self.frame is not None and time.time() - self.last < 3: break
            else:
                print("[robot camera] no working address. Tried:"); [print("   ", r) for r in results]
                codes = ", ".join(sorted({r.split(" -> ")[1] for r in results})) or "?"
                self.status = f"tried {len(results)} addresses ({codes}). See the console window for the list."
                time.sleep(3.0)
                continue
            self.snap_url = None
            time.sleep(1.0)

def fit_box(frame, w=320, h=240, text=None, live=False):
    """letterbox a frame into a w x h box (or draw a message when there is no picture)"""
    box = np.zeros((h, w, 3), np.uint8); box[:] = (20, 14, 8)
    if frame is not None:
        fh, fw = frame.shape[:2]; s = min(w / fw, h / fh); nw, nh = max(1, int(fw * s)), max(1, int(fh * s))
        box[(h - nh) // 2:(h - nh) // 2 + nh, (w - nw) // 2:(w - nw) // 2 + nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
        if live: cv2.circle(box, (14, 14), 5, (60, 60, 255), -1, cv2.LINE_AA); cv2.putText(box, "LIVE", (24, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    else:
        cv2.putText(box, "NO ROBOT CAMERA", (w // 2 - 92, h // 2 - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        if text:
            words, line, y = text.split(), "", h // 2 + 18
            for wd in words:
                if len(line + wd) > 34: cv2.putText(box, line, (12, y), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 120), 1, cv2.LINE_AA); line, y = "", y + 18
                line += wd + " "
            cv2.putText(box, line, (12, y), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 120), 1, cv2.LINE_AA)
    return box
