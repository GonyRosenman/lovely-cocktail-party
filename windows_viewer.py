"""Local loopback Windows/WSL2 Live Studio viewer for Lovely Cocktail Party.

Serves web/live_viewer.html on 127.0.0.1 and streams real 250ms Room + Love telemetry
events over SSE from approved local fixtures (demo/ or prepared public work/meetings/).
Never opens a microphone or binds to a non-loopback interface.
"""
import argparse
import json
import queue
import struct
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

from engines import ROOT, np, read
from live_room import Room
from service import HOP

HTML_PATH = ROOT / "web" / "live_viewer.html"


def available_clips():
    clips = [
        {"id": "demo_session", "label": "Demo Session (A -> Guest -> B -> Overlap, 12s)"},
        {"id": "demo_mix", "label": "Demo Mix (Simultaneous A + B)"},
    ]
    bns = ROOT / "work" / "meetings" / "ICSI-Bns001"
    if (bns / "case.json").exists():
        clips.append({"id": "icsi_bns001_overlap", "label": "ICSI-Bns001 Overlap (Public CC-BY-4.0, 20s)"})
        clips.append({"id": "icsi_bns001_fixed", "label": "ICSI-Bns001 Fixed (Public CC-BY-4.0, 20s)"})
    return clips


class StudioState:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.stop_flag = threading.Event()
        self.worker = None
        self.subs = []
        self.last_telemetry = {"available": False}
        self.proc = psutil.Process()

    def rss_mib(self):
        return round(self.proc.memory_info().rss / 1048576.0, 2)

    def broadcast(self, payload):
        data = json.dumps(payload, ensure_ascii=False)
        with self.lock:
            dead = []
            for q in self.subs:
                try:
                    q.put_nowait(data)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self.subs.remove(q)

    def start(self, clip_id, review_overlap=True, paced=False, use_duet_gd=False):
        with self.lock:
            if self.running:
                return False
            self.running = True
            self.stop_flag.clear()
        self.broadcast({"type": "state", "running": True, "rss_mib": self.rss_mib()})
        self.worker = threading.Thread(
            target=self._run_replay, args=(clip_id, review_overlap, paced, use_duet_gd), daemon=True
        )
        self.worker.start()
        return True

    def stop(self):
        self.stop_flag.set()
        w = self.worker
        if w and w.is_alive():
            w.join(timeout=5.0)
        with self.lock:
            self.running = False
        self.broadcast({"type": "state", "running": False, "love_telemetry": self.last_telemetry, "rss_mib": self.rss_mib()})

    def _run_replay(self, clip_id, review_overlap, paced, use_duet_gd=False):
        room = Room(":memory:", review_overlap=review_overlap, use_duet_gd=use_duet_gd)
        try:
            if clip_id.startswith("icsi_bns001_"):
                kind = clip_id.removeprefix("icsi_bns001_")
                folder = ROOT / "work" / "meetings" / "ICSI-Bns001"
                meta = json.loads((folder / "case.json").read_text())
                refs_cache = ROOT / "work" / "cache" / "ICSI-Bns001_gallery.npz"
                if refs_cache.exists():
                    with np.load(refs_cache) as b:
                        for label, n, c in zip(b["labels"], b["counts"], b["db"]):
                            room.main.conn.execute("INSERT INTO voices_v1 VALUES(?,?,?,0)", (str(label), int(n), c.tobytes()))
                        room.main.conn.commit()
                        room.main.load()
                else:
                    for ref in meta["refs"]:
                        try:
                            room.engine.enroll(ref["speaker"], [read(folder / ref["path"])])
                        except ValueError:
                            continue
                desc = next(s for s in meta["examples"] if s["kind"] == kind)
                pcm = read(folder / desc["path"])
            else:
                for sp in ("A", "B"):
                    room.engine.enroll("קול " + sp, [read(ROOT / "demo" / f"{sp}{j}.flac") for j in range(3)])
                pcm = read(ROOT / "demo" / ("mix.flac" if clip_id == "demo_mix" else "session.flac"))

            room.command(dict(op="begin", source="mic", consensus=True, conference=True, diagnostics=True))
            n_hops = len(pcm) // HOP
            t0 = time.monotonic()
            for i in range(n_hops):
                if self.stop_flag.is_set():
                    break
                if paced:
                    wait = t0 + i * 0.25 - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                x = pcm[i * HOP : (i + 1) * HOP]
                pkt = struct.pack("<II", i + 1, 0) + x.astype("<f4").tobytes()
                e = room.feed(pkt)["event"]
                # Strip large raw base64 embeddings from UI SSE payload
                for lane in e.get("lanes", []):
                    lane.pop("embedding_f32", None)
                e.pop("recent_embedding_f32", None)
                telem = room.telemetry()
                self.last_telemetry = telem
                self.broadcast({"type": "hop", "event": e, "love_telemetry": telem, "rss_mib": self.rss_mib()})
            stop_res = room.command(dict(op="stop"))
            self.last_telemetry = stop_res.get("love_telemetry", self.last_telemetry)
        finally:
            room.close()
            with self.lock:
                self.running = False
            self.broadcast({"type": "state", "running": False, "love_telemetry": self.last_telemetry, "rss_mib": self.rss_mib()})


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def send_json(self, code, obj):
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                raw = HTML_PATH.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if self.path == "/api/health":
                self.send_json(200, {"ok": True, "running": state.running, "rss_mib": state.rss_mib()})
                return
            if self.path == "/api/clips":
                self.send_json(200, {"clips": available_clips()})
                return
            if self.path == "/api/telemetry":
                self.send_json(200, {"love_telemetry": state.last_telemetry, "rss_mib": state.rss_mib()})
                return
            if self.path == "/api/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                q = queue.Queue(maxsize=128)
                with state.lock:
                    state.subs.append(q)
                init = json.dumps({"type": "state", "running": state.running, "love_telemetry": state.last_telemetry, "rss_mib": state.rss_mib()})
                try:
                    self.wfile.write(f"data: {init}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    while True:
                        try:
                            msg = q.get(timeout=5.0)
                            self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    with state.lock:
                        if q in state.subs:
                            state.subs.remove(q)
                return
            self.send_json(404, {"error": "not found"})

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
            if self.path == "/api/start":
                ok = state.start(
                    body.get("clip", "demo_session"),
                    bool(body.get("review_overlap", True)),
                    bool(body.get("paced", False)),
                    bool(body.get("use_duet_gd", False)),
                )
                self.send_json(200 if ok else 409, {"started": ok})
                return
            if self.path == "/api/stop":
                state.stop()
                self.send_json(200, {"stopped": True})
                return
            self.send_json(404, {"error": "not found"})

    return Handler


def headless_check():
    """Bounded end-to-end verification of HTTP + SSE + Room + Love telemetry on demo/session.flac."""
    import resource_guard
    resource_guard.enter()

    state = StudioState()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
    srv.daemon_threads = True
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        html = urllib.request.urlopen(base + "/", timeout=5).read().decode("utf-8")
        assert "Lovely Cocktail Party" in html and "core/telemetry.blood" in html
        clips = json.loads(urllib.request.urlopen(base + "/api/clips", timeout=5).read())
        assert any(c["id"] == "demo_session" for c in clips["clips"])

        req = urllib.request.Request(
            base + "/api/start",
            data=json.dumps({"clip": "demo_session", "review_overlap": False, "paced": False}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        res = json.loads(urllib.request.urlopen(req, timeout=5).read())
        assert res["started"] is True

        # Wait cleanly for replay completion via /api/health
        for _ in range(180):
            h = json.loads(urllib.request.urlopen(base + "/api/health", timeout=5).read())
            if not h["running"]:
                break
            time.sleep(0.25)
        telem = json.loads(urllib.request.urlopen(base + "/api/telemetry", timeout=5).read())
        lt = telem["love_telemetry"]
        assert lt["available"] is True and lt["hops"] == 48 and lt["two_active_hops"] >= 6, telem
        print(json.dumps({"headless_viewer_ok": True, "port": port, **telem}, indent=2))
    finally:
        state.stop()
        srv.shutdown()
        srv.server_close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--headless-check", action="store_true")
    a = p.parse_args()
    if a.headless_check:
        headless_check()
        return
    state = StudioState()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(state))
    srv.daemon_threads = True
    port = srv.server_address[1]
    print(f"http://127.0.0.1:{port}/", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.stop()
        srv.server_close()


if __name__ == "__main__":
    main()
