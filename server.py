#!/usr/bin/env python3
"""
GlassTune backend — powers the features a static HTML file can't do on its own:
  * Cross-device sync   (your account, queue, playlists & settings follow you)
  * Synced lyrics       (server-side fetch avoids browser CORS blocks)
  * Collaborative queues (share a room code; everyone edits the same queue)

Standard library only — no pip install needed.
Run:   python3 server.py            (then open http://localhost:8080)
       python3 server.py 9000       (custom port)
"""
import json, os, sys, threading, time, urllib.request, urllib.parse, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
ROOMS = {}                      # in-memory collaborative rooms
LOCK = threading.Lock()


# ---------------- persistence ----------------
def load_accounts():
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_accounts(acc):
    tmp = ACCOUNTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(acc, f)
    os.replace(tmp, ACCOUNTS_FILE)


# ---------------- lyrics ----------------
def clean_title(raw):
    """Best-effort split of a YouTube title into (artist, song)."""
    t = raw
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", t)          # drop (Official Video) etc.
    t = re.sub(r"(?i)\b(official|lyrics?|video|audio|hd|4k|mv|m/v|visualizer|live)\b", "", t)
    t = t.strip(" -–—|")
    if " - " in t:
        artist, song = t.split(" - ", 1)
    elif "-" in t:
        artist, song = t.split("-", 1)
    else:
        artist, song = "", t
    return artist.strip(), song.strip()


def _lrclib_get(params):
    url = "https://lrclib.net/api/get?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "GlassTune (github.com/viperwraith47)"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def _lrclib_search(q):
    url = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": q})
    req = urllib.request.Request(url, headers={"User-Agent": "GlassTune (github.com/viperwraith47)"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def _pack(rec, artist, song):
    """Turn an LRCLIB record into our lyrics response (synced preferred)."""
    synced = (rec.get("syncedLyrics") or "").strip()
    plain = (rec.get("plainLyrics") or "").strip()
    if not synced and not plain:
        return None
    return {"ok": True,
            "artist": rec.get("artistName") or artist,
            "song": rec.get("trackName") or song,
            "synced": synced,                 # LRC format ("[mm:ss.xx] line")
            "lyrics": plain.replace("\r\n", "\n"),
            "hasSync": bool(synced)}


def fetch_lyrics(raw_title):
    """Fetch time-synced (LRC) lyrics from LRCLIB, with plain-text fallback."""
    artist, song = clean_title(raw_title)
    # 1) precise get by artist+track (best chance of a synced match)
    for a, s in ([(artist, song), (song, artist)] if artist else []):
        try:
            rec = _lrclib_get({"artist_name": a, "track_name": s})
            packed = _pack(rec, a, s)
            if packed:
                return packed
        except Exception:
            pass
    # 2) fuzzy search — prefer the first result that has synced lyrics
    for q in ([("%s %s" % (artist, song)).strip(), song, raw_title]):
        if not q:
            continue
        try:
            results = _lrclib_search(q)
            if isinstance(results, list) and results:
                best = next((r for r in results if (r.get("syncedLyrics") or "").strip()), results[0])
                packed = _pack(best, artist, song)
                if packed:
                    return packed
        except Exception:
            continue
    return {"ok": False, "error": "No lyrics found for this track."}


# ---------------- HTTP handler ----------------
class Handler(BaseHTTPRequestHandler):
    server_version = "GlassTune/1.0"

    def log_message(self, *a):            # quiet console
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def do_OPTIONS(self):
        self._send(204, b"")

    # ---- reads ----
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        path = u.path

        if path == "/api/health":
            return self._send(200, {"ok": True, "service": "glasstune"})

        if path == "/api/lyrics":
            title = (q.get("title") or [""])[0]
            if not title:
                return self._send(400, {"ok": False, "error": "missing title"})
            return self._send(200, fetch_lyrics(title))

        if path == "/api/sync":
            user = (q.get("user") or [""])[0].lower()
            token = (q.get("token") or [""])[0]
            with LOCK:
                acc = load_accounts().get(user)
            if not acc or acc.get("token") != token:
                return self._send(403, {"ok": False, "error": "auth"})
            return self._send(200, {"ok": True, "data": acc.get("data", {})})

        if path == "/api/room":
            room = (q.get("room") or [""])[0].upper()
            st = ROOMS.get(room)
            if not st:
                return self._send(404, {"ok": False, "error": "no room"})
            return self._send(200, {"ok": True, **st})

        return self._serve_static(path)

    # ---- writes ----
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        b = self._body()

        if path == "/api/register":
            user = (b.get("user") or "").lower().strip()
            token = b.get("token") or ""
            if not user or not token:
                return self._send(400, {"ok": False, "error": "missing fields"})
            with LOCK:
                acc = load_accounts()
                if user in acc and acc[user].get("token") != token:
                    return self._send(409, {"ok": False, "error": "exists"})
                if user not in acc:
                    acc[user] = {"token": token, "email": b.get("email", ""),
                                 "username": b.get("username", user), "data": {}}
                    save_accounts(acc)
            return self._send(200, {"ok": True})

        if path == "/api/login":
            user = (b.get("user") or "").lower().strip()
            token = b.get("token") or ""
            with LOCK:
                acc = load_accounts().get(user)
            if not acc or acc.get("token") != token:
                return self._send(403, {"ok": False, "error": "auth"})
            return self._send(200, {"ok": True, "data": acc.get("data", {}),
                                    "username": acc.get("username", user),
                                    "email": acc.get("email", "")})

        if path == "/api/sync":
            user = (b.get("user") or "").lower().strip()
            token = b.get("token") or ""
            with LOCK:
                acc = load_accounts()
                rec = acc.get(user)
                if not rec or rec.get("token") != token:
                    return self._send(403, {"ok": False, "error": "auth"})
                rec["data"] = b.get("data", {})
                save_accounts(acc)
            return self._send(200, {"ok": True})

        if path == "/api/room":
            room = (b.get("room") or "").upper().strip()
            if not room:
                return self._send(400, {"ok": False, "error": "missing room"})
            ROOMS[room] = {"queue": b.get("queue", []),
                           "curIndex": b.get("curIndex", -1),
                           "updated": time.time(),
                           "by": b.get("by", "")}
            return self._send(200, {"ok": True})

        return self._send(404, {"ok": False, "error": "unknown endpoint"})

    # ---- static files ----
    def _serve_static(self, path):
        if path == "/" or path == "":
            path = "/index.html"
        rel = path.lstrip("/")
        full = os.path.normpath(os.path.join(ROOT, rel))
        if not full.startswith(ROOT) or not os.path.isfile(full):
            return self._send(404, "Not found", "text/plain")
        ctype = {
            ".html": "text/html; charset=utf-8", ".js": "text/javascript",
            ".css": "text/css", ".json": "application/json",
            ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml",
        }.get(os.path.splitext(full)[1], "application/octet-stream")
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("GlassTune server running →  http://localhost:%d" % port)
    print("Cross-device sync, lyrics and collaborative queues are now live.")
    print("Press Ctrl+C to stop.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
