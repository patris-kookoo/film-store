#!/usr/bin/env python3
"""Film Store - personal film-simulation library and card packager for the Nikon Zf.

Runs on your own computer (http://127.0.0.1:8484). No dependencies. A phone on the same
Wi-Fi can open it through a private link (see phone_url) and download packages as zip files.
The only thing fetched from the internet is the reference photos on a film's page
(Wikimedia Commons).
"""
import expired
import hmac
import html
import io
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
import zipfile
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
NP3_DIR = ROOT / "np3"
OUT_DIR = ROOT / "output"
BACKUP_DIR = ROOT / "card-backup"
SAMPLES_DIR = ROOT / "samples"
STATE_FILE = ROOT / "state.json"
PORT = int(os.environ.get("FILMSTORE_PORT", "8484"))
MAX_SLOTS = 9
IMAGE_EXT = {".jpg", ".jpeg", ".nef", ".hif", ".heic", ".nrw"}
LOCK = threading.Lock()
LOCAL_ONLY = bool(os.environ.get("FILMSTORE_LOCAL_ONLY"))
KEY_FILE = ROOT / "phone-key.txt"

FILMS = expired.catalog()  # every film, then its expired version
BY_ID = {f["id"]: f for f in FILMS}


# ---------- state ----------
def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"loadouts": {}, "roll": None, "history": [], "favs": []}


def save_state(state):
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    tmp.replace(STATE_FILE)


def phone_key():
    """Secret that a phone must present. Kept between runs so a bookmark keeps working."""
    try:
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        key = ""
    if len(key) < 8:
        key = secrets.token_hex(5)
        KEY_FILE.write_text(key + "\n", encoding="utf-8")
    return key


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; this only picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def phone_url():
    ip = None if LOCAL_ONLY else lan_ip()
    return "http://%s:%d/?k=%s" % (ip, PORT, KEY) if ip and not ip.startswith("127.") else None


KEY = phone_key()


def np3_path(film_id):
    return NP3_DIR / (film_id + ".NP3")


# ---------- reference photos ----------
PACK_WORDS = re.compile(r"\b(box|boxes|boxed|cartridges?|canisters?|cassettes?|rolls?|rollfilm|packag\w*|packs?|"
                        r"film strip|expired|pellicules?|reel|\d+ film|film ex|35 ?mm film|120 film|135 film|sheet film)\b", re.I)


FILLER = {"film", "films", "black", "white", "bw", "color", "colour", "negative", "professional", "safety",
          "plus", "and", "the", "with", "original", "mm", "iso", "asa", "new", "old", "of", "a"}


def is_packaging(title, film):
    """A title that names the product and nothing else is a product shot, not a photo taken on the film."""
    if PACK_WORDS.search(title):
        return True
    own = set(re.findall(r"[a-z]+", (film["brand"] + " " + film["name"]).lower()))
    rest = [w for w in re.findall(r"[^\W\d_]+", title.lower()) if w not in own and w not in FILLER and len(w) > 1]
    return not rest


def commons_search(text, limit):
    query = urlencode({"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                       "gsrlimit": limit, "gsrsearch": text + " filetype:bitmap", "prop": "imageinfo",
                       "iiprop": "url|mime|extmetadata", "iiurlwidth": 640})
    req = Request("https://commons.wikimedia.org/w/api.php?" + query,
                  headers={"User-Agent": "FilmStore/1.0 (personal local app)"})
    with urlopen(req, timeout=12) as r:
        pages = json.loads(r.read().decode("utf-8")).get("query", {}).get("pages", {})
    return sorted(pages.values(), key=lambda p: p.get("index", 0))


def film_samples(film):
    """Photos of the packaging and photos shot on the film, from Wikimedia Commons. Cached in samples/."""
    cache = SAMPLES_DIR / (film["id"] + ".json")
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            pass
    name = re.sub(r"\s*\(.*?\)", "", film["name"]).strip()
    pages = commons_search(film["brand"] + " " + name + " box", 6)
    seen = {p["title"] for p in pages}
    pages += [p for p in commons_search(film["brand"] + " " + name, 24) if p["title"] not in seen]
    if len(pages) < 4:
        seen = {p["title"] for p in pages}
        pages += [p for p in commons_search('"%s"' % name, 24) if p["title"] not in seen]
    out = []
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        title = p["title"].split(":", 1)[-1].rsplit(".", 1)[0]
        if info.get("mime") != "image/jpeg" or not info.get("thumburl") or re.search(r"DXO|grain", title, re.I):
            continue
        meta = info.get("extmetadata", {})
        credit = re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")).strip()
        out.append({"thumb": info["thumburl"], "page": info.get("descriptionurl", ""), "title": title,
                    "credit": html.unescape(credit)[:80], "license": meta.get("LicenseShortName", {}).get("value", ""),
                    "pack": is_packaging(title, film)})
    out = out[:24]
    SAMPLES_DIR.mkdir(exist_ok=True)
    cache.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


# ---------- memory cards ----------
def card_roots():
    extra = os.environ.get("FILMSTORE_CARDS_DIR")
    if extra:
        return [Path(extra)]
    if sys.platform == "darwin":
        return [Path("/Volumes")]
    if sys.platform.startswith("win"):
        return []
    user = os.environ.get("USER", "")
    return [Path("/media") / user, Path("/run/media") / user, Path("/media")]


def find_cards():
    """A card is any mounted volume that has a DCIM folder (i.e. formatted in a camera)."""
    cards = []
    if sys.platform.startswith("win"):
        candidates = [Path(c + ":/") for c in "DEFGHIJKLMNOPQRSTUVWXYZ"]
    else:
        candidates = []
        for root in card_roots():
            try:
                candidates += [p for p in root.iterdir() if p.is_dir()]
            except OSError:
                pass
    for p in candidates:
        try:
            if (p / "DCIM").is_dir():
                cards.append({"path": str(p), "name": p.name or str(p)})
        except OSError:
            pass
    return cards


def card_frames(card):
    """Set of frames on the card. RAW+JPEG pairs count as one frame."""
    frames = set()
    dcim = Path(card) / "DCIM"
    for folder, _dirs, files in os.walk(dcim):
        for name in files:
            stem, ext = os.path.splitext(name)
            if ext.lower() in IMAGE_EXT and not name.startswith("."):
                frames.add(os.path.relpath(os.path.join(folder, stem), dcim))
    return frames


def frames_after(card, since):
    frames = set()
    dcim = Path(card) / "DCIM"
    for folder, _dirs, files in os.walk(dcim):
        for name in files:
            stem, ext = os.path.splitext(name)
            if ext.lower() in IMAGE_EXT and not name.startswith("."):
                try:
                    if os.path.getmtime(os.path.join(folder, name)) > since:
                        frames.add(os.path.relpath(os.path.join(folder, stem), dcim))
                except OSError:
                    pass
    return frames


def roll_progress(state, cards):
    """Update the active roll's frame count from whichever card is inserted."""
    roll = state.get("roll")
    if not roll or roll.get("finished"):
        return
    counted = None
    for c in cards:
        try:
            if roll.get("baseline") is not None:
                shot = len(card_frames(c["path"]) - set(roll["baseline"]))
            else:
                shot = len(frames_after(c["path"], roll["loaded_at"]))
        except OSError:
            continue
        counted = max(counted or 0, shot)
    if counted is not None:
        roll["shot"] = max(roll.get("shot", 0), counted)
        roll["counted_at"] = time.time()
        if roll["shot"] >= roll["frames"]:
            roll["finished"] = True
            state["history"].insert(0, {"film": roll["film"], "frames": roll["frames"],
                                        "shot": roll["shot"], "loaded_at": roll["loaded_at"],
                                        "ended_at": time.time(), "how": "finished"})
        save_state(state)


def roll_blocks(state):
    roll = state.get("roll")
    return bool(roll and not roll.get("finished"))


# ---------- packaging ----------
def safe_name(name):
    keep = "".join(ch if ch.isalnum() or ch in " -_" else " " for ch in name).strip()
    return " ".join(keep.split())[:60] or "package"


def cheat_sheet(title, film_ids, roll_frames=None):
    rows = []
    for i, fid in enumerate(film_ids, 1):
        f = BY_ID[fid]
        cam, rec = f["camera"], f["recipe"]
        has = np3_path(fid).exists()
        if has:
            how = "On the card as PICCON%02d.NP3 &rarr; import to slot C-%d" % (i, i)
        else:
            how = "<b>No file yet</b> &mdash; enter by hand: " + ", ".join(
                "%s %s" % (k.replace("_", " "), html.escape(str(v))) for k, v in rec.items())
        grain = "Off" if not cam["grain_intensity"] else "%s, intensity %d" % (cam["grain_size"], cam["grain_intensity"])
        rows.append("""<section><h2><span>%d</span>%s <small>%s</small></h2><p class=how>%s</p>
<table><tr><th>Film grain</th><td>%s</td></tr><tr><th>White balance</th><td>%s</td></tr>
<tr><th>Active D-Lighting</th><td>%s</td></tr><tr><th>ISO</th><td>%s</td></tr>
<tr><th>High ISO NR</th><td>%s</td></tr></table></section>""" % (
            i, html.escape(f["name"]), html.escape(f["brand"]), how, grain,
            html.escape(cam["wb"]), html.escape(cam["adl"]), html.escape(cam["iso"]), html.escape(cam["nr"])))
    intro = ("<p class=roll>Roll of %d frames. No changing film until the counter runs out.</p>" % roll_frames
             if roll_frames else "")
    return """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>%s</title><style>
body{font:16px/1.45 -apple-system,system-ui,sans-serif;max-width:640px;margin:0 auto;padding:20px;color:#1c1c1c}
h1{font-size:22px;margin:0 0 4px}.sub{color:#666;margin:0 0 18px}
section{border:1px solid #ddd;border-radius:10px;padding:14px 16px;margin:0 0 12px;break-inside:avoid}
h2{font-size:17px;margin:0 0 6px}h2 span{display:inline-block;width:26px;height:26px;line-height:26px;text-align:center;
background:#1c1c1c;color:#fff;border-radius:50%%;margin-right:8px;font-size:14px}h2 small{color:#777;font-weight:400}
.how{margin:0 0 8px;color:#444;font-size:14px}table{width:100%%;border-collapse:collapse;font-size:14px}
th{text-align:left;font-weight:500;color:#666;width:42%%;padding:3px 0}td{padding:3px 0}
.roll{background:#fff6d6;border-radius:8px;padding:10px 12px}ol{padding-left:20px;color:#444;font-size:14px}
</style><h1>%s</h1><p class=sub>Film Store cheat sheet &middot; %s</p>%s
<ol><li>Put the card in the camera.</li><li>Photo shooting menu &rarr; Manage Picture Control &rarr; Load/save &rarr; Copy to camera.</li>
<li>Pick each film and save it to the slot shown below.</li><li>Set the camera-side settings listed for the film you're shooting. These are not stored in the file.</li></ol>
%s""" % (html.escape(title), html.escape(title), time.strftime("%d %b %Y"), intro, "\n".join(rows))


def build_package(name, film_ids, card=None, roll_frames=None):
    """Write output/<name>/NIKON/CUSTOMPC/PICCONnn.NP3 + cheat sheet; optionally copy to the card."""
    out = OUT_DIR / safe_name(name)
    if out.exists():
        shutil.rmtree(out)
    pc_dir = out / "NIKON" / "CUSTOMPC"
    pc_dir.mkdir(parents=True)
    written, manual = [], []
    for i, fid in enumerate(film_ids, 1):
        src = np3_path(fid)
        if src.exists():
            dest = pc_dir / ("PICCON%02d.NP3" % i)
            shutil.copyfile(src, dest)
            written.append(dest.name)
        else:
            manual.append(BY_ID[fid]["name"])
    (out / "cheat-sheet.html").write_text(cheat_sheet(name, film_ids, roll_frames), encoding="utf-8")
    result = {"folder": str(out), "package": out.name, "files": written, "manual": manual,
              "card": None, "backup": None}
    if card:
        card_pc = Path(card) / "NIKON" / "CUSTOMPC"
        card_pc.mkdir(parents=True, exist_ok=True)
        old = [p for p in card_pc.iterdir() if p.suffix.upper() == ".NP3"]
        if old:  # never delete what was on the card: move it into the Film Store folder
            backup = BACKUP_DIR / time.strftime("%Y-%m-%d %H%M%S")
            backup.mkdir(parents=True, exist_ok=True)
            for p in old:
                shutil.move(str(p), str(backup / p.name))
            result["backup"] = str(backup)
        for fname in written:
            shutil.copyfile(pc_dir / fname, card_pc / fname)
        shutil.copyfile(out / "cheat-sheet.html", Path(card) / "film-store-cheat-sheet.html")
        result["card"] = card
    return result


# ---------- http ----------
class Handler(BaseHTTPRequestHandler):
    server_version = "FilmStore/1.0"

    def log_message(self, *args):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def fail(self, msg, code=400):
        self.send_json({"error": msg}, code)

    def allowed(self):
        """This computer is always allowed. Anything else (a phone) must present the key."""
        host = (self.headers.get("Host") or "").split(":")[0]
        self.remote = not (self.client_address[0] == "127.0.0.1" and host in ("127.0.0.1", "localhost"))
        if not self.remote:
            return True
        if LOCAL_ONLY:
            return False
        key = (parse_qs(urlparse(self.path).query).get("k") or [""])[0]
        if not key:
            cookie = SimpleCookie(self.headers.get("Cookie") or "").get("fs_key")
            key = cookie.value if cookie else ""
        return hmac.compare_digest(key.encode("utf-8"), KEY.encode("utf-8"))

    def do_GET(self):
        if not self.allowed():
            return self.fail("Open Film Store on your computer and use the phone link shown under Camera bag.", 403)
        path = urlparse(self.path).path
        if path == "/":
            body = (ROOT / "index.html").read_bytes().replace(
                b"<!--lut-->", b"<script>\n" + (ROOT / "lut.js").read_bytes() + b"</script>").replace(
                b"<!--fonts-->", b"<style>\n" + (ROOT / "fonts.css").read_bytes() + b"</style>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if self.remote:
                self.send_header("Set-Cookie", "fs_key=%s; Max-Age=31536000; Path=/; SameSite=Strict; HttpOnly" % KEY)
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/sheet":  # the cheat sheet of a prepared package
            name = safe_name((parse_qs(urlparse(self.path).query).get("name") or [""])[0])
            sheet = OUT_DIR / name / "cheat-sheet.html"
            if not sheet.is_file():
                return self.fail("That package no longer exists. Prepare it again.", 404)
            body = sheet.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/download":  # a package as a zip, for copying to the card from a phone
            name = safe_name((parse_qs(urlparse(self.path).query).get("name") or [""])[0])
            folder = OUT_DIR / name
            if not (folder / "cheat-sheet.html").is_file():
                return self.fail("That package no longer exists. Prepare it again.", 404)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for f in sorted(folder.rglob("*")):
                    if f.is_file():
                        z.write(f, f.relative_to(folder).as_posix())
            body = buf.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="%s.zip"' % name.encode("ascii", "ignore").decode())
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/state":
            with LOCK:
                state = load_state()
                cards = find_cards()
                roll_progress(state, cards)
            films = [dict(f, has_np3=np3_path(f["id"]).exists()) for f in FILMS]
            self.send_json({"films": films, "loadouts": state["loadouts"], "roll": state["roll"],
                            "history": state["history"][:30], "cards": [] if self.remote else cards,
                            "max_slots": MAX_SLOTS, "folder": str(ROOT), "remote": self.remote,
                            "favs": state.get("favs", []),
                            "phone_url": None if self.remote else phone_url()})
        elif path == "/api/samples":
            film = BY_ID.get((parse_qs(urlparse(self.path).query).get("id") or [""])[0])
            if not film:
                return self.fail("unknown film")
            if film["brand"] == "Fuji X Weekly":
                return self.send_json({"photos": []})
            try:
                self.send_json({"photos": film_samples(film)})
            except (OSError, ValueError):
                self.fail("Reference photos need an internet connection.", 502)
        else:
            self.fail("not found", 404)

    def read_body(self, limit):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            return None
        return self.rfile.read(n)

    def do_POST(self):
        if not self.allowed():
            return self.fail("local only", 403)
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != (self.headers.get("Host") or ""):
            return self.fail("local only", 403)
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if self.remote and url.path in ("/api/np3", "/api/np3/delete", "/api/open"):
            return self.fail("Do this in Film Store on the computer.", 403)
        if url.path == "/api/np3":  # raw file upload
            fid = (q.get("id") or [""])[0]
            if fid not in BY_ID:
                return self.fail("unknown film")
            data = self.read_body(5 * 1024 * 1024)
            if not data:
                return self.fail("empty or oversized file")
            NP3_DIR.mkdir(exist_ok=True)
            np3_path(fid).write_bytes(data)
            return self.send_json({"ok": True})
        if "json" not in (self.headers.get("Content-Type") or ""):
            return self.fail("json required")
        try:
            data = json.loads(self.read_body(1024 * 1024) or b"{}")
        except ValueError:
            return self.fail("bad json")
        try:
            with LOCK:
                self.route(url.path, data)
        except OSError as e:
            self.fail("File error: %s" % e, 500)

    def films_arg(self, data):
        ids = data.get("films") or []
        if not ids or len(ids) > MAX_SLOTS or any(i not in BY_ID for i in ids) or len(set(ids)) != len(ids):
            return None
        return ids

    def card_arg(self, data):
        card = data.get("card")
        if not card:
            return None, True
        if card in [c["path"] for c in find_cards()]:
            return card, True
        return None, False

    def route(self, path, data):
        state = load_state()
        if path == "/api/np3/delete":
            fid = data.get("id")
            if fid in BY_ID and np3_path(fid).exists():
                BACKUP_DIR.mkdir(exist_ok=True)
                shutil.move(str(np3_path(fid)), str(BACKUP_DIR / ("%s %s.NP3" % (fid, time.strftime("%Y-%m-%d %H%M%S")))))
            return self.send_json({"ok": True})
        if path == "/api/fav":
            fid = data.get("id")
            if fid not in BY_ID:
                return self.fail("unknown film")
            favs = [x for x in state.get("favs", []) if x != fid and x in BY_ID]
            if data.get("on"):
                favs.append(fid)
            state["favs"] = favs
            save_state(state)
            return self.send_json({"favs": favs})
        if path == "/api/loadout":
            ids = self.films_arg(data)
            name = safe_name(data.get("name") or "")
            if not ids:
                return self.fail("Pick 1 to %d films." % MAX_SLOTS)
            state["loadouts"][name] = ids
            save_state(state)
            return self.send_json({"ok": True, "name": name})
        if path == "/api/loadout/delete":
            state["loadouts"].pop(data.get("name"), None)
            save_state(state)
            return self.send_json({"ok": True})
        if path == "/api/package":
            if roll_blocks(state):
                return self.fail("A roll is loaded. Finish it or rewind early before changing film.", 409)
            ids = self.films_arg(data)
            card, ok = self.card_arg(data)
            if not ids:
                return self.fail("Pick 1 to %d films." % MAX_SLOTS)
            if not ok:
                return self.fail("That card is no longer connected.")
            return self.send_json(build_package(data.get("name") or "Camera bag", ids, card))
        if path == "/api/roll/load":
            if roll_blocks(state):
                return self.fail("A roll is already loaded. Finish it or rewind early first.", 409)
            fid, frames = data.get("film"), data.get("frames")
            card, ok = self.card_arg(data)
            if fid not in BY_ID or frames not in (12, 24, 36):
                return self.fail("Pick a film and a roll length of 12, 24 or 36.")
            if not ok:
                return self.fail("That card is no longer connected.")
            f = BY_ID[fid]
            result = build_package("Roll - %s %s" % (f["brand"], f["name"]), [fid], card, frames)
            state["roll"] = {"film": fid, "frames": frames, "loaded_at": time.time(), "shot": 0,
                             "finished": False, "card": card, "package": result["package"],
                             "baseline": sorted(card_frames(card)) if card else None}
            save_state(state)
            return self.send_json(result)
        if path == "/api/roll/rewind":
            roll = state.get("roll")
            if roll and not roll.get("finished"):
                if data.get("confirm") is not True:
                    return self.fail("Confirmation required.")
                state["history"].insert(0, {"film": roll["film"], "frames": roll["frames"],
                                            "shot": roll.get("shot", 0), "loaded_at": roll["loaded_at"],
                                            "ended_at": time.time(), "how": "rewound early"})
            state["roll"] = None
            save_state(state)
            return self.send_json({"ok": True})
        if path == "/api/open":  # reveal a Film Store folder in Finder / Explorer
            target = {"output": OUT_DIR, "np3": NP3_DIR, "root": ROOT}.get(data.get("which"))
            sub = data.get("name")
            if target is OUT_DIR and sub:
                cand = OUT_DIR / safe_name(sub)
                target = cand if cand.is_dir() else OUT_DIR
            if not target:
                return self.fail("unknown folder")
            target.mkdir(exist_ok=True)
            if sys.platform == "darwin":
                subprocess.Popen(["open", str(target)])
            elif sys.platform.startswith("win"):
                os.startfile(str(target))  # noqa
            else:
                subprocess.Popen(["xdg-open", str(target)])
            return self.send_json({"ok": True})
        self.fail("not found", 404)


def main():
    NP3_DIR.mkdir(exist_ok=True)
    OUT_DIR.mkdir(exist_ok=True)
    httpd = ThreadingHTTPServer(("127.0.0.1" if LOCAL_ONLY else "0.0.0.0", PORT), Handler)
    url = "http://127.0.0.1:%d/" % PORT
    print("Film Store is running at %s  (close this window to stop it)" % url)
    if phone_url():
        print("On a phone on the same Wi-Fi: %s" % phone_url())
    if not os.environ.get("FILMSTORE_NO_BROWSER"):
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
