#!/usr/bin/env python3
"""Build the browser-only Film Store: one file, web/index.html, with no server behind it.

Run: python3 build_web.py [--requests URL]

The page is index.html with web_backend.js and the data it needs (films.json, the NP3 files
in np3/ and the photo lists cached in samples/) written into it. Host the file anywhere, or
open it straight from disk.
"""
import base64
import expired
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MARK = "<!--backend-->"
PHOTO_KEYS = ("thumb", "page", "title", "credit", "license", "pack")


def photos(path):
    """The photos the page shows for one film: up to 3 of the packaging, 12 shot on the film."""
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return []
    keep = [x for x in items if x.get("pack")][:3] + [x for x in items if not x.get("pack")][:12]
    return [{k: x.get(k, "") for k in PHOTO_KEYS} for x in keep]


def main():
    # optional: where film requests go, e.g. https://github.com/<owner>/<repo>/issues/new?labels=film-request
    requests = sys.argv[sys.argv.index("--requests") + 1] if "--requests" in sys.argv else ""
    films = expired.catalog()
    np3, samples = {}, {}
    for f in films:
        path = ROOT / "np3" / (f["id"] + ".NP3")
        if path.exists():
            np3[f["id"]] = base64.b64encode(path.read_bytes()).decode("ascii")
        cache = ROOT / "samples" / (f["id"] + ".json")
        if cache.exists():
            samples[f["id"]] = photos(cache)
    data = json.dumps({"films": films, "np3": np3, "samples": samples}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    data = data.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    page = (ROOT / "index.html").read_text(encoding="utf-8")
    assert page.count(MARK) == 1, "index.html lost its %s marker" % MARK
    backend = (ROOT / "web_backend.js").read_text(encoding="utf-8")
    page = page.replace(MARK, "<script>window.FS_DATA=%s</script>\n<script>\n%s</script>" % (data, backend))
    assert page.count("<!--lut-->") == 1, "index.html lost its <!--lut--> marker"
    page = page.replace("<!--lut-->", "<script>window.FS_REQUESTS=%s</script>\n<script>\n%s</script>"
                        % (json.dumps(requests), (ROOT / "lut.js").read_text(encoding="utf-8")))
    page = page.replace("<!--fonts-->", "<style>\n%s</style>" % (ROOT / "fonts.css").read_text(encoding="utf-8"))
    out = ROOT / "web"
    out.mkdir(exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    print("Wrote %s (%d KB): %d films, %d NP3 files, photos for %d films"
          % (out / "index.html", len(page.encode("utf-8")) // 1024, len(films), len(np3), len(samples)))


if __name__ == "__main__":
    main()
