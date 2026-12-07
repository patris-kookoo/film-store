#!/usr/bin/env python3
"""Add one film to the catalog from a spec file, then build its files.

Run: python3 add_film.py spec.json [--dry-run]

The spec is one film in the same shape as an entry of films.json. This is the
step a request pipeline can run by itself: it refuses anything that would not
build, so a bad spec never reaches the catalog.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import make_np3

ROOT = Path(__file__).resolve().parent
STEP = {"-3", "-2", "-1", "0", "+1", "+2", "+3"}
FIELDS = {"id", "name", "brand", "kind", "iso", "status", "look", "collections", "hard", "recipe", "camera", "in_camera", "years"}
RECIPE = {"base", "contrast", "saturation", "sharpening", "clarity", "color_blender", "color_grading", "filter"}
CAMERA = {"wb", "adl", "grain_size", "grain_intensity", "iso", "nr"}
ADL = ("Off", "Low", "Normal", "High", "Extra High", "Auto")
GRAIN = ("Off", "Small", "Medium", "Large")


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def check(film, films):
    """Return a list of problems; empty means the film can be added."""
    bad = []
    if not isinstance(film, dict) or not isinstance(film.get("recipe"), dict) or not isinstance(film.get("camera"), dict):
        return ["the spec must be one film with a recipe and camera settings"]
    for key in ("id", "name", "brand", "kind", "look"):
        if not isinstance(film.get(key), str) or not film[key].strip():
            bad.append("missing %r" % key)
    if bad:
        return bad
    # the text ends up in a web page and a card file: plain, short text only
    for text in strings(film):
        if len(text) > 200 or re.search(r"[<>`\\\x00-\x1f]", text):
            bad.append("text %r is too long or has characters that are not allowed" % text[:40])
    for key, limit in (("id", 60), ("name", 40), ("brand", 30), ("look", 160)):
        if len(film[key]) > limit:
            bad.append("%s is longer than %d characters" % (key, limit))
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", film["id"]):
        bad.append("id must be lower-case words joined by hyphens")
    if not re.search(r"[A-Za-z0-9]", film["name"]):
        bad.append("name needs at least one letter or digit")
    if any(f["id"] == film["id"] for f in films):
        bad.append("id %r is already in the catalog" % film["id"])
    if any(f["name"].lower() == film["name"].lower() and f["brand"].lower() == film["brand"].lower() for f in films):
        bad.append("%s %s is already in the catalog" % (film["brand"], film["name"]))
    for where, got, known in (("", film, FIELDS), ("recipe ", film["recipe"], RECIPE), ("camera ", film["camera"], CAMERA)):
        for key in got:
            if key not in known:
                bad.append("unknown %sfield %r" % (where, key))
    kinds = sorted({f["kind"] for f in films})
    if film["kind"] not in kinds:
        bad.append("kind must be one of %s" % ", ".join(kinds))
    if film.get("status", "current") not in ("current", "discontinued"):
        bad.append("status must be current or discontinued")
    if film.get("iso") is not None and (type(film["iso"]) is not int or not 1 <= film["iso"] <= 51200):
        bad.append("iso must be a whole number")
    if not isinstance(film.get("collections", []), list) or any(
            c not in {c for f in films for c in f.get("collections", [])} for c in film.get("collections", [])):
        bad.append("collections must be existing collections")
    for key in ("hard", "in_camera"):
        if type(film.get(key, False)) is not bool:
            bad.append("%s must be true or false" % key)
    cam = film["camera"]
    for key, allowed in (("adl", ADL), ("grain_size", GRAIN), ("nr", ("Normal", "Low", "High", "Off"))):
        if cam.get(key) not in allowed:
            bad.append("camera %s must be one of %s" % (key, ", ".join(allowed)))
    if type(cam.get("grain_intensity")) is not int or not 0 <= cam["grain_intensity"] <= 6:
        bad.append("camera grain_intensity must be 0 to 6")
    for key in ("wb", "iso"):
        if not isinstance(cam.get(key), str) or not cam[key]:
            bad.append("camera %s is missing" % key)
    if bad:
        return bad
    rec = film["recipe"]
    for key in ("base", "contrast", "sharpening", "clarity"):
        if not isinstance(rec.get(key), str):
            bad.append("recipe is missing %r" % key)
    if any(not isinstance(v, str) for v in rec.values()):
        bad.append("recipe values must be text")
    if bad:
        return bad
    if not re.fullmatch(r"[+-]?\d(\.\d+)?", rec["clarity"]):
        bad.append("recipe clarity must be a number")
    for key in ("contrast", "saturation"):
        if key in rec and str(rec[key]) not in STEP:
            bad.append("recipe %s must be one of -3 to +3, written like '+1'" % key)
    for part in rec.get("color_blender", "").split("·"):
        m = re.match(r"\s*(\w+)\s+(.*)", part)
        if part.strip() and (not m or m.group(1) not in make_np3.BLENDER_COLORS
                             or not re.fullmatch(r"(?:(?:hue|chroma|brightness) [+-]?\d+(?:, )?)+", m.group(2).strip())):
            bad.append("colour blender part %r is not understood" % part.strip())
    for part in rec.get("color_grading", "").split("·"):
        if part.strip() and not re.fullmatch(r"\s*(?:(?:%s) \d+° [+-]?\d+|Balance [+-]?\d+)\s*"
                                             % "|".join(make_np3.GRADING_ZONES), part):
            bad.append("colour grading part %r is not understood" % part.strip())
    if rec.get("filter", "Off") not in make_np3.FILTERS:
        bad.append("filter must be one of %s" % ", ".join(make_np3.FILTERS))
    if not bad:
        try:
            make_np3.make(film, make_np3.card_names(films + [film])[film["id"]])
        except Exception as e:  # anything the builder cannot turn into a file
            bad.append("the Picture Control file cannot be built: %s" % e)
    return bad


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    path = ROOT / "films.json"
    films = json.loads(path.read_text(encoding="utf-8"))
    film = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    bad = check(film, films)
    if bad:
        sys.exit("Not added:\n- " + "\n- ".join(bad))
    if "--dry-run" in sys.argv:
        print("OK: %s would be added." % film["name"])
        return
    path.write_text(json.dumps(films + [film], ensure_ascii=False, indent=1), encoding="utf-8")
    for script in ("make_np3.py", "build_web.py"):
        subprocess.run([sys.executable, str(ROOT / script)], check=True)
    print("Added %s. Restart Film Store to see it in the Mac app." % film["name"])


if __name__ == "__main__":
    main()
