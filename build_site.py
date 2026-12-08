#!/usr/bin/env python3
"""Put the public site in front of the app, in web/. Run after build_web.py.

Run: python3 build_site.py

Before:  web/index.html            the app (written by build_web.py)
After:   web/index.html            the public site (from site/index.html)
         web/app/index.html        the app
         web/img/, films.json, lut.js, fonts.css   what the site reads

Old links to the app (…/film-store/#/films/…) still work: the site sends any #/ address on to app/.
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
LIVE_APP = "https://patris-kookoo.github.io/film-store/"


def main():
    app = WEB / "index.html"
    assert app.exists(), "run build_web.py first"
    (WEB / "app").mkdir(exist_ok=True)
    shutil.move(str(app), WEB / "app" / "index.html")

    page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    for old, new in (("../fonts.css", "fonts.css"), ("../lut.js", "lut.js"), ("../films.json", "films.json"), (LIVE_APP, "app/")):
        assert old in page, "site/index.html no longer mentions " + old
        page = page.replace(old, new)
    # old links into the app carried a #/ address on the site's root: send them on
    redirect = "<script>if(location.hash.startsWith('#/'))location.replace('app/'+location.hash)</script>\n"
    page = page.replace("<title>", redirect + "<title>", 1)
    (WEB / "index.html").write_text(page, encoding="utf-8")

    for name in ("films.json", "lut.js", "fonts.css"):
        shutil.copy(ROOT / name, WEB / name)
    shutil.copytree(ROOT / "site" / "img", WEB / "img", dirs_exist_ok=True)
    print("Wrote the site to %s and moved the app to %s" % (WEB / "index.html", WEB / "app" / "index.html"))


if __name__ == "__main__":
    main()
