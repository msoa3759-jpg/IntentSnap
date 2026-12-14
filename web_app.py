"""Driver Intent AI - web app hub.

Run this on the laptop that is connected to the ELEGOO robot's Wi-Fi (run_web.bat does it).
  Desktop:  http://localhost:8080
  Phone:    https://<laptop address>:8443   (join the same Wi-Fi; accept the one-time certificate warning)
The page can be installed like an app (browser menu -> Install / Add to Home Screen).
The robot link and the Arduino sketch are exactly the same as before.
"""
import json, mimetypes, os, socket, ssl, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
CERT_DIR = os.path.join(HERE, "certs")
MAX_BODY = 3_000_000
BRAIN = None


def lan_ip(robot_host="192.168.4.1"):
    """The address other devices on the robot's Wi-Fi use to reach this computer."""
    for target in (robot_host, "8.8.8.8"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect((target, 80))
            ip = s.getsockname()[0]; s.close()
            if ip and not ip.startswith("127."): return ip
        except Exception: pass
    return "127.0.0.1"


class Handler(BaseHTTPRequestHandler):
    timeout = 30
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args): pass

    # -------------------------------------------------- helpers
    def _send(self, code, body=b"", ctype="application/json", extra=None):
        if isinstance(body, str): body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)

    def _json(self, obj, code=200): self._send(code, json.dumps(obj))

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > MAX_BODY: self.close_connection = True; return None
        return self.rfile.read(n) if n else b""

    # -------------------------------------------------- GET
    def do_GET(self):
        path = self.path.split("?")[0]
        try:
            if path == "/api/state": return self._json(BRAIN.state or {"decision": "WAIT", "reason": "starting...", "info": BRAIN.info})
            if path == "/api/robotcam.mjpg": return self._robot_cam()
            if path == "/api/v2v": return self._json(BRAIN.v2v.snapshot())
            if path == "/": path = "/index.html"
            full = os.path.normpath(os.path.join(WEB, path.lstrip("/")))
            if not full.startswith(WEB + os.sep) or not os.path.isfile(full): return self._send(404, b"not found", "text/plain")
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if full.endswith(".webmanifest"): ctype = "application/manifest+json"
            with open(full, "rb") as f: data = f.read()
            self._send(200, data, ctype, {"Cache-Control": "no-cache"})
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError, socket.timeout): self.close_connection = True

    do_HEAD = do_GET

    def _robot_cam(self):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store"); self.send_header("Connection", "close")
        self.end_headers(); self.close_connection = True
        try:
            while BRAIN.running:
                jpg = BRAIN.robot_cam_jpeg()
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                self.wfile.flush(); time.sleep(0.1)
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError, socket.timeout, OSError): pass

    # -------------------------------------------------- POST
    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            body = self._body()
            if body is None: return self._send(413, b"too big", "text/plain")
            if path == "/api/frame": return self._json({"ok": BRAIN.submit_frame(body)})
            if path == "/api/audio": return self._json({"ok": BRAIN.submit_audio(body)})
            if path == "/api/emergency": BRAIN.trigger_emergency_stop(); return self._json({"ok": True})
            if path == "/api/release": BRAIN.release_emergency(); return self._json({"ok": True})
            if path == "/api/source":
                try: name = json.loads(body or b"{}").get("source", "")
                except Exception: name = ""
                return self._json({"source": BRAIN.set_source(name)})
            if path == "/api/v2v/cmd":
                try: req = json.loads(body or b"{}")
                except Exception: req = {}
                return self._json({"ok": bool(BRAIN.v2v.command(req))})
            if path == "/api/sim_distance" and BRAIN.cfg.mode == "simulation":   # for testing without a robot
                BRAIN.sim_distance = float(json.loads(body or b"{}").get("cm", 100)); return self._json({"ok": True})
            self._send(404, b"not found", "text/plain")
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError, socket.timeout): self.close_connection = True
        except Exception as e: self._json({"ok": False, "error": str(e)}, 500)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def ensure_cert():
    cert, key = os.path.join(CERT_DIR, "cert.pem"), os.path.join(CERT_DIR, "key.pem")
    if os.path.isfile(cert) and os.path.isfile(key): return cert, key
    os.makedirs(CERT_DIR, exist_ok=True)
    try:
        subprocess.check_call(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "3650",
                               "-subj", "/CN=Driver Intent AI", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return cert, key
    except Exception: return None, None


def serve(port, https=False, host="0.0.0.0"):
    srv = Server((host, port), Handler)
    if https:
        cert, key = ensure_cert()
        if not cert: return None
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(cert, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)   # handshake happens in the worker thread
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main(argv=None):
    global BRAIN
    argv = sys.argv[1:] if argv is None else argv
    from config import Config
    from web_core import Brain
    cfg = Config()
    BRAIN = Brain(cfg, sim=("--sim" in argv))
    ip = lan_ip(cfg.wifi_host)
    http_srv = serve(cfg.web_http_port, False)
    https_srv = None if "--no-https" in argv else serve(cfg.web_https_port, True)
    BRAIN.info = {"desktop_url": f"http://localhost:{cfg.web_http_port}",
                  "phone_url": f"https://{ip}:{cfg.web_https_port}" if https_srv else "",
                  "phone_http_url": f"http://{ip}:{cfg.web_http_port}"}
    print("=" * 60)
    print(" Driver Intent AI - web app is running" + ("  (SIMULATION)" if cfg.mode == "simulation" else ""))
    print(f"  This computer:  {BRAIN.info['desktop_url']}")
    if https_srv: print(f"  Phones/tablets: {BRAIN.info['phone_url']}   (same Wi-Fi; accept the certificate warning once)")
    else: print("  (HTTPS unavailable: phones cannot use camera/microphone. Install OpenSSL or keep certs/ from the zip.)")
    print("  Stop with Ctrl+C or by closing this window.")
    print("=" * 60)
    if "--no-browser" not in argv:
        try: webbrowser.open(BRAIN.info["desktop_url"])
        except Exception: pass
    try:
        while True: time.sleep(1)
    except KeyboardInterrupt: pass
    finally:
        BRAIN.shutdown()


if __name__ == "__main__": main()
