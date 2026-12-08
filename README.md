# Film Store

**Try it in the browser: https://patris-kookoo.github.io/film-store/** (nothing to install, no account; everything stays on your device).

Film-simulation library. Nikon Z cameras get Picture Control files on the memory card; Lumix cameras and every other brand get each film as a LUT file.

## Start
Double-click **Start Film Store.command** (or run `python3 server.py`). It opens http://127.0.0.1:8484 in your browser. The only thing that uses the internet is the reference photos on a film's page, which come from Wikimedia Commons (results are remembered in `samples/`).

## On your phone
Open **Camera bag** on the computer and scan the code under "Use on your phone" (the phone must be on the same Wi-Fi, and Film Store must be running on the computer). On the phone, "Prepare package" and "Load roll" download a zip. Unpack it in the Files app, then copy the `NIKON` folder to the top level of the card in your card reader (or, if the card already has one, copy the PICCON files into `NIKON/CUSTOMPC`).

The link contains a private key (stored in `phone-key.txt`); anyone who has it can use Film Store while it is running. Delete that file to get a new key. To switch phone access off, start with `FILMSTORE_LOCAL_ONLY=1 python3 server.py`. The roll counter only updates when the card is read by the computer.

## How it works
- **Films**: the full catalog (`films.json`). Each film has a starting recipe and the camera-side settings (grain, white balance, ISO).
- **Attach a file**: a film becomes "Ready" once its Picture Control file (NP3) is attached. Build the look in NX Studio and export it, or create it in the camera and copy it to a card, then attach it on the film's page. Files are kept in `np3/`. `python3 make_np3.py` writes a starting-point file for every film straight from the recipes in `films.json` (it leaves existing files alone unless you add `--force`); these are generated from a reverse-engineered file layout, so check them in NX Studio or the camera and adjust to taste.
- **Roll**: load one film for 12, 24 or 36 frames. The app counts frames from the card and locks film changes until the roll is finished (or you rewind early).
- **Camera bag**: pick up to nine films, save loadouts, and prepare a package.

## Packages
A package is a folder in `output/` containing `NIKON/CUSTOMPC/PICCON01.NP3 …` and `cheat-sheet.html`. With a card inserted (formatted in the camera), the app writes straight to it. Any NP3 files already on the card are moved to `card-backup/`, never deleted.

On the camera: Photo shooting menu → Manage Picture Control → Load/save → Copy to camera.

## Notes
- Recipes for film stocks are untested starting points, to be tuned by eye.
- The roll lock lives in this app. The camera itself will still let you switch looks.

## Browser-only version (for other people)

`python3 build_web.py` writes `web/index.html`: the whole app in one file, with the catalog,
the NP3 files and the photo lists inside it. It needs no server and no account.

- Host that one file on any web host, or send it to someone and let them open it.
- Favourites, bag, loadouts, rolls and a person's own NP3 files stay in their browser
  (localStorage) on their device. Nothing is shared between people.
- Packages download as a zip. In Chrome and Edge, **Write to card** puts the files on the
  card directly; files it replaces are downloaded first as a `card-backup` zip.
- The roll counter is updated by hand, or counted from the card in Chrome and Edge.
- Run `build_web.py` again after changing `films.json`, `np3/` or `index.html`.
  The browser logic lives in `web_backend.js`; it answers the same routes as `server.py`.

To try it on this computer: `cd web && python3 -m http.server 8485`, then open
http://127.0.0.1:8485/.

## Public site

The sample photos come in two sizes: `name.jpg` (1400 px) and `name-s.jpg` (820 px, loaded on phones). The app is dark by default; the sun/moon button in its header switches to a light theme and remembers the choice. Help in the header holds the guided walk, the five lessons and the story.

`site/index.html` is the public homepage: a scroll scene that loads a film into a camera, the film looks
running live on sample photos (`site/img/`, from Wikimedia Commons, credited in the page), and the whole catalog.
`python3 build_site.py`, run after `build_web.py`, puts it in front of the app: the site at `web/index.html`,
the app at `web/app/index.html`. Old links to the app (`…/#/films/…`) are sent on to `app/`. The publish
workflow runs both. To preview locally: `python3 -m http.server`, then open http://127.0.0.1:8000/site/.

## Cameras and bags
On first run the app asks which cameras you use, what you shoot and whether you edit your photos. Each camera then gets its own bag, filled with a starter set of films and sized for how that camera loads a look: 9 Picture Control slots on a Nikon, the LUT Library on a Lumix (39 on the S9, 10 assumed elsewhere), a LUT pack of up to 24 for cameras that cannot load a look. Switch cameras from the button at the top; "Edit cameras and preferences" reopens the setup.

The typeface is Barlow (SIL Open Font License), embedded in `fonts.css` so the app works offline.

## Other cameras (LUT files)

Choose your camera at the top of the app. `lut.js` turns a recipe into a 33-point `.cube` LUT in the browser:

- Lumix S9, S5II, S5IIX, S1RII, GH7, G9II: the bag downloads a zip of `.cube` files to copy to the top level of the card, then load under LUT Library.
- Any other camera: apply the `.cube` when editing.

The LUT is an approximation of the Nikon sliders and has not been checked on a camera. The 11 films built on Nikon creative effects have no LUT.

## Adding a film

    python3 add_film.py spec.json [--dry-run]

The spec is one film in the shape of an entry in `films.json`. The script refuses a spec that would not build, then adds it, makes its NP3 and rebuilds `web/`.

## Film requests (GitHub)

Once the project is a public GitHub repository:

1. "Request a film" in the app opens a prefilled GitHub issue.
2. `.github/workflows/draft-film.yml` runs `draft_film.py`, which asks Claude for a recipe, checks it with `add_film.py`, and opens a pull request labelled `film-draft`. Duplicates and unclear requests get a comment instead.
3. Merging the pull request is the approval. `.github/workflows/publish.yml` then rebuilds the browser version and publishes it on GitHub Pages.

Needs the repository secret `ANTHROPIC_API_KEY`, Pages set to "GitHub Actions", and Actions allowed to create pull requests. The model can be changed with the repository variable `FILMSTORE_MODEL`. At most 10 drafts wait for review at a time; a maintainer can add the `draft` label to an issue to draft it again.

Drafts come from what the model knows about the film and the request text. It does not look at linked photos, and nothing is tested on a camera.

## The catalog and expired versions

`films.json` lists 1,104 films from 74 makers, current and discontinued, each with the years it was sold where known. Most of the list was compiled by research in December 2026 from Wikipedia's film lists, maker pages and collector sites; `research/` keeps the raw entries with their notes and sources. The recipes for those films are drafts from descriptions of how each film looks, not measurements, and for many pre-1990 films they are inferred from the film's type and era. A film that is wrong or missing can be fixed in `films.json` (then run `python3 make_np3.py --force`).

Every film also comes in an expired version, which is not stored: `expired.py` derives it from the fresh recipe, by rules for each film type and maker (run `python3 expired.py` to see the count per rule). It imitates film long past its date and stored warm: lower contrast and colour, a cast that differs between shadows and highlights, more grain, and in LUTs a lifted black. Only the general behaviour is documented by makers; which cast a maker's film takes rests on photographers' reports, which often disagree.

## The story and the tour

Film Store opens with the story of why it was built, "The Art of Seeing Before Shooting", told as five short scenes with something to play with in each: a viewfinder with a needle to centre and a frame to choose, a negative to develop, and a photo to look at through different films. It then asks which cameras you use and gives a lesson for each part of the app, written for those cameras: the film shelf, the live preview, the camera bag, the roll, and leaving room for surprise. Each lesson has a small demo and three tabs: why it exists, how to use it, and the idea behind it. Swipe or use the arrow keys to move between pages. The story and the tour can be replayed from the dashboard ("Why Film Store exists") or from "How it works".

The three photos in the onboarding are from Unsplash, used under the Unsplash licence: Nicola Perantoni (camera), London Scout (street), Benjamin Combs (portrait).

## The guided walk

**How it works** (top right) starts a step-by-step walk through the real app: it moves from screen to screen and points at one thing at a time (your camera, the films, a film page, live preview, the bag, the roll, film cameras). Next, Back and Skip, or the arrow keys and Esc. It starts by itself once, right after the first-run welcome.

## Shoot film (film cameras)

For people shooting actual film. Search for a camera by make or model (66 of them, from the Kodak Ektar H35 and Pentax 17 to the Canon AE-1 and Hasselblad 500C/M; three generic kinds cover anything not listed), set its switches (flash, star filter, bulb) and pick the film that is loaded. For each kind of light the page says whether that pair copes (good, with care, or not), shows roughly how light or dark the frame comes out, and says what to do instead. **Try it on the phone** opens the live preview locked to that camera: fixed aperture and shutter, half-frame lines, and the same verdict from the light meter.

Each camera is a row of numbers in `FCAMS` in `index.html`: widest and smallest aperture, slowest and fastest shutter, the film speeds its meter takes, and whether it has a flash. Fixed cameras are judged at their one setting, automatic ones by a simple program inside their limits, and manual ones get a suggested aperture and shutter for each light. Cameras with interchangeable lenses are worked out for their usual standard lens.

The Ektars are fixed at 1/100 s (f/9.5 on the H35; f/11, or f/8 with flash, on the H35N). The Pentax 17 sets exposure itself; its smallest aperture is assumed to be f/16. The verdicts use rule-of-thumb film latitude (colour negative about 1 stop under to 3 over), so treat them as guidance.

## Live preview

A film's page has a Live preview button: it shows the device camera through that film's LUT, with a Fresh / Expired switch and arrows to step through the films in the camera bag. It is a viewfinder only. There is no shutter and nothing is recorded or saved.

The Camera tab has the manual settings: aperture (f/1.4 to f/22), shutter speed (1s to 1/4000) and how bright the scene is. The film's ISO is fixed, as it is with a real roll. A meter reads how many stops over or under the settings are, and the picture brightens or darkens to match. A wide aperture softens and darkens the edges; a slow shutter smears movement. Both are simulated on the picture: a web page cannot set a phone's real aperture, and the phone keeps exposing automatically underneath. The Light tab has warmth, tint and grain.

The meter is there to teach the move to a manual film camera. A needle shows stops over or under, and a line of advice gives a setting that suits the light and says why (small aperture in bright light, open up as it falls, 1/60 as the handheld limit, Sunny 16 in full sun). When the film is too slow to hold by hand it says whether to push one or two stops and what to tell the lab, or to use a tripod; slide film is limited to one stop and instant film to none. "Set this" applies the advice. Push +1 and +2 raise the speed the film is rated at and add contrast and grain to the picture. Tapping the picture meters that spot against the whole frame, and the advice warns when the scene has more contrast than slide film holds. It also says which film speeds suit the light and names a better film from the camera bag if there is one.

Scene brightness is picked from a list (bright sun to street at night). On Android Chrome, when the phone reports its own exposure, an Auto option reads it from that instead.

Browsers give a page the camera only over https or on localhost. So it works in the web build once that is hosted on https, and in the Mac's own browser, but not on a phone that opens the Mac app over the home network (plain http).

## Finding films

The filter panel on the Films page narrows the catalog by brand, type (colour negative, slide, B&W, instant, motion picture, tungsten, infrared, chromogenic, orthochromatic), speed, the decade a film was on sale, whether it is still made, and look (grain, contrast, colour, warm or cool). Filters combine, each chip shows how many films it would leave, and the list can be sorted by name, ISO or year. The type and look groups are worked out from each film's name and recipe, so a few films may be missing from a group.
