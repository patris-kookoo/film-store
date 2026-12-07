#!/usr/bin/env python3
"""Expired versions of the films.

films.json lists each film once, fresh. catalog() adds an expired twin for every film
(id "<id>-expired"), worked out from the fresh recipe by the rules below, so the two never
drift apart and a new film gets its expired version without anyone writing one.

What the rules imitate is film well past its date that was kept warm: fogged, so contrast and
colour strength drop and blacks go milky; a colour cast that differs between shadows and
highlights; coarser grain. Which cast a film family takes is drawn from what photographers
report, and reports vary: real expired film is unpredictable. The rules give one typical outcome.

Run: python3 expired.py     (prints how many films get an expired version, by rule)
"""
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASES = ("Flexible Color", "Monochrome", "Flat Monochrome")
STEPS = ["-3", "-2", "-1", "0", "+1", "+2", "+3"]
ADL = ["Off", "Low", "Normal", "High"]
SIZES = ["Small", "Medium", "Large"]
FOG = [0.012, 0.03, 0.05, 0.07]  # how far black is lifted in a LUT, by how much contrast the rule takes away

# rule: contrast and saturation change in steps; tint added to shadows and to highlights as (hue°, strength);
# white balance drift as (amber+ / blue-, green+ / magenta-); grain steps; what it looks like.
RULES = {}
ORDER = []  # (rule name, test) in the order they are tried


def rule(name, test, **kw):
    RULES[name] = kw
    ORDER.append((name, test))


def which(f):
    for name, test in ORDER:
        if test(f):
            return name
    return None


def has(f, *words):
    text = (f["brand"] + " " + f["name"]).lower()
    return any(w in text for w in words)


def step(text, change, lo=-3):
    return STEPS[max(lo + 3, min(6, STEPS.index(text if text in STEPS else "0") + change))]


def add_tint(hue, chroma, hue2, chroma2):
    """Two tints laid over each other: add them as arrows on the colour wheel."""
    x = chroma * math.cos(math.radians(hue)) + chroma2 * math.cos(math.radians(hue2))
    y = chroma * math.sin(math.radians(hue)) + chroma2 * math.sin(math.radians(hue2))
    c = round(math.hypot(x, y))
    return (round(math.degrees(math.atan2(y, x))) % 360 if c else 0), min(c, 40)


def grade(text, shadows, highlights):
    zones = {"Highlights": (0, 0), "Midtones": (0, 0), "Shadows": (0, 0)}
    for zone, hue, chroma in re.findall(r"(\w+) (\d+)° ([+-]?\d+)", text or ""):
        zones[zone] = (int(hue), int(chroma))
    balance = re.search(r"Balance ([+-]?\d+)", text or "")
    zones["Shadows"] = add_tint(*zones["Shadows"], *shadows)
    zones["Highlights"] = add_tint(*zones["Highlights"], *highlights)
    # midtones take a share of both, as the cast is never confined to the ends
    zones["Midtones"] = add_tint(*add_tint(*zones["Midtones"], shadows[0], shadows[1] * 0.35), highlights[0], highlights[1] * 0.35)
    return " · ".join("%s %d° %d" % (z, *zones[z]) for z in ("Highlights", "Midtones", "Shadows")) + " · Balance %s" % (balance.group(1) if balance else "0")


def drift(wb, amber, green):
    """Move a white balance such as 'Direct Sunlight, shift A2 M0.5' by the given amounts."""
    if not amber and not green:
        return wb
    head, _, shift = wb.partition(", ")
    a = sum(float(n) * (1 if k == "A" else -1) for k, n in re.findall(r"\b([AB])\s?(\d+(?:\.\d+)?)", shift)) + amber
    g = sum(float(n) * (1 if k == "G" else -1) for k, n in re.findall(r"\b([GM])\s?(\d+(?:\.\d+)?)", shift)) + green
    if shift and not re.search(r"\b[ABGM]\s?\d", shift):
        return wb  # a white balance written some other way: leave it
    parts = [("%s%g" % ("A" if a > 0 else "B", min(6, abs(a)))) if a else "", ("%s%g" % ("G" if g > 0 else "M", min(6, abs(g)))) if g else ""]
    parts = [p for p in parts if p]
    return head + (", shift " + " ".join(parts) if parts else "")


def expire(f):
    """The expired twin of a film, or None if it has none."""
    name = which(f)
    if not name or f["kind"] == "recipe" or f["recipe"].get("base") not in BASES or f.get("expired"):
        return None
    r, rec, cam = dict(RULES[name]), dict(f["recipe"]), dict(f["camera"])
    if r.get("neg") and fast(f):  # fast colour negative fogs worst: same cast as its family, more of everything
        r.update(contrast=-2, saturation=-2, grain=3, shadows=(r["shadows"][0], r["shadows"][1] + 4),
                 look="Fogged thin blacks and heavy speckled grain. " + r["look"])
        name += ", fast"
    rec["contrast"] = step(rec.get("contrast", "0"), r["contrast"])
    if rec["base"] == "Flexible Color":
        rec["saturation"] = step(rec.get("saturation", "0"), r["saturation"])
        rec["color_grading"] = grade(rec.get("color_grading", ""), r["shadows"], r["highlights"])
        cam["wb"] = drift(cam["wb"], *r["wb"])
    grain = min(6, cam.get("grain_intensity", 0) + r["grain"])
    size = cam.get("grain_size", "Small")
    if size not in SIZES:
        size = "Small"
    if r["grain"] >= 2 and size != "Large":
        size = SIZES[SIZES.index(size) + 1]
    cam.update(grain_intensity=grain, grain_size=size, nr="Low")
    if cam.get("adl") in ADL[:-1]:  # fog lifts the shadows; Active D-Lighting is the nearest camera control
        cam["adl"] = ADL[ADL.index(cam["adl"]) + 1]
    return dict(f, id=f["id"] + "-expired", name=f["name"] + " Expired", look="Expired: " + r["look"],
                recipe=rec, camera=cam, collections=[], expired=True, of=f["id"], rule=name,
                fog=FOG[max(0, -r["contrast"])])


def catalog(films=None):
    """Every look the app offers: each film, then its expired twin."""
    if films is None:
        films = json.loads((ROOT / "films.json").read_text(encoding="utf-8"))
    return films + [x for x in map(expire, films) if x]


# ---- the rules, most specific first. Hue: 0 red, 60 yellow, 120 green, 180 cyan, 240 blue, 300 magenta.
colour = lambda f: f["recipe"].get("base") == "Flexible Color"
mono = lambda f: f["recipe"].get("base") in ("Monochrome", "Flat Monochrome")
fast = lambda f: (f.get("iso") or 0) >= 800
instant = lambda f: f["brand"] in ("Polaroid", "Impossible") or has(f, "instax", "fp-100", "fp-3000", "polacolor")
cine = lambda f: has(f, "vision", "eterna", "cinestill", "eastman", "500t", "800t", "250d", "200t", "50d", "5219", "5207", "5213", "5203")
infrared = lambda f: has(f, "infrared", "aerochrome", " eir", " hie", "sfx", "ir 820", "ir820", "ir 400", "ir400", "ir 750")
maker = lambda *names: lambda f: f["brand"] in names


def ended(f):
    """The year a film left the market, if known."""
    m = re.search(r"-(?:c\. ?)?(\d{4})s?$", f.get("years") or "")
    return int(m.group(1)) if m else None


def both(*tests):
    return lambda f: all(t(f) for t in tests)


rule("Instax", both(colour, lambda f: has(f, "instax")), contrast=0, saturation=-1, shadows=(40, 2), highlights=(50, 3), wb=(0.5, 0), grain=0,
     look="slightly less vivid, a faint warm tone, otherwise close to fresh. Instax keeps well.")
rule("Fuji peel-apart", both(colour, lambda f: has(f, "fp-100")), contrast=0, saturation=-1, shadows=(180, 2), highlights=(0, 0), wb=(0, 0), grain=0,
     look="nearly fresh, a touch less colour and a hint of cyan in the shadows. FP-100C ages well.")
rule("Polaroid peel-apart", both(colour, lambda f: has(f, "669", "polacolor", "type 100", "type 108", "type 59", "type 88", "id-uv")), contrast=-1, saturation=-1,
     shadows=(180, 8), highlights=(175, 5), wb=(-1, 0.5), grain=0, look="cyan-shifted and soft, as old pack film is reported to go.")
rule("Instant", both(colour, instant), contrast=-2, saturation=-2, shadows=(30, 8), highlights=(50, 10), wb=(1.5, -0.5), grain=0,
     look="faded and low in contrast, a yellow-tangerine wash, weak brown blacks.")
rule("Colour infrared", both(colour, infrared), contrast=-1, saturation=-2, shadows=(300, 6), highlights=(60, 4), wb=(0, -1), grain=2,
     look="weakened false colour gone muddy, grainy. Infrared film dies faster than any other.")
rule("B&W infrared", both(mono, infrared), contrast=-2, saturation=0, shadows=(0, 0), highlights=(0, 0), wb=(0, 0), grain=2,
     look="fogged and grainy with a weaker infrared glow. Infrared film dies faster than any other.")
rule("Chromogenic B&W", both(mono, lambda f: has(f, "xp1", "xp2", "bw400cn", "400cn", "t400", "400bw", "chromogenic", "c-41")), contrast=-1, saturation=0,
     shadows=(0, 0), highlights=(0, 0), wb=(0, 0), grain=1, look="flat with a grey veil over the blacks, a little more grain.")
rule("B&W, fast", both(mono, fast), contrast=-3, saturation=0, shadows=(0, 0), highlights=(0, 0), wb=(0, 0), grain=3,
     look="heavily fogged, no true black left, coarse grain. Fast film fogs whatever the storage.")
rule("B&W, slow", both(mono, lambda f: 0 < (f.get("iso") or 0) <= 100), contrast=0, saturation=0, shadows=(0, 0), highlights=(0, 0), wb=(0, 0), grain=0,
     look="almost unchanged, only the deepest black is a little weaker. Slow black and white keeps for decades.")
rule("B&W", mono, contrast=-1, saturation=0, shadows=(0, 0), highlights=(0, 0), wb=(0, 0), grain=1,
     look="grey veiled blacks, slightly flatter and grainier.")
rule("Kodachrome", lambda f: has(f, "kodachrome"), contrast=-1, saturation=-1, shadows=(310, 8), highlights=(320, 4), wb=(0, -1), grain=0,
     look="magenta-shifted and slightly faded, still fine-grained.")
rule("Ektachrome, early", lambda f: has(f, "ektachrome") and (ended(f) or 9999) < 1992, contrast=-1, saturation=-2, shadows=(220, 12), highlights=(190, 6),
     wb=(-1.5, 0), grain=2, look="a heavy blue shift with teal highlights, faded. Reported of Ektachrome from before 1990.")
rule("Ektachrome", lambda f: f["kind"] == "slide" and f["brand"] == "Kodak", contrast=-1, saturation=-1, shadows=(285, 11), highlights=(310, 5), wb=(0, -1), grain=1,
     look="purple-magenta shadows, pinkish whites, dulled greens. The most consistently reported slide-film shift.")
rule("Velvia", lambda f: has(f, "velvia") or (f["kind"] == "slide" and has(f, "fortia")), contrast=0, saturation=-1, shadows=(110, 6), highlights=(40, 4), wb=(1, 1), grain=1,
     look="sickly green-yellow shadows, warm highlights, contrast largely intact. Reports of old Velvia disagree.")
rule("Fuji slide", lambda f: f["kind"] == "slide" and f["brand"] == "Fujifilm", contrast=-1, saturation=-1, shadows=(300, 7), highlights=(320, 3), wb=(0, -1), grain=1,
     look="a mild magenta cast, strongest in the shadows.")
rule("ORWO and Soviet colour", both(colour, maker("ORWO", "Svema", "Tasma", "Astrum", "Foma", "Foton", "Forte", "Efke", "Azomures")), contrast=-2, saturation=-2, shadows=(270, 8), highlights=(60, 5),
     wb=(0, 0), grain=2, look="heavy base fog, flat and muddy, violet shadows and yellowed lights.")
rule("Agfa slide", lambda f: f["kind"] == "slide" and f["brand"] in ("Agfa", "Perutz", "Gevaert", "Adox"), contrast=-1, saturation=-2, shadows=(60, 6), highlights=(50, 5),
     wb=(1.5, 0), grain=1, look="yellowed, flat and faded.")
rule("Slide", lambda f: f["kind"] == "slide", contrast=-1, saturation=-1, shadows=(300, 8), highlights=(310, 3), wb=(0, -1), grain=1,
     look="thin magenta blacks and a slight magenta veil over everything.")
rule("Cinema, fast", both(colour, cine, lambda f: (f.get("iso") or 0) >= 400), contrast=-2, saturation=-1, shadows=(215, 9), highlights=(40, 4), wb=(-1.5, 0), grain=3,
     look="foggy blue-cyan shadows, warm highlights, heavy grain.")
rule("Cinema", both(colour, cine), contrast=-1, saturation=-1, shadows=(200, 6), highlights=(40, 3), wb=(-0.5, 0), grain=1,
     look="soft and low in contrast with cool shadows.")
rule("Konica", both(colour, maker("Konica", "Sakura")), neg=True, contrast=-2, saturation=-2, shadows=(315, 12), highlights=(330, 6), wb=(0, -2), grain=2,
     look="a heavy magenta wash, weak greens, flat. Konica is the film most often said to keep badly.")
rule("Ferrania", both(colour, maker("Ferrania", "3M", "Scotch", "Solaris", "Film Ferrania")), neg=True, contrast=-2, saturation=-2, shadows=(30, 8), highlights=(55, 5),
     wb=(1.5, 0), grain=3, look="brownish muddy shadows, yellowed highlights, very grainy. A guess: little is reported.")
rule("Agfa negative", both(colour, maker("Agfa", "Perutz", "Gevaert", "Adox", "Rollei")), neg=True, contrast=-1, saturation=-2, shadows=(310, 7), highlights=(50, 4),
     wb=(0, -1), grain=2, look="magenta-veiled shadows, yellowed highlights, a faded pastel palette.")
rule("Fuji negative", both(colour, maker("Fujifilm")), neg=True, contrast=-1, saturation=-1, shadows=(165, 8), highlights=(320, 3), wb=(-0.5, 0.5), grain=2,
     look="cool teal-green shadows, slightly pink whites, dulled reds.")
rule("Kodak professional", both(colour, maker("Kodak"), lambda f: has(f, "portra", "vericolor", "ektacolor", "ektapress", "supra", "pro ")), neg=True, contrast=-2,
     saturation=-2, shadows=(235, 7), highlights=(320, 5), wb=(0, -1), grain=1, look="flat and pastel, bluish shadows, magenta skin and highlights, weak yellows.")
rule("Kodak consumer", both(colour, maker("Kodak")), neg=True, contrast=-1, saturation=-1, shadows=(135, 9), highlights=(40, 4), wb=(1, 0.5), grain=2,
     look="milky olive-green shadows, warm yellowed highlights, coarse grain.")
rule("Colour negative", colour, neg=True, contrast=-1, saturation=-1, shadows=(150, 7), highlights=(330, 3), wb=(0, 0.5), grain=2,
     look="lifted, grainy green-cyan shadows, faintly pink highlights, muted colour.")


if __name__ == "__main__":
    from collections import Counter
    films = json.loads((ROOT / "films.json").read_text(encoding="utf-8"))
    twins = [x for x in map(expire, films) if x]
    print("%d films, %d with an expired version" % (len(films), len(twins)))
    for name, n in Counter(t["rule"] for t in twins).most_common():
        print("%4d  %s" % (n, name))
