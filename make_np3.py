#!/usr/bin/env python3
"""Generate Picture Control files (np3/<film-id>.NP3) from the recipes in films.json.

Run: python3 make_np3.py [--force]
Existing files in np3/ are kept unless --force is given.

The NP3 layout is not documented by Nikon. It follows two public
reverse-engineering projects, and the three templates below are real files
taken from them:
  https://github.com/ssssota/nikon-flexible-color-picture-control  (Flexible Color)
  https://github.com/Pinksert/Nikon-Picture-Control-NCP-Analysis   (Monochrome, Creative)
"""
import expired
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NP3_DIR = ROOT / "np3"

# How far one recipe step (-3..+3) moves a Flexible Color slider (-100..+100).
FLEX_STEP = 15

T_FLEX = bytes.fromhex(
    "4e435000000001000000000430333130000002000000001476616e696c6c610000000000000000000000000000000300000000020020000004000000000200000000050000000002ff0100000600000000028804000007000000000282040000080000000002ff040000090000000002ff0400000a0000000002ff0400000b0000000002ff0400000c0000000002ff0000000d0000000002ff0000000e0000000002ff0400000f0000000002ff010000100000000002ff010000110000000002ff010000120000000002ff010000130000000002ff01000014000000000280010000150000000002ff0a000016000000000284040000170000000002ff040000180000000002ff040000190000000002800100001a0000000002800100001b0000000002800100001c0000000002800100001d0000000002800100001e0000000002800100001f000000001c80808080808080808080808080808080808080808080808001010100000020000000001480008080800080808000808001010100b201800100000000")
T_MONO = bytes.fromhex(
    "4e43500000000100000000043033303000000200000000144d4f4e4f4348524f4d45000000000000000000000000030000000002064d000004000000000200000000050000000002ff0100000600000000028c0400000700000000028404000008000000000280040000090000000002800400000a0000000002ff0400000b0000000002ff0400000c0000000002800000000d0000000002800000000e0000000002ff0400000f0000000002ff010000100000000002ff010000110000000002ff010000120000000002ff010000130000000002ff01000014000000000280010000150000000002ff0a00001600000000028804" + "00000000")
T_CREATIVE = bytes.fromhex(
    "4e4350000000010000000004303330300000020000000014445245414d00000000000000000000000000000000000300000000020801000004000000000200000000050000000002ff0100000600000000027e0400000700000000027c04000008000000000280040000090000000002ff0400000a0000000002800400000b0000000002800400000c0000000002ff0000000d0000000002ff0000000e0000000002ff0400000f0000000002ff010000100000000002ff010000110000000002ff010000120000000002ff010000130000000002ff010000140000000002800100001500000000028a0a00001600000000027c0400000000")

# Card types (the file is "NCP\0" + cards of type(4) length(4) data, then 4 zero bytes)
NAME, BASE, SHARP, CLARITY, CONTRAST, SATURATION, FILTER, EFFECT, MIDSHARP = (
    0x200, 0x300, 0x600, 0x700, 0x800, 0xA00, 0xC00, 0x1500, 0x1600)
FLEX_CONTRAST, FLEX_SATURATION, BLENDER, GRADING = 0x1900, 0x1E00, 0x1F00, 0x2000
BLENDER_COLORS = ["Red", "Orange", "Yellow", "Green", "Cyan", "Blue", "Purple", "Magenta"]
GRADING_ZONES = ["Highlights", "Midtones", "Shadows"]

BASE_IDS = {"Monochrome": 0x064D, "Flat Monochrome": 0x0654}
CREATIVE_IDS = {n: 0x0801 + i for i, n in enumerate(
    ["Dream", "Morning", "Pop", "Sunday", "Somber", "Dramatic", "Silence", "Bleached",
     "Melancholic", "Pure", "Denim", "Toy"])}
FILTERS = {"Off": 0, "Yellow": 1, "Orange": 2, "Red": 3, "Green": 4}


def parse(buf):
    assert buf[:4] == b"NCP\0"
    cards, o = [], 4
    while True:
        t, n = struct.unpack(">II", buf[o:o + 8]) if o + 8 <= len(buf) else (0, 0)
        if t == 0:
            return cards
        cards.append([t, bytearray(buf[o + 8:o + 8 + n])])
        o += 8 + n


def build(cards):
    out = b"NCP\0"
    for t, data in cards:
        out += struct.pack(">II", t, len(data)) + bytes(data)
    return out + b"\0\0\0\0"


def num(text):
    return float(text.replace("+", ""))


def quarter(value, lo, hi):
    """Sliders stored in 0.25 steps around 0x80."""
    return 0x80 + round(max(lo, min(hi, value)) * 4)


def sharpening(text):
    """'-1' -> (-1, 0); '+2 / +1 (sharpening / mid-range)' -> (2, 1)."""
    m = re.match(r"\s*([+-]?[\d.]+)(?:\s*/\s*([+-]?[\d.]+))?", text)
    return num(m.group(1)), num(m.group(2)) if m.group(2) else 0.0


def signed(value):
    return 0x80 + max(-100, min(100, int(value)))


def color_blender(card, text):
    """'Red chroma -6 · Orange chroma -4, brightness +4': three bytes (hue, chroma, brightness) per colour."""
    for part in text.split("·"):
        m = re.match(r"\s*(\w+)\s+(.*)", part)
        if not m or m.group(1) not in BLENDER_COLORS:
            continue
        o = BLENDER_COLORS.index(m.group(1)) * 3
        for key, value in re.findall(r"(hue|chroma|brightness) ([+-]?\d+)", m.group(2)):
            card[o + ("hue", "chroma", "brightness").index(key)] = signed(value)


def color_grading(card, text):
    """'Highlights 45° 8 · Midtones 35° 6 · Shadows 190° 4 · Balance 0': hue (0-359, two bytes), chroma per zone."""
    for zone, hue, chroma in re.findall(r"(\w+) (\d+)° ([+-]?\d+)", text):
        o, hue = GRADING_ZONES.index(zone) * 4, int(hue) % 360
        card[o], card[o + 1], card[o + 2] = 0x80 + (hue >> 8), hue & 0xFF, signed(chroma)
    m = re.search(r"Balance ([+-]?\d+)", text)
    if m:
        card[18] = signed(m.group(1))


def card_names(films):
    """Up to 19 plain characters, unique across the catalog."""
    names, used = {}, set()
    for f in films:
        base = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 \-]", "", f["name"])).strip()
        if f.get("expired"):  # keep the mark when the name is cut short
            base = base[:-len(" Expired")][:15].strip() + " EXP"
        name, n = base[:19].strip(), 2
        while name.upper() in used:
            tail = " %d" % n
            name, n = base[:19 - len(tail)].strip() + tail, n + 1
        used.add(name.upper())
        names[f["id"]] = name
    return names


def make(film, name):
    rec = film["recipe"]
    base = rec["base"]
    creative = re.match(r"(\w+) \((\d+)\) effect level", base)
    if base == "Flexible Color":
        cards = parse(T_FLEX)
    elif base in BASE_IDS:
        cards = parse(T_MONO)
    elif creative and creative.group(1) in CREATIVE_IDS:
        cards = parse(T_CREATIVE)
    else:
        raise ValueError("unknown base %r" % base)
    c = dict((t, d) for t, d in cards)

    c[NAME][:] = name.encode("ascii").ljust(20, b"\0")
    sharp, mid = sharpening(rec["sharpening"])
    c[SHARP][0] = quarter(sharp, -3, 9)
    c[MIDSHARP][0] = quarter(mid, -5, 5)
    c[CLARITY][0] = quarter(num(rec["clarity"]), -5, 5)

    if base == "Flexible Color":
        c[FLEX_CONTRAST][0] = 0x80 + round(num(rec["contrast"]) * FLEX_STEP)
        c[FLEX_SATURATION][0] = 0x80 + round(num(rec["saturation"]) * FLEX_STEP)
        color_blender(c[BLENDER], rec.get("color_blender", ""))
        color_grading(c[GRADING], rec.get("color_grading", ""))
    else:
        c[CONTRAST][0] = quarter(num(rec["contrast"]), -3, 3)
        if creative:
            c[BASE][:] = struct.pack(">H", CREATIVE_IDS[creative.group(1)])
            c[EFFECT][0] = 0x80 + round(int(creative.group(2)) / 10)
            c[SATURATION][0] = quarter(num(rec["saturation"]), -3, 3)
        else:
            c[BASE][:] = struct.pack(">H", BASE_IDS[base])
            c[FILTER][0] = 0x80 + FILTERS[rec.get("filter", "Off")]
    return build(cards)


def main():
    force = "--force" in sys.argv
    for t in (T_FLEX, T_MONO, T_CREATIVE):
        assert build(parse(t)) == t
    films = expired.catalog()
    names = card_names(films)
    NP3_DIR.mkdir(exist_ok=True)
    made = kept = 0
    for f in films:
        path = NP3_DIR / (f["id"] + ".NP3")
        if path.exists() and not force:
            kept += 1
            continue
        path.write_bytes(make(f, names[f["id"]]))
        made += 1
    print("Wrote %d files to %s (%d already there, left alone)" % (made, NP3_DIR, kept))


if __name__ == "__main__":
    main()
