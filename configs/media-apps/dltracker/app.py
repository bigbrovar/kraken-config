"""dltracker: one page that follows each download from the seedbox to the library.

Stages for every item Sonarr, Radarr or Lidarr grabbed:
  1. Seedbox   - qBittorrent progress, as the apps report it.
  2. Copy      - dune's rclone job copying it into /media/downloads.
                 Finished files plus rclone's *.partial files show progress.
  3. Import    - the app's own import state, then the import history.

Read only: it calls the apps' GET endpoints and reads the media share.
Standard library only, so the image is plain python.
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MEDIA = os.environ.get("MEDIA_ROOT", "/media")
DOWNLOADS = os.path.join(MEDIA, "downloads")
# Where the apps see the share. Same as MEDIA in the cluster; differs only when testing.
APP_MEDIA = os.environ.get("APP_MEDIA_ROOT", MEDIA).rstrip("/")


def loc(p):
    """Translate a path reported by an app into a path readable here."""
    if p and APP_MEDIA != MEDIA and (p == APP_MEDIA or p.startswith(APP_MEDIA + "/")):
        return MEDIA + p[len(APP_MEDIA):]
    return p or ""
REFRESH = int(os.environ.get("REFRESH_SECONDS", "30"))
HISTORY_HOURS = int(os.environ.get("HISTORY_HOURS", "48"))
UNTRACKED_DAYS = int(os.environ.get("UNTRACKED_DAYS", "7"))
PORT = int(os.environ.get("PORT", "8080"))

APPS = []
for name, ver, default in (("radarr", "v3", "http://radarr.media.svc.cluster.local:7878"),
                           ("sonarr", "v3", "http://sonarr.media.svc.cluster.local:8989"),
                           ("lidarr", "v1", "http://lidarr.media.svc.cluster.local:8686")):
    key = os.environ.get(name.upper() + "_API_KEY")
    if key:
        APPS.append({"name": name, "ver": ver, "key": key,
                     "url": os.environ.get(name.upper() + "_URL", default).rstrip("/")})

STATE = {"updated": None, "error": None, "data": None}
LOCK = threading.Lock()
_last_bytes = {"t": None, "b": None}


def api(app, path, **params):
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{app['url']}/api/{app['ver']}{path}?{q}",
                                 headers={"X-Api-Key": app["key"]})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def scan(path):
    """Bytes on dune for one download: finished files, partial files, newest write."""
    done = part = 0
    newest = 0.0
    nparts = 0
    if not os.path.exists(path):
        return {"exists": False, "done": 0, "partial": 0, "parts": 0, "mtime": 0}
    walk = [(os.path.dirname(path), [], [os.path.basename(path)])] if os.path.isfile(path) else os.walk(path)
    for root, _, files in walk:
        for f in files:
            try:
                st = os.stat(os.path.join(root, f))
            except OSError:
                continue
            newest = max(newest, st.st_mtime)
            if f.endswith(".partial"):
                part += st.st_size
                nparts += 1
            else:
                done += st.st_size
    return {"exists": True, "done": done, "partial": part, "parts": nparts, "mtime": newest}


def poster(app, rec):
    """Poster URL (TMDB, TVDB or the music cover) from the record the app sent."""
    obj = rec.get("movie") if app == "radarr" else rec.get("series") if app == "sonarr" else (
        rec.get("album") or rec.get("artist"))
    for img in (obj or {}).get("images") or []:
        if img.get("coverType") in ("poster", "cover") and img.get("remoteUrl"):
            return img["remoteUrl"]
    return None


def group_key(app, rec):
    """Items of one series or film share a key, so the page can group episodes."""
    if app == "sonarr":
        return f"sonarr:{rec.get('seriesId')}"
    if app == "radarr":
        return f"radarr:{rec.get('movieId')}"
    return f"lidarr:{rec.get('albumId')}"


# Client states that are normal, not errors.
BENIGN = ("downloading metadata", "is queued", "queued", "paused")


def client_error(rec):
    """Error text if the download client or the app reports a problem with this download.

    Radarr/Sonarr/Lidarr put the client's complaint in errorMessage and mark the
    item warning/failed, e.g. "qBittorrent is reporting an error" (disk full),
    "The download is stalled with no connections". Import problems are left to
    the import stage (blocked/failed)."""
    msg = (rec.get("errorMessage") or "").strip()
    status = (rec.get("status") or "").lower()
    tracked = (rec.get("trackedDownloadStatus") or "").lower()
    if msg and not any(b in msg.lower() for b in BENIGN):
        return msg
    if status in ("failed", "warning") and tracked == "error":
        return msg or "The download client reports an error"
    return None


def label(app, rec):
    """Human title: the film, series or album the release belongs to."""
    if app == "radarr" and rec.get("movie"):
        m = rec["movie"]
        return f"{m.get('title')} ({m.get('year')})"
    if app == "sonarr" and rec.get("series"):
        return rec["series"].get("title")
    if app == "lidarr":
        a = (rec.get("artist") or {}).get("artistName")
        b = (rec.get("album") or {}).get("title")
        return " - ".join(x for x in (a, b) if x) or None
    return None


def collect():
    now = time.time()
    since = (datetime.now(timezone.utc) - timedelta(hours=HISTORY_HOURS)).isoformat()
    # Imports older than the display window still count as "tracked" for the untracked list.
    since_known = (datetime.now(timezone.utc) - timedelta(days=UNTRACKED_DAYS)).isoformat()
    items = {}
    imports = {}
    failures = []
    known_roots = set()
    seen_fail = set()
    last_import = {}  # (app, film/episode/album) -> newest import date, to drop resolved failures

    def subject(n, h):
        return (n, label(n, h), h.get("movieId") or h.get("episodeId") or h.get("albumId"))

    for app in APPS:
        n = app["name"]
        inc = {"includeMovie": "true"} if n == "radarr" else (
            {"includeSeries": "true", "includeEpisode": "true"} if n == "sonarr" else
            {"includeArtist": "true", "includeAlbum": "true"})
        recs = api(app, "/queue", pageSize=2000, **inc).get("records", [])
        for r in recs:
            did = r.get("downloadId") or f"{n}:{r.get('id')}"
            it = items.get(did)
            if not it:
                it = items[did] = {
                    "app": n, "id": did, "release": r.get("title"), "what": label(n, r),
                    "size": r.get("size") or 0, "left": r.get("sizeleft") or 0,
                    "status": r.get("status"), "timeleft": r.get("timeleft"),
                    "state": r.get("trackedDownloadState"), "health": r.get("trackedDownloadStatus"),
                    "messages": [], "added": r.get("added"), "path": r.get("outputPath"),
                    "client": r.get("downloadClient"), "indexer": r.get("indexer"),
                    "quality": ((r.get("quality") or {}).get("quality") or {}).get("name"),
                    "episodes": 0, "poster": poster(n, r), "group": group_key(n, r),
                    "season": r.get("seasonNumber"),
                }
            it["episodes"] += 1
            for m in r.get("statusMessages") or []:
                for msg in m.get("messages") or []:
                    if msg not in it["messages"]:
                        it["messages"].append(msg)
            if r.get("errorMessage") and r["errorMessage"] not in it["messages"]:
                it["messages"].append(r["errorMessage"])
            err = client_error(r)
            if err and not it.get("error"):
                it["error"] = err

        # Only the window used below (UNTRACKED_DAYS). The paged /history call
        # fetched 3000 records with full series data each time (17 MB from
        # Sonarr), which kept the pod at its CPU limit. /history/since returns
        # oldest first; the loop below needs newest first.
        hist = api(app, "/history/since", date=since_known, **inc)
        hist = sorted(hist if isinstance(hist, list) else [], key=lambda h: (h.get("date", ""), h.get("id") or 0), reverse=True)
        for h in hist:
            if h.get("date", "") < since_known:
                break
            ev = h.get("eventType")
            data = h.get("data") or {}
            dropped = loc(data.get("droppedPath"))
            if dropped.startswith(DOWNLOADS + "/"):
                known_roots.add(dropped[len(DOWNLOADS) + 1:].split("/")[0])
            if h.get("date", "") < since:
                continue
            if ev in ("downloadFolderImported", "trackFileImported"):
                last_import.setdefault(subject(n, h), h.get("date", ""))
                did = h.get("downloadId") or h.get("sourceTitle")
                imp = imports.setdefault(did, {"app": n, "release": None, "what": label(n, h),
                                               "date": h.get("date"), "files": 0, "to": None,
                                               "quality": ((h.get("quality") or {}).get("quality") or {}).get("name"),
                                               "poster": poster(n, h)})
                imp["files"] += 1
                if dropped.startswith(DOWNLOADS + "/"):
                    top = dropped[len(DOWNLOADS) + 1:].split("/")[0]
                    known_roots.add(top)
                    imp["release"] = imp["release"] or top
                imp["release"] = imp["release"] or h.get("sourceTitle")
                to = loc(data.get("importedPath"))
                if to:
                    imp["to"] = os.path.dirname(to)[len(MEDIA) + 1:] if to.startswith(MEDIA) else os.path.dirname(to)
            elif ev in ("downloadFailed", "importFailed", "albumImportIncomplete"):
                key = (n, h.get("downloadId") or h.get("sourceTitle"))
                if key in seen_fail:
                    continue
                # Not worth showing: a failure someone marked by hand (a deliberate
                # swap or discard), or one whose film/episode was imported since.
                # History is newest first, so a later import has already been seen.
                why = data.get("message") or data.get("reason") or ""
                if why == "Manually marked as failed":
                    continue
                if last_import.get(subject(n, h), "") > h.get("date", ""):
                    continue
                seen_fail.add(key)
                failures.append({"app": n, "date": h.get("date"), "release": h.get("sourceTitle"),
                                 "what": label(n, h), "event": ev,
                                 "why": data.get("message") or data.get("reason") or ""})

    # Copy stage for every queued item.
    total_on_dune = 0
    syncing = False
    for it in items.values():
        p = loc(it.get("path"))
        if p and not p.startswith(DOWNLOADS):
            p = os.path.join(DOWNLOADS, os.path.basename(p.rstrip("/")))
        if p.startswith(DOWNLOADS + "/"):
            known_roots.add(p[len(DOWNLOADS) + 1:].split("/")[0])
        s = scan(p) if p else {"exists": False, "done": 0, "partial": 0, "parts": 0, "mtime": 0}
        size = it["size"] or 1
        have = s["done"] + s["partial"]
        total_on_dune += have
        recent = s["mtime"] and now - s["mtime"] < 180
        if it["left"] > 0:
            seed = "downloading"
        else:
            seed = "done"
        if s["parts"] or (recent and s["done"] < size * 0.99):
            copy = "copying"
            syncing = syncing or bool(recent)
        elif s["done"] >= size * 0.97:
            # rclone skips executables and junk, so a little short still counts.
            copy = "done"
        elif s["exists"] and s["done"] > 0:
            copy = "partly"
        else:
            copy = "waiting" if seed == "done" else "-"
        it["seed_pct"] = round(100 * (1 - it["left"] / size), 1) if it["size"] else 0
        it["copy_pct"] = round(min(100, 100 * have / size), 1) if it["size"] else 0
        it["have"] = have
        it["seed"] = seed
        it["copy"] = copy
        st = it.get("state") or ""
        msgs = it["messages"]
        if st == "importBlocked" and any("already imported" in m for m in msgs) and \
                all("already imported" in m or "sample" in m.lower() for m in msgs):
            # Everything real is in the library; only extras or samples are left.
            st = "imported"
        if st in ("importBlocked", "importPending") and copy != "done":
            # The app cannot judge files that are still arriving.
            st = "importPending"
            it["messages"] = []
        if st in ("imported",):
            stage = "imported"
        elif st in ("importing",):
            stage = "importing"
        elif st == "importBlocked":
            stage = "blocked"
        elif st in ("failed", "failedPending"):
            stage = "failed"
        elif seed == "downloading":
            stage = "seedbox"
        elif copy in ("waiting", "partly", "copying"):
            stage = "copy-" + copy if copy != "partly" else "copy-copying"
        else:
            stage = "import-pending"
        it["stage"] = stage
        # The "no files found" warning only means the copy has not finished yet.
        if copy != "done":
            it["messages"] = [m for m in it["messages"] if "No files found are eligible" not in m]

    # Untracked: recent things in downloads that no app is following.
    untracked = []
    try:
        for e in os.scandir(DOWNLOADS):
            if e.name.startswith(".") or e.name in known_roots or e.name == "incomplete":
                continue
            s = scan(e.path)
            mt = s["mtime"]  # newest file inside; folder times change for other reasons
            if not mt or now - mt > UNTRACKED_DAYS * 86400:
                continue
            untracked.append({"name": e.name, "size": s["done"] + s["partial"],
                              "copying": bool(s["parts"]), "mtime": mt})
    except OSError:
        pass
    untracked.sort(key=lambda x: -x["mtime"])

    # Copy speed from growth between refreshes.
    speed = None
    if _last_bytes["t"] and syncing:
        dt = now - _last_bytes["t"]
        db = total_on_dune - _last_bytes["b"]
        if dt > 0 and db >= 0:
            speed = db / dt
            if _last_bytes.get("speed"):
                speed = 0.5 * speed + 0.5 * _last_bytes["speed"]
    _last_bytes.update(t=now, b=total_on_dune, speed=speed)

    try:
        vfs = os.statvfs(MEDIA)
        disk = {"total": vfs.f_blocks * vfs.f_frsize, "free": vfs.f_bavail * vfs.f_frsize}
    except OSError:
        disk = None

    order = {"failed": 0, "blocked": 1, "copy-copying": 2, "seedbox": 3, "copy-waiting": 4,
             "import-pending": 5, "importing": 6, "imported": 7}
    queue = sorted(items.values(), key=lambda i: (order.get(i["stage"], 9), -(i["copy_pct"] or 0), i["release"] or ""))
    imps = sorted(imports.values(), key=lambda i: i["date"] or "", reverse=True)
    left_to_copy = sum(max(0, i["size"] - i["copy_pct"] * i["size"] / 100) for i in items.values()
                       if i["copy"] in ("waiting", "copying", "partly"))
    return {
        "queue": queue, "imports": imps, "failures": failures[:50], "untracked": untracked,
        "disk": disk, "syncing": syncing, "speed": speed, "left_to_copy": left_to_copy,
        "history_hours": HISTORY_HOURS, "apps": [a["name"] for a in APPS],
    }


def loop():
    while True:
        try:
            d = collect()
            with LOCK:
                STATE.update(data=d, updated=time.time(), error=None)
        except Exception as e:  # keep serving the last good data
            with LOCK:
                STATE.update(error=f"{type(e).__name__}: {e}")
        time.sleep(REFRESH)


PAGE = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"), "rb").read()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif self.path == "/api/status":
            with LOCK:
                body = json.dumps(STATE).encode()
            self._send(200, body, "application/json")
        elif self.path == "/healthz":
            with LOCK:
                ok = STATE["updated"] is not None and time.time() - STATE["updated"] < REFRESH * 10
            self._send(200 if ok else 503, b"ok" if ok else b"stale", "text/plain")
        else:
            self._send(404, b"not found", "text/plain")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    threading.Thread(target=loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
