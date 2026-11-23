#!/usr/bin/env python3
"""
ek-site-model — write the 3D site-model section into an ek-shell output.

  python skills/ek-site-model/build.py --brief work/brief.json --model work/model.json --out output/index.html [--root .] [--views model-views.json]

--views (or the brief's site.model_views_file) is the views file the admin portal's Save this view downloads,
relative to --root; it replaces site.model_views, validated the same way.

Reads the viewer JSON written by export_3dm.py (terrain, water, existing buildings, proposed buildings as
separate meshes, trees as records, paths as polylines), replaces the shell's <section data-feature="model">
slot, inserts <style data-feature="model"> at <!-- ek:styles --> and, at <!-- ek:scripts -->, the pinned
three.js r128 UMD (cdnjs, SRI) followed by <script data-feature="model">. Idempotent.
The interaction is the one Massing Studio uses: drag to orbit, right-drag / shift-drag or two fingers to
pan, scroll or pinch to zoom, double-click to reset, a sun with azimuth and altitude, soft shadows, matte
greys so the buildings are the only colour, and labels that sit on the facade you are looking at. Every
proposed building is a reaction target: tap it, say whether its spot works, say why through the bar.
Model and brief strings are data: HTML-escaped into markup, JSON-encoded (</ neutralised) into the inline
SM object, rendered with textContent only. The mesh buffers are base64 numbers, never code.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import math
import re
import sys
from io import BytesIO
from pathlib import Path

FEATURE = "model"
THREE_SRC = "https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"
THREE_SRI = "sha384-CI3ELBVUz9XQO+97x6nwMDPosPR5XvsxW2ua7N1Xeygeh1IxtgqtCkGfQY9WWdHu"  # computed 2026-10-26 from cdnjs bytes
MAX_BUILDINGS = 12
MAX_TREES = 3000
MAX_CURVES = 400
MAX_BYTES = 6_000_000
MAX_COORD = 100_000.0
B64 = re.compile(r"^[A-Za-z0-9+/]*={0,2}$")
THREE_TAG = f'<script src="{THREE_SRC}" integrity="{THREE_SRI}" crossorigin="anonymous" data-feature="lib-three"></script>'


def log(msg: str) -> None:
    print(f"[ek-site-model] {msg}", file=sys.stderr)


def json_inline(obj) -> str:
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "<\\!--")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def load_model(rel: str, root: Path, warnings: list[str]) -> dict | None:
    """The model path comes from the command line, but it is still resolved under --root so a brief or manifest
    that names it cannot point the build at an arbitrary file."""
    if rel.startswith(("\\\\", "//")) or Path(rel).is_absolute() or rel.startswith("\\") or ":" in rel[:3]:
        warnings.append(f"model path must be relative to --root: {rel!r}")
        return None
    root_r = root.resolve()
    path = (root / rel).resolve()
    if path != root_r and root_r not in path.parents:
        warnings.append(f"model outside --root: {rel!r}")
        return None
    if not path.is_file():
        warnings.append(f"model not found: {rel}")
        return None
    if path.stat().st_size > MAX_BYTES:
        warnings.append(f"model is {path.stat().st_size // 1024} KB, over the {MAX_BYTES // 1024} KB cap; re-export lighter")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        warnings.append(f"model not readable ({type(e).__name__})")
        return None


def num(v, default=0.0):
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def check_buffer(m: dict, what: str, warnings: list[str]) -> dict | None:
    """Decode the buffers once here so a tampered model.json is refused at build time, not in the visitor's browser."""
    import base64
    import struct
    pos, idx = m.get("pos"), m.get("idx")
    if not isinstance(pos, str) or not isinstance(idx, str) or not B64.match(pos) or not B64.match(idx) or len(pos) % 4 or len(idx) % 4:
        warnings.append(f"{what}: mesh buffers are not base64; skipped")
        return None
    it = m.get("idx_type")
    if it not in ("u16", "u32"):
        warnings.append(f"{what}: unknown index type; skipped")
        return None
    try:
        pb, ib = base64.b64decode(pos, validate=True), base64.b64decode(idx, validate=True)
    except (ValueError, TypeError):
        warnings.append(f"{what}: buffers do not decode; skipped")
        return None
    isz = 2 if it == "u16" else 4
    if len(pb) % 12 or len(ib) % (3 * isz) or not pb or not ib:
        warnings.append(f"{what}: buffer sizes are not whole triangles; skipped")
        return None
    nv = len(pb) // 12
    ind = struct.unpack(f"<{len(ib) // isz}{'H' if isz == 2 else 'I'}", ib)
    if max(ind) >= nv:
        warnings.append(f"{what}: an index points past the vertex list; skipped")
        return None
    xs = struct.unpack(f"<{nv * 3}f", pb)
    if not all(math.isfinite(v) and abs(v) <= MAX_COORD for v in xs):
        warnings.append(f"{what}: a coordinate is not finite or is beyond {MAX_COORD:.0f} m; skipped")
        return None
    bb = [min(xs[0::3]), min(xs[1::3]), min(xs[2::3]), max(xs[0::3]), max(xs[1::3]), max(xs[2::3])]
    return {"pos": pos, "idx": idx, "idx_type": it, "verts": nv, "tris": len(ind) // 3, "bbox": [round(v, 3) for v in bb]}


def model_data(model: dict, brief: dict, warnings: list[str]) -> dict:
    meshes = []
    for m in model.get("meshes") or []:
        if not isinstance(m, dict):
            continue
        kind = str(m.get("kind") or "")
        if kind not in ("terrain", "water", "existing"):
            warnings.append(f"mesh kind {kind!r} not drawn")
            continue
        b = check_buffer(m, f"mesh {kind}", warnings)
        if b:
            meshes.append({"kind": kind, **b})
    if not any(m["kind"] == "terrain" for m in meshes):
        warnings.append("no terrain mesh; the model floats on a flat ground")
    buildings = []
    raw = model.get("buildings") or []
    if len(raw) > MAX_BUILDINGS:
        warnings.append(f"{len(raw)} buildings; only the first {MAX_BUILDINGS} are reaction targets")
        raw = raw[:MAX_BUILDINGS]
    seen = set()
    views = {}
    for v in ((brief.get("site") or {}).get("views") or []):
        if isinstance(v, dict) and v.get("building") and num(v.get("bearing_deg"), None) is not None:
            sl = v.get("source_slide")
            views[str(v["building"]).strip().lower()] = {"bearing": num(v["bearing_deg"]) % 360, "slide": (str(sl)[:12] if sl not in (None, "", False) else None)}
    for i, b in enumerate(raw):
        if not isinstance(b, dict):
            continue
        label = str(b.get("label") or f"Building {i + 1}").strip()[:60]
        if label.lower() in seen:
            warnings.append(f"duplicate building label {label!r}; reactions target by label")
        seen.add(label.lower())
        buf = check_buffer(b, f"building {label}", warnings)
        if not buf:
            continue
        c = b.get("center")
        if not (isinstance(c, list) and len(c) == 3):
            c = [(buf["bbox"][0] + buf["bbox"][3]) / 2, (buf["bbox"][1] + buf["bbox"][4]) / 2, (buf["bbox"][2] + buf["bbox"][5]) / 2]
        # exact match on the label, or on the label without its position word ("Hermitage cabin (north)" → "Hermitage cabin")
        base = re.sub(r"\s*\([^)]*\)\s*$", "", label).strip().lower()
        view = views.get(label.lower()) or views.get(base)
        buildings.append({"label": label, "center": [num(x) for x in c], "view": view, **buf})
    trees = []
    for t in (model.get("trees") or [])[:MAX_TREES]:
        if isinstance(t, list) and len(t) == 5 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in t):
            trees.append([round(float(v), 2) for v in t])
    if len(model.get("trees") or []) > MAX_TREES:
        warnings.append(f"{len(model['trees'])} trees; only the first {MAX_TREES} are drawn")
    curves = []
    for c in (model.get("curves") or [])[:MAX_CURVES]:
        if isinstance(c, list) and len(c) >= 2 and all(isinstance(p, list) and len(p) == 3 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in p) for p in c):
            curves.append(c)
    return {"meshes": meshes, "buildings": buildings, "trees": trees, "curves": curves}


MAX_VIEWS = 16
MAX_DEFAULT_AT = 2           # generated defaults: Overview, From the south, From above, then at most two "At <building>"
MAX_VIEWS_FILE = 200_000     # a views file is a short JSON array
HOME_ORBIT = {"th": -0.9, "ph": 0.95, "r": 1.0, "pan": [0.0, 0.0]}
COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


def clean_line(v, cap: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:cap]


def find_building(name, buildings: list[dict]) -> dict | None:
    """Exact label, then case-insensitive, then the label without its position word."""
    if not isinstance(name, str) or not name.strip():
        return None
    n = name.strip()
    for b in buildings:
        if b["label"] == n:
            return b
    low = n.lower()
    for b in buildings:
        if b["label"].lower() == low or re.sub(r"\s*\([^)]*\)\s*$", "", b["label"]).strip().lower() == low:
            return b
    return None


def is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def clean_orbit(o) -> dict | None:
    """th, ph, r finite numbers; pan absent or two finite numbers. ph and r are clamped to what the viewer allows."""
    if not isinstance(o, dict) or not all(is_num(o.get(k)) for k in ("th", "ph", "r")):
        return None
    pan = o.get("pan", [0, 0])
    if not (isinstance(pan, list) and len(pan) == 2 and all(is_num(p) for p in pan)):
        return None
    return {"th": round(float(o["th"]), 4), "ph": round(max(0.12, min(1.52, float(o["ph"]))), 4), "r": round(max(0.15, min(4.0, float(o["r"]))), 4),
            "pan": [round(max(-MAX_COORD, min(MAX_COORD, float(pan[0]))), 2), round(max(-MAX_COORD, min(MAX_COORD, float(pan[1]))), 2)]}


def contained(rel, root: Path, what: str, warnings: list[str]) -> Path | None:
    """A relative path that resolves under --root, or None with a warning."""
    if not isinstance(rel, str) or not rel.strip():
        warnings.append(f"{what}: no path given")
        return None
    rel = rel.strip()
    if rel.startswith(("\\\\", "//", "\\", "/")) or Path(rel).is_absolute() or ":" in rel[:3]:
        warnings.append(f"{what} must be relative to --root: {rel!r}")
        return None
    root_r = root.resolve()
    path = (root / rel).resolve()
    if path != root_r and root_r not in path.parents:
        warnings.append(f"{what} outside --root: {rel!r}")
        return None
    if not path.is_file():
        warnings.append(f"{what} not found: {rel}")
        return None
    return path


def load_views_file(rel, root: Path, what: str, warnings: list[str]):
    """A views file (model-views.json, downloaded from the admin portal's Save this view): a JSON array in the
    site.model_views format. Returns the list, or None with a warning."""
    path = contained(rel, root, what, warnings)
    if path is None:
        return None
    if path.stat().st_size > MAX_VIEWS_FILE:
        warnings.append(f"{what} is {path.stat().st_size // 1024} KB, over the {MAX_VIEWS_FILE // 1000} KB cap")
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError) as e:
        warnings.append(f"{what} not readable ({type(e).__name__})")
        return None
    # two shapes: the older plain array of views, or {"model_views": [...], "walkthrough": [...]} (what the admin
    # portal downloads since the walkthrough was added). Returned as (views, walkthrough or None).
    if isinstance(raw, dict):
        if not isinstance(raw.get("model_views"), list):
            warnings.append(f"{what} has no model_views array")
            return None
        return raw["model_views"], (raw["walkthrough"] if "walkthrough" in raw else None)
    if not isinstance(raw, list):
        warnings.append(f"{what} is not a JSON array of views, nor an object with model_views")
        return None
    return raw, None


def model_views(brief: dict, data: dict, warnings: list[str], override: list | None = None) -> list[dict]:
    """Set views for the chip row. A views list (from --views or site.model_views_file, else site.model_views) is
    used exactly, bad entries warned and skipped; else defaults from the model and site.views[]. Capped at MAX_VIEWS."""
    site = brief.get("site") or {}
    B = data["buildings"]
    raw = override if override is not None else site.get("model_views")
    out: list[dict] = []
    if raw is not None and not isinstance(raw, list):
        warnings.append("site.model_views is not a list; using the default views")
        raw = None
    if isinstance(raw, list):
        for i, v in enumerate(raw):
            if not isinstance(v, dict):
                warnings.append(f"model_views[{i}] is not an object; skipped")
                continue
            name, kind = clean_line(v.get("name"), 200), v.get("kind")
            if not name:
                warnings.append(f"model_views[{i}] has no name; skipped")
                continue
            if len(name) > 40:
                warnings.append(f"model_views[{i}] name is {len(name)} characters, over 40; skipped")
                continue
            view = {"name": name, "kind": kind}
            if kind == "overview":
                view["orbit"] = dict(HOME_ORBIT, pan=[0.0, 0.0])
            elif kind == "orbit":
                o = clean_orbit(v.get("orbit"))
                if not o:
                    warnings.append(f"model view {name!r}: orbit needs finite th, ph, r and pan [x, z]; skipped")
                    continue
                view["orbit"] = o
            elif kind == "stand":
                b = find_building(v.get("building"), B)
                if not b:
                    warnings.append(f"model view {name!r}: building {v.get('building')!r} is not in the model; skipped")
                    continue
                view["building"] = b["label"]
            elif kind == "bearing":
                d = v.get("bearing_deg") if is_num(v.get("bearing_deg")) else None
                if d is None:
                    warnings.append(f"model view {name!r}: bearing_deg is not a number; skipped")
                    continue
                view["bearing"] = round(d % 360, 1)
                if v.get("building") not in (None, ""):
                    b = find_building(v.get("building"), B)
                    if not b:
                        warnings.append(f"model view {name!r}: building {v.get('building')!r} is not in the model; skipped")
                        continue
                    view["building"] = b["label"]
            elif kind == "camera":
                # a free camera: eye and look as [x east, z south, metres above the base], the base being the terrain under
                # that point ("ground") or the top of a named building ("roof"). For the walk's street-level and roof stops.
                def pt(p):
                    return ([round(float(p[0]), 2), round(float(p[1]), 2), round(float(p[2]), 2)]
                            if isinstance(p, list) and len(p) == 3 and all(is_num(c) for c in p) and abs(p[0]) <= MAX_COORD and abs(p[1]) <= MAX_COORD and -100 <= p[2] <= 1000 else None)
                eye, look = pt(v.get("eye")), pt(v.get("look"))
                if not eye or not look or (eye[0] == look[0] and eye[1] == look[1]):
                    warnings.append(f"model view {name!r}: camera needs eye and look as [x, z, height], not one above the other; skipped")
                    continue
                view["eye"], view["look"] = eye, look
                if v.get("base") == "roof":
                    b = find_building(v.get("building"), B)
                    if not b:
                        warnings.append(f"model view {name!r}: base roof needs a building that is in the model; skipped")
                        continue
                    view["roof"] = b["label"]
                elif v.get("base") not in (None, "", "ground"):
                    warnings.append(f"model view {name!r}: base {v.get('base')!r} is not ground or roof; ground used")
            else:
                warnings.append(f"model view {name!r}: kind {kind!r} is not overview, orbit, stand, bearing or camera; skipped")
                continue
            if v.get("hidden") is True:   # a view the walk uses that is not offered in the Views row
                view["hidden"] = True
            text = clean_line(v.get("text"), 160)
            if text:
                view["text"] = text
            out.append(view)
    else:
        out = [{"name": "Overview", "kind": "overview", "orbit": dict(HOME_ORBIT, pan=[0.0, 0.0])},
               # camera on +z (south of the centre, north is -z), a little lower than the overview
               {"name": "From the south", "kind": "orbit", "orbit": {"th": round(math.pi / 2, 4), "ph": 1.15, "r": 1.0, "pan": [0.0, 0.0]}},
               # nearly plan, still from the south so north stays up the screen
               {"name": "From above", "kind": "orbit", "orbit": {"th": round(math.pi / 2, 4), "ph": 0.3, "r": 1.1, "pan": [0.0, 0.0]}}]
        # then at most two "At <building>" views, one per building: buildings with a site.views bearing first (the
        # bearing view, named "At <building>"), then modelled buildings without one (a plain stand view)
        at: list[dict] = []
        for v in (site.get("views") or []):
            if len(at) >= MAX_DEFAULT_AT:
                break
            if not isinstance(v, dict) or num(v.get("bearing_deg"), None) is None:
                continue
            b = find_building(v.get("building"), B)
            if not b or any(x["building"] == b["label"] for x in at):
                continue
            d = num(v["bearing_deg"]) % 360
            sl = v.get("source_slide")
            at.append({"name": f"At {b['label']}"[:40], "kind": "bearing", "bearing": round(d, 1), "building": b["label"],
                       "text": f"Looking {COMPASS[round(d / 45) % 8]}, the view the presentation gives {b['label']}" + (f" (slide {str(sl)[:12]})" if sl not in (None, "", False) else "") + "."})
        for b in B:
            if len(at) >= MAX_DEFAULT_AT:
                break
            if not any(x["building"] == b["label"] for x in at):
                at.append({"name": f"At {b['label']}"[:40], "kind": "stand", "building": b["label"]})
        out += at
    seen, uniq = set(), []
    for v in out:
        if v["name"].lower() in seen:
            warnings.append(f"duplicate model view name {v['name']!r}; skipped")
            continue
        seen.add(v["name"].lower())
        uniq.append(v)
    if len(uniq) > MAX_VIEWS:
        warnings.append(f"{len(uniq)} model views; only the first {MAX_VIEWS} are offered")
    return uniq[:MAX_VIEWS]


MAX_STOPS = 12
WALK_IMG_W = 960                 # a stop's render in the caption
WALK_FULL_W = 1500               # a render or map shown over the whole stage
WALK_IMG_BUDGET = 2_800_000      # all stop images together, as embedded
MAX_VIA = 4
MAX_MAP_LINES = 4
MAX_MAP_POINTS = 12
WALK_IMG_SOURCE_MAX = 12_000_000
WALK_IMG_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def capped(v, cap: int, what: str, warnings: list[str]) -> str:
    """One line of plain text, at most cap characters; anything that is not a string is dropped with a warning,
    and a cut is said out loud."""
    if v in (None, ""):
        return ""
    if not isinstance(v, str):
        warnings.append(f"{what} is not text; left out")
        return ""
    s = re.sub(r"\s+", " ", v).strip()
    if len(s) > cap:
        warnings.append(f"{what} is {len(s)} characters; cut to {cap}")
        s = s[:cap].rstrip()
    return s


def embed_stop_image(rel, root: Path, what: str, warnings: list[str], width: int = WALK_IMG_W) -> str:
    """A data: URI for one of the team's renders (jpg / png / webp under --root), downscaled and re-encoded so EXIF
    goes; '' with a warning otherwise. No SVG here: a stop image is a raster render."""
    path = contained(rel, root, what, warnings)
    if path is None:
        return ""
    mime = WALK_IMG_TYPES.get(path.suffix.lower())
    if not mime:
        warnings.append(f"{what}: {path.suffix or 'no extension'} is not jpg, png or webp; not embedded")
        return ""
    if path.stat().st_size > WALK_IMG_SOURCE_MAX:
        warnings.append(f"{what} is {path.stat().st_size // 1024} KB; not embedded")
        return ""
    data = path.read_bytes()
    try:
        from PIL import Image  # type: ignore
        im = Image.open(BytesIO(data))
        im.load()
        if im.width > width:
            im.thumbnail((width, width * 3))
        buf = BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=80, optimize=True)
        data, mime = buf.getvalue(), "image/jpeg"
    except ImportError:
        if len(data) > 400_000:
            warnings.append(f"{what}: Pillow is not installed and the file is over 400 KB; not embedded")
            return ""
        warnings.append(f"{what}: Pillow is not installed; embedded as-is (EXIF not stripped, not downscaled)")
    except Exception as e:  # a file that is not the image its name says
        warnings.append(f"{what} not embedded ({type(e).__name__})")
        return ""
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


MAX_MAP_FILE = 3_000_000
MAX_MAP_NUMBERS = 700_000
MAP_LAYERS = ("roads", "coast", "water", "parks", "rail", "buildings")


def context_map(mp: dict, root: Path, what: str, warnings: list[str]):
    """A context map file written by context_osm.py (open data, or the designer's own GeoJSON): polylines in whole
    metres. Checked number by number and turned into SVG path strings here, so the page receives only digits and the
    letters M, L and Z; every colour and line weight is the page's own (tokens). Returns (config, drawing) or None."""
    path = contained(mp.get("data"), root, f"{what} map data", warnings)
    if path is None:
        return None
    if path.stat().st_size > MAX_MAP_FILE:
        warnings.append(f"{what} map data is {path.stat().st_size // 1024} KB, over {MAX_MAP_FILE // 1000} KB; map left out")
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError) as e:
        warnings.append(f"{what} map data not readable ({type(e).__name__}); map left out")
        return None
    size = doc.get("size") if isinstance(doc, dict) else None
    if not (isinstance(doc, dict) and doc.get("kind") == "ek-context-map" and isinstance(size, list) and len(size) == 2
            and all(is_num(v) and 10 <= v <= 200_000 for v in size)):
        warnings.append(f"{what} map data is not a context map from context_osm.py; map left out")
        return None
    w, h = int(size[0]), int(size[1])
    site = mp.get("site_m") if mp.get("site_m") is not None else doc.get("site")
    if not (isinstance(site, list) and len(site) == 2 and all(is_num(v) for v in site) and 0 <= site[0] <= w and 0 <= site[1] <= h):
        warnings.append(f"{what} map has no site point inside the drawing (context_osm.py --site-streets or --site-lonlat); map left out")
        return None
    budget = [MAX_MAP_NUMBERS]

    def ok(p) -> bool:
        if not (isinstance(p, list) and len(p) >= 4 and len(p) % 2 == 0 and len(p) <= 4000):
            return False
        if not all(is_num(v) and -2000 <= v <= 202_000 for v in p):
            return False
        budget[0] -= len(p)
        return budget[0] >= 0

    def d(p, close=False) -> str:
        return "M" + "L".join(f"{int(round(p[i]))},{int(round(p[i + 1]))}" for i in range(0, len(p), 2)) + ("Z" if close else "")
    want = [clean_line(x, 60).lower() for x in (mp.get("highlight") if isinstance(mp.get("highlight"), list) else []) if isinstance(x, str)][:MAX_MAP_LINES]
    out = {k: [] for k in ("r1", "r2", "r3", "hl", "coast", "water", "parks", "rail", "bld")}
    hl_pts: list[tuple[float, float]] = []
    found: set[str] = set()
    for r in (doc.get("roads") if isinstance(doc.get("roads"), list) else []):
        if not (isinstance(r, dict) and ok(r.get("p"))):
            continue
        name = r.get("n").strip().lower() if isinstance(r.get("n"), str) else ""
        if name and name in want:
            out["hl"].append(d(r["p"]))
            found.add(name)
            hl_pts += [(r["p"][i], r["p"][i + 1]) for i in range(0, len(r["p"]), 2)]
        out["r" + str(r.get("c") if r.get("c") in (1, 2, 3) else 3)].append(d(r["p"]))
    for key, dest, close in (("coast", "coast", False), ("rail", "rail", False), ("water", "water", True), ("parks", "parks", True), ("buildings", "bld", True)):
        for p in (doc.get(key) if isinstance(doc.get(key), list) else []):
            if ok(p):
                out[dest].append(d(p, close))
    if budget[0] < 0:
        warnings.append(f"{what} map data has more than {MAX_MAP_NUMBERS} coordinates; the rest is not drawn")
    for n in want:
        if n not in found:
            warnings.append(f"{what} map: no street called {n!r} in the data; not highlighted")
    radius = float(mp["radius_m"]) if is_num(mp.get("radius_m")) and 5 <= mp["radius_m"] <= 5000 else 90.0
    cfg = {"data": re.sub(r"\s+", " ", mp["data"]).strip()[:200], "radius_m": radius}
    if want:
        cfg["highlight"] = [x for x in (mp.get("highlight") or []) if isinstance(x, str) and clean_line(x, 60).lower() in found]
    for key, cap in (("site_label", 60), ("alt", 200)):
        t = capped(mp.get(key), cap, f"{what} map {key}", warnings)
        if t:
            cfg[key] = t
    credit = capped(doc.get("credit"), 120, f"{what} map credit", warnings)
    if not credit:
        warnings.append(f"{what} map data carries no credit line; say where the data is from if its licence asks for it")
    vec = {"w": w, "h": h, "site": [int(round(site[0])), int(round(site[1]))], "r": radius, "credit": credit, "d": {k: "".join(v) for k, v in out.items() if v}}
    if hl_pts:
        # the label sits on the highlighted street, a little way past the ring, on the side with more room
        ty = site[1] + radius * 2.6 if site[1] < h * 0.6 else site[1] - radius * 2.6
        at = min(hl_pts, key=lambda q: (q[0] - site[0]) ** 2 + (q[1] - ty) ** 2)
        vec["hl_at"] = [int(round(at[0])), int(round(at[1]))]
        vec["hl_label"] = clean_line((cfg.get("highlight") or [""])[0], 40)
    return cfg, vec


def walkthrough(raw, views: list[dict], data: dict, root: Path, warnings: list[str]) -> list[dict]:
    """site.walkthrough[]: the ordered stops of the guided walk. Each names one of the model views and carries what is
    shown there. A bad entry is warned and skipped; at most MAX_STOPS are kept. Every string is plain text."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        warnings.append("site.walkthrough is not a list; no walkthrough built")
        return []
    by_name = {v["name"].lower(): v for v in views}
    out: list[dict] = []
    spent = 0
    for i, s in enumerate(raw):
        if len(out) >= MAX_STOPS:
            warnings.append(f"{len(raw)} walkthrough stops; only the first {MAX_STOPS} usable ones are kept")
            break
        if not isinstance(s, dict):
            warnings.append(f"walkthrough[{i}] is not an object; skipped")
            continue
        vn = s.get("view")
        v = by_name.get(re.sub(r"\s+", " ", vn).strip().lower()) if isinstance(vn, str) else None
        if not v and vn in (None, "") and isinstance(s.get("map"), dict):
            v = {"name": ""}   # a map stop may leave out the view: the camera waits straight above the site
        if not v:
            warnings.append(f"walkthrough[{i}]: view {vn!r} is not one of the model views; skipped")
            continue
        what = f"walkthrough[{i}] ({v['name'] or 'map'})"
        stop = {"view": v["name"], "title": capped(s.get("title"), 60, f"{what} title", warnings) or v["name"] or "The site",
                "text": capped(s.get("text"), 280, f"{what} text", warnings)}
        q = capped(s.get("question"), 140, f"{what} question", warnings)
        if q:
            stop["q"] = q
        # what a reaction at this stop is about: the stop's own building, else the view's building, else the stop title
        b = None
        if s.get("building") not in (None, ""):
            b = find_building(s.get("building"), data["buildings"])
            if not b:
                warnings.append(f"{what}: building {s.get('building')!r} is not in the model; reactions here target the view's building, else the stop's title")
        if b:
            stop["building"] = b["label"]
        elif v.get("building"):
            stop["building"] = v["building"]
        # via: views the camera passes through on the way to this stop (a flight along a street, say)
        if s.get("via") not in (None, "", []):
            via = []
            for n in (s["via"] if isinstance(s["via"], list) else [s["via"]])[:MAX_VIA]:
                w = by_name.get(re.sub(r"\s+", " ", n).strip().lower()) if isinstance(n, str) else None
                if w:
                    via.append(w["name"])
                else:
                    warnings.append(f"{what}: via view {n!r} is not one of the model views; left out")
            if isinstance(s["via"], list) and len(s["via"]) > MAX_VIA:
                warnings.append(f"{what}: only the first {MAX_VIA} via views are used")
            if via:
                stop["via"] = via
        full = s.get("display") == "full"
        if s.get("display") not in (None, "", "caption", "full"):
            warnings.append(f"{what}: display {s.get('display')!r} is not caption or full; caption used")
        # map: a drawing shown over the whole stage with the site circled and up to four lines highlighted; positions are
        # fractions of the image (0 to 1 from its left and top), so they hold at any size
        mp = s.get("map")
        if mp not in (None, ""):
            def frac(p):
                return isinstance(p, list) and len(p) == 2 and all(is_num(c) and 0 <= c <= 1 for c in p)
            if isinstance(mp, dict) and mp.get("data") not in (None, ""):
                mv = context_map(mp, root, what, warnings)   # a drawn map from context_osm.py's file, in the page's own style
                if mv:
                    stop["map"], stop["mapv"] = mv
            elif not isinstance(mp, dict) or not frac(mp.get("site")):
                warnings.append(f"{what}: map needs an image and site [u, v] between 0 and 1; map left out")
            else:
                uri = embed_stop_image(mp.get("image"), root, f"{what} map image", warnings, WALK_FULL_W)
                if uri and spent + len(uri) > WALK_IMG_BUDGET:
                    warnings.append(f"{what} map image left out: the stop images together pass {WALK_IMG_BUDGET // 1000} KB")
                    uri = ""
                if uri:
                    spent += len(uri)
                    m = {"image": re.sub(r"\s+", " ", mp["image"]).strip()[:200], "site": [round(float(c), 4) for c in mp["site"]],
                         "radius": round(min(0.3, max(0.005, float(mp["radius"]))), 4) if is_num(mp.get("radius")) else 0.03, "lines": []}
                    for key, cap in (("site_label", 60), ("alt", 200), ("credit", 120)):
                        t = capped(mp.get(key), cap, f"{what} map {key}", warnings)
                        if t:
                            m[key] = t
                    for j, ln in enumerate((mp.get("lines") if isinstance(mp.get("lines"), list) else [])[:MAX_MAP_LINES]):
                        pts = ln.get("points") if isinstance(ln, dict) else None
                        if not (isinstance(pts, list) and 2 <= len(pts) <= MAX_MAP_POINTS and all(frac(p) for p in pts)):
                            warnings.append(f"{what} map line {j}: needs 2 to {MAX_MAP_POINTS} points [u, v] between 0 and 1; left out")
                            continue
                        m["lines"].append({"label": capped(ln.get("label"), 40, f"{what} map line {j} label", warnings), "points": [[round(float(c), 4) for c in p] for p in pts]})
                    stop["map"], stop["mapimg"] = m, uri
        if not stop["view"] and "map" not in stop:
            warnings.append(f"walkthrough[{i}] has neither a usable view nor a usable map; skipped")
            continue
        img = s.get("image")
        if img not in (None, ""):
            uri = embed_stop_image(img, root, f"{what} image", warnings, WALK_FULL_W if full else WALK_IMG_W)
            if uri and spent + len(uri) > WALK_IMG_BUDGET:
                warnings.append(f"{what} image left out: the stop images together pass {WALK_IMG_BUDGET // 1000} KB")
                uri = ""
            if uri:
                spent += len(uri)
                stop["img"] = uri
                stop["image"] = re.sub(r"\s+", " ", img).strip()[:200]   # the path, so the admin's file can carry it back
                if full:
                    stop["full"] = True
                alt = capped(s.get("image_alt"), 200, f"{what} image_alt", warnings)
                if alt:
                    stop["alt"] = alt
                else:
                    warnings.append(f"{what} image has no image_alt; screen-reader users get the stop text only")
        out.append(stop)
    return out


def about_text(data: dict, brief: dict) -> str:
    """What is in the model, from the data; what is not, from the brief's own note. Never a sentence about another project."""
    n = len(data["buildings"])
    kinds = [m["kind"] for m in data["meshes"]]
    parts = []
    if "terrain" in kinds:
        parts.append("the ground")
    if "water" in kinds:
        parts.append("the water")
    if data["trees"]:
        parts.append("the trees")
    if "existing" in kinds:
        parts.append("the existing buildings")
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
    if n:
        parts.append(f"{words.get(n, str(n))} proposed building{'s' if n != 1 else ''}")
    inside = ", ".join(parts[:-1]) + (" and " + parts[-1] if len(parts) > 1 else (parts[0] if parts else "the site"))
    note = str(brief.get("model_note") or "").strip()
    not_in = " Anything the team has not modelled yet is not in it."
    if note:
        # the whole sentence of the brief's note that says what is not modelled, never a fragment
        for s in re.split(r"(?<=[.!?])\s+", note):
            if re.search(r"\bnot (?:modelled|in the (?:file|model))\b", s, re.I):
                not_in = " " + s.strip()[:240]
                break
    # model_about (optional, plain text): the card's whole sentence, for a model that is NOT the team's working file as
    # exported (for example a simplified massing made for the page). The page must say what the model is.
    custom = brief.get("model_about")
    if isinstance(custom, str) and custom.strip():
        return " ".join(custom.split())[:400]
    return f"The design team's working model, as exported: {inside}.{not_in}"


def section_html(data: dict, brief: dict) -> str:
    n = len(data["buildings"])
    chips = "".join(f'<button type="button" class="sm-chip" data-b="{html.escape(b["label"])}" aria-pressed="false">{html.escape(b["label"])}</button>' for b in data["buildings"])
    about = about_text(data, brief)
    each = "at the building" if n == 1 else "at each building"   # one building is not "each"
    vs = data.get("views") or []
    home = next((i for i, v in enumerate(vs) if v["kind"] == "overview"), 0 if vs and vs[0]["kind"] == "orbit" else -1)
    vchips = "".join(f'<button type="button" class="sm-chip sm-vchip" data-vi="{i}" aria-pressed="{"true" if i == home else "false"}" tabindex="{0 if i == max(home, 0) else -1}"{" hidden" if v.get("hidden") else ""}>{html.escape(v["name"])}</button>'
                     for i, v in enumerate(vs))
    nv = sum(1 for v in (data.get("views") or []) if not v.get("hidden"))
    # always in the markup (the admin portal can save a first view); hidden until the script shows it, and for
    # good when there is nothing to step through (one view or none) in the user portal
    views = (
        f'        <div class="sm-views" id="smViews" hidden>\n'
        f'          <span class="kicker sm-vlabel" aria-hidden="true">Views</span>\n'
        f'          <div class="sm-vrow"><button type="button" class="sm-vstep" id="smVPrev" aria-label="Previous view"{"" if nv > 1 else " hidden"}>&lsaquo;</button>'
        f'<div class="sm-vlist" id="smVList" role="toolbar" aria-label="Views of the model">{vchips}</div>'
        f'<button type="button" class="sm-vstep" id="smVNext" aria-label="Next view"{"" if nv > 1 else " hidden"}>&rsaquo;</button></div>\n'
        f'          <small class="sm-vtext" id="smVText" aria-live="polite"></small>\n'
        f'          <button type="button" class="sm-vsave" id="smVSave" hidden>Save this view</button>\n'
        f'          <form class="sm-vout" id="smVOut" hidden><label>Name <input type="text" id="smVName" maxlength="40" autocomplete="off" placeholder="What this view shows" required></label>'
        f'<label class="sm-vchk"><input type="checkbox" id="smVStop" checked> Make it a stop in the walkthrough</label>'
        f'<div class="sm-vstopf" id="smVStopF">'
        f'<label>Title <input type="text" id="smVTitle" maxlength="60" autocomplete="off" placeholder="Shown at the stop (default: the name)"></label>'
        f'<label>Text <textarea id="smVBody" maxlength="280" rows="3" placeholder="One or two sentences shown at this stop"></textarea></label>'
        f'<label>Question <input type="text" id="smVQ" maxlength="140" autocomplete="off" placeholder="Optional: what should people react to here?"></label>'
        f'<label>Image <input type="text" id="smVImg" maxlength="200" autocomplete="off" placeholder="Optional: a render&rsquo;s file name, e.g. views/entry.jpg"></label>'
        f'</div>'
        f'<div class="row"><button type="submit" class="primary" id="smVMake">Save the view</button><button type="button" id="smVClose">Close</button></div>'
        f'<div class="sm-vline" id="smVLine" hidden><small id="smVSavedL" hidden>Saved in this session:</small><ul class="sm-vsaved" id="smVSaved"></ul>'
        f'<small id="smVWalkL">Walkthrough order:</small><ol class="sm-vwalk" id="smVWalk"></ol>'
        f'<div class="row"><button type="button" class="primary" id="smVDl">Download views file</button><button type="button" id="smVCopy">Copy</button></div>'
        f'<small>Send this file to whoever builds the tool, or ask the kit&rsquo;s assistant to add these views. '
        f'It holds every view in the row above and the walkthrough stops in order; this page saves nothing, so changes last until you reload. '
        f'An image shows once the tool is rebuilt with that file in the project folder.</small></div></form>\n'
        f'        </div>\n'
    )
    # with a walkthrough the section opens on it, and the lede says so; the free viewer's sentence stays for the rest
    lede = (f"Turn the model, move the sun, stand {each} and look out. Then say whether its spot works for you, and {{how}} why."
            if not data.get("walk") else
            f"Take the walk the design team set out through the model, stop by stop, and say what you think at each one: {{how}} it. "
            f"Or explore freely: turn the model, move the sun, stand {each}.")
    # the caption of the guided walk: one box over the model, filled by the script with textContent (the image src is a
    # data: URI checked there). Always in the markup so the admin portal can try out a stop saved in the session.
    walk = (
        f'        <div class="sm-walk" id="smWalk" hidden>\n'
        f'          <div class="sm-wintro" id="smWIntro"><span class="kicker">Guided walk</span><b class="sm-wtitle" id="smWITitle"></b><p id="smWIText"></p>'
        f'<small class="sm-wdraft" id="smWDraft" hidden>Draft sequence, written from the brief: to confirm with the design team.</small>'
        f'<div class="row sm-wnav"><button type="button" class="primary" id="smWStart">Start the walkthrough</button><button type="button" id="smWSkip">Explore freely</button></div></div>\n'
        f'          <div class="sm-wstop" id="smWStop" hidden><button type="button" class="sm-wfig" id="smWFig" aria-pressed="false" aria-label="Make the image larger" hidden><img id="smWImg" alt=""></button>'
        f'<div class="sm-wbody" aria-live="polite"><span class="kicker" id="smWCount"></span><b class="sm-wtitle" id="smWTitle"></b><p id="smWText"></p></div>'
        f'<div class="row sm-wnav"><button type="button" id="smWBack" aria-label="Back to the previous stop">&lsaquo; Back</button><button type="button" class="primary" id="smWNext">Next &rsaquo;</button></div>'
        f'<div class="row sm-wnav"><button type="button" class="sm-wsay" id="smWSay">Say what you think</button><button type="button" id="smWFree">Explore freely</button></div></div>\n'
        f'        </div>\n'
        f'        <button type="button" class="sm-wresume" id="smWResume" hidden>&lsaquo; Back to the walkthrough</button>\n'
    )
    return (
        f'<section data-feature="model" data-title="The model" hidden>\n'
        f'  <h2>The site in 3D</h2>\n'
        f'  <p class="lede" data-with-voice="{html.escape(lede.format(how="speak or type"))}" data-without-voice="{html.escape(lede.format(how="type"))}">{html.escape(lede.format(how="type"))}</p>\n'
        f'  <div class="sm-wrap ek-bleed">\n'
        f'    <div class="sm ek-stage" id="sm">\n'
        f'      <div class="sm-view" id="smView">\n'
        f'        <canvas id="smCanvas" tabindex="0" aria-label="3D site model. Drag to turn; arrow keys turn, plus and minus zoom, 0 resets the view, Tab reaches the building buttons."></canvas>\n'
        f'        <div class="sm-labels" id="smLabels" aria-hidden="true"></div>\n'
        f'        <details class="sm-ovl sm-viewbox" id="smViewBox"><summary>Display</summary><div class="sm-vb">\n'
        f'          <label><input type="checkbox" id="smTrees" checked> trees</label>\n'
        f'          <label><input type="checkbox" id="smLabelsOn" checked> labels</label>\n'
        f'          <label><input type="checkbox" id="smShadows" checked> shadows</label>\n'
        f'          <div class="sm-sun"><span>Sun</span><input type="range" id="smAz" min="0" max="360" value="215" aria-label="Sun direction, degrees from north"><span id="smAzV">215°</span><input type="range" id="smAlt" min="5" max="85" value="42" aria-label="Sun height, degrees"><span id="smAltV">42°</span></div>\n'
        f'          <div class="sm-hint">Drag to turn · two fingers or shift-drag to move · pinch or scroll to zoom · double-tap to reset</div>\n'
        f'        </div></details>\n'
        f'        <div class="sm-fallback" id="smFallback" hidden><p id="smFallbackText"></p></div>\n'
        f'        <div class="sm-wstage" id="smWStage" hidden><div class="sm-wsbox" id="smWSBox"><img id="smWSImg" alt=""><svg id="smWSvg" aria-hidden="true"></svg><div class="sm-wslbls" id="smWSLbls" aria-hidden="true"></div></div><small class="sm-wscredit" id="smWSCredit"></small></div>\n'
        f'{walk}'
        f'      </div>\n'
        f'      <div class="sm-card" id="smCard">\n'
        f'{views}'
        f'        <small class="sm-about" id="smAbout">{html.escape(about)}</small>\n'
        f'        <div class="sm-chips" id="smChips" role="group" aria-label="Buildings">{chips}</div>\n'
        f'        <div class="sm-sel" id="smSel" hidden>\n'
        f'          <div class="row sm-selhead"><button type="button" class="sm-all" id="smAll">&larr; All buildings</button></div>\n'
        f'          <span class="sm-name" id="smName"></span>\n'
        f'          <small id="smMeta"></small>\n'
        f'          <div class="row" role="group" aria-label="Does this spot work?"><button type="button" class="sm-vote" data-v="keep" aria-pressed="false">The spot works</button><button type="button" class="sm-vote" data-v="move" aria-pressed="false">It should move</button></div>\n'
        f'          <div class="row"><button type="button" class="primary" id="smSay">Say why</button><button type="button" id="smStand">Stand here</button><button type="button" id="smBack" hidden>Back to overview</button><span class="chip sm-count" id="smCount" hidden></span></div>\n'
        f'          <div class="sm-mem" id="smMem" role="list" aria-label="Your notes on this building"></div>\n'
        f'        </div>\n'
        f'        <div class="row sm-none" id="smNone"><button type="button" id="smOverview">Overview</button><span class="sm-hint2">Tap a building, in the model or above, to react to it.</span></div>\n'
        f'        <div class="sm-slot" data-slot="pins" id="smSlot"></div>\n'
        f'      </div>\n'
        f'    </div>\n'
        f'  </div>\n'
        f'</section>'
    )


STYLE = """<style data-feature="model">
/* ===== ek-site-model: full-frame viewer in the Massing Studio manner, overlays floating over the canvas ===== */
.sm-wrap{position:relative}
.sm{position:relative;background:var(--soft);overflow:hidden;display:flex;flex-direction:column}
.sm-view{position:relative;flex:1;min-height:0;background:var(--soft)}
@media(max-width:899px){.sm-view{flex:0 0 auto}}
.sm-view canvas{display:block;width:100%;height:100%;touch-action:none;outline:none;cursor:grab} .sm-view canvas:active{cursor:grabbing}
.sm-view:focus-within{outline:3px solid var(--marker);outline-offset:-3px}
.sm-labels{position:absolute;inset:0;pointer-events:none;overflow:hidden}
.sm-lbl{position:absolute;transform:translate(-50%,-50%);white-space:nowrap;font-size:12px;color:var(--ink);background:var(--card);border-radius:999px;padding:2px 9px 2px 7px;box-shadow:0 1px 4px rgba(0,0,0,.12);display:flex;align-items:center;gap:6px}
.sm-lbl i{display:inline-block;width:8px;height:8px;border-radius:2px;background:var(--plan)} .sm-lbl.sel i{background:var(--marker)}
.sm-ovl{position:absolute;background:var(--card);border-radius:8px;box-shadow:0 1px 2px rgba(20,25,35,.05),0 10px 30px -14px rgba(20,25,35,.3);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);font-size:13px;color:var(--mute)}
.sm-viewbox{left:10px;top:10px;padding:0;max-width:calc(100% - 20px)} .sm-viewbox summary{cursor:pointer;list-style:none;padding:8px 12px;font-size:11px;text-transform:uppercase;letter-spacing:.08em;min-height:36px;display:flex;align-items:center}
.sm-viewbox summary::-webkit-details-marker{display:none} .sm-viewbox summary::before{content:"▸ "} .sm-viewbox[open] summary::before{content:"▾ "}
.sm-vb{padding:0 12px 10px;width:250px;max-width:100%;display:flex;flex-direction:column;gap:6px} .sm-vb label{display:flex;align-items:center;gap:8px;min-height:32px}
.sm-sun{display:grid;grid-template-columns:auto 1fr auto 1fr auto;gap:6px 8px;align-items:center} .sm-sun input[type=range]{width:100%;min-height:32px;accent-color:var(--marker)}
.sm-hint{font-size:12px;line-height:1.35} .sm-hint2{font-size:13px;color:var(--mute)}
.sm-fallback{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:16px;text-align:center;color:var(--mute);background:var(--soft)} .sm-fallback[hidden]{display:none}
.sm-card{flex:1 1 auto;min-height:0;overflow:auto;scrollbar-width:thin;background:var(--card);color:var(--ink);border:1px solid var(--line);border-width:1px 0 0;padding:10px 16px 14px;display:flex;flex-direction:column;gap:8px}
@media(min-width:900px){.sm{flex-direction:row} .sm-view{height:100%} .sm-card{flex:0 0 340px;width:340px;border-width:0 0 0 1px;gap:10px}}
.sm-about{font-size:13px;line-height:1.35;color:var(--mute)}
.sm-chips{display:flex;flex-wrap:wrap;gap:6px} .sm-chip{min-height:44px;padding:8px 14px;border-radius:999px;font-size:14px}
.sm-chip[aria-pressed=true]{background:var(--ink);color:var(--paper);border-color:var(--ink)}
.sm-sel[hidden],.sm-none[hidden],#smBack[hidden],#smOverview[hidden],#smCount[hidden],.sm-about[hidden],.sm-chips[hidden],.sm-slot[hidden]{display:none}
.sm-sel{display:flex;flex-direction:column;gap:8px} .sm-all{min-height:36px;padding:4px 10px;font-size:13px;color:var(--mute);border-color:transparent;background:transparent} .sm-name{font-size:24px;font-weight:500;line-height:1.05}
.sm-sun input[type=range]{min-height:44px}
.sm-sel small{color:var(--mute);font-size:13px} .sm-sel small:empty{display:none}
.sm-vote{min-height:44px;padding:8px 12px;border:1px solid var(--line);border-radius:22px;background:var(--paper);color:var(--ink);font-size:14px;display:inline-flex;align-items:center;gap:6px}
.sm-vote::before{content:"";width:12px;height:12px;border-radius:6px;border:2px solid var(--mute);flex:0 0 auto}
.sm-vote[aria-pressed=true]{background:var(--ink);color:var(--paper);border-color:var(--ink)} .sm-vote[aria-pressed=true]::before{background:var(--marker);border-color:var(--marker)}
.sm-mem{display:grid;gap:6px} .sm-mem:empty{display:none} .sm-slot{display:flex;flex-direction:column;gap:8px} .sm-slot:empty{display:none}
.sm-mem div{padding:8px 10px;border-left:3px solid var(--marker);background:var(--soft);border-radius:0 6px 6px 0;font-size:15px;overflow-wrap:anywhere}
.sm-mem audio{width:100%;max-width:320px;height:36px;display:block}
@media(prefers-reduced-motion:reduce){.sm-view canvas{transition:none}}
/* set views: one scrolling row with thumb-sized steppers on phones, a wrapping row from 900 px */
.sm-views{display:flex;flex-direction:column;gap:4px;min-width:0} .sm-vlabel{display:none}
.sm-vrow{display:flex;align-items:center;gap:6px;min-width:0}
.sm-vlist{display:flex;flex-wrap:nowrap;gap:6px;overflow-x:auto;scroll-snap-type:x proximity;scrollbar-width:none;flex:1 1 auto;min-width:0;padding:2px}
.sm-vlist::-webkit-scrollbar{display:none} .sm-vchip{flex:0 0 auto;white-space:nowrap;scroll-snap-align:start}
.sm-vstep{flex:0 0 44px;width:44px;min-height:44px;padding:0;border-radius:22px;font-size:22px;line-height:1}
.sm-vtext{font-size:13px;line-height:1.35;color:var(--mute)} .sm-vtext:empty{display:none}
.sm-vsave{align-self:flex-start;min-height:44px;padding:8px 14px;border-radius:999px;font-size:14px}
.sm-vout{display:flex;flex-direction:column;gap:6px;padding:8px 10px;margin:0;background:var(--soft);border-radius:var(--radius,6px);font-size:13px;min-width:0}
.sm-vout label{display:flex;align-items:center;gap:8px;min-width:0} .sm-vout input{flex:1;min-width:0;min-height:44px;font:inherit;padding:0 10px;border:1px solid var(--line);border-radius:var(--radius,6px);background:var(--paper);color:var(--ink)}
.sm-vout button{min-height:44px} .sm-vline{display:flex;flex-direction:column;gap:6px;min-width:0}
.sm-vsaved{margin:0;padding:0 0 0 18px;display:grid;gap:2px;font-size:14px;color:var(--ink)} .sm-vsaved li{overflow-wrap:anywhere}
.sm-vjson{display:block;width:100%;min-height:80px;font:12px/1.4 ui-monospace,Menlo,Consolas,monospace;padding:6px 8px;border:1px solid var(--line);background:var(--paper);color:var(--ink);border-radius:var(--radius,6px)}
.sm-views[hidden],.sm-views [hidden]{display:none}
@media(min-width:900px){.sm-vlabel{display:block} .sm-vstep{display:none} .sm-vlist{flex-wrap:wrap;overflow:visible}}
/* full screen (shell 2026-11-13): the model fills the screen on every width; the card is a float (top-right on desktop,
   above the reaction button on a phone) that folds to a tab named after the building or view; View sits under the legend */
body.ek-full .sm{display:block}
body.ek-full .sm-view{position:absolute;inset:0;height:100% !important}
body.ek-full .sm-viewbox{top:var(--ek-safe-top);left:12px}
body.ek-full .sm-card{position:absolute;z-index:3;right:12px;left:auto;top:var(--ek-safe-top);bottom:auto;width:340px;max-width:calc(100% - 24px);max-height:calc(100% - var(--ek-safe-top) - 12px);border:1px solid var(--line);border-radius:var(--radius,6px);background:var(--sheet-a);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);box-shadow:var(--float);padding:12px 44px 14px 14px}
@media(max-width:899px){
  body.ek-full .sm-card{left:12px;right:12px;width:auto;top:auto;bottom:calc(var(--bar-h,52px) + 24px);max-height:55%}
  body.ek-full .sm-card.ek-float--min{left:auto}
}
/* guided walk: one caption over the model (a float: it folds to a tab named after the stop); the card is away while it runs */
.sm.sm-walking > .sm-card{display:none !important}
.sm-walk{position:absolute;z-index:4;left:12px;right:12px;bottom:12px;max-height:64%;overflow:auto;scrollbar-width:thin;display:flex;flex-direction:column;gap:8px;padding:12px 44px 12px 14px;background:var(--sheet-a);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);border:1px solid var(--line);border-radius:10px;box-shadow:var(--float);color:var(--ink)}
.sm-walk[hidden],.sm-walk [hidden],.sm-wresume[hidden]{display:none}
.sm-walk.ek-float--min{right:auto}
.sm-wintro,.sm-wstop,.sm-wbody{display:flex;flex-direction:column;gap:6px;min-width:0}
.sm-wtitle{font-size:20px;font-weight:500;line-height:1.15;letter-spacing:-.01em} .sm-walk p{margin:0;font-size:15px;line-height:1.4;overflow-wrap:anywhere}
.sm-wdraft{color:var(--mute);font-size:13px}
.sm-wnav{display:flex;gap:8px;flex-wrap:nowrap} .sm-wnav button{min-height:44px} .sm-wnav .primary,.sm-wnav .sm-wsay{flex:1 1 auto;min-width:0}
.sm-wsay{white-space:normal;text-align:left;line-height:1.25;padding-top:6px;padding-bottom:6px}
.sm-wfig{display:block;width:100%;min-height:0;margin:0;padding:0;border:0;border-radius:6px;overflow:hidden;background:var(--soft);cursor:zoom-in}
.sm-wfig img{display:block;width:100%;height:112px;object-fit:cover}
.sm-walk--big .sm-wfig{cursor:zoom-out} .sm-walk--big .sm-wfig img{height:auto;max-height:46vh;object-fit:contain}
.sm-walk--big{max-height:86%}
.sm-wresume{position:absolute;z-index:3;right:12px;top:12px;min-height:44px;padding:0 16px;border-radius:22px;background:var(--sheet-a);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);box-shadow:var(--float);font-size:14px}
body.ek-full .sm-walk{bottom:calc(var(--bar-h,52px) + 24px);max-height:calc(64% - var(--bar-h,52px))}
body.ek-full .sm-walk--big{max-height:calc(100% - var(--ek-safe-top) - var(--bar-h,52px) - 36px)}
body.ek-full .sm-wresume{top:var(--ek-safe-top)}
@media(min-width:900px){
  .sm-walk,body.ek-full .sm-walk{left:auto;right:12px;top:12px;bottom:auto;width:380px;max-width:calc(100% - 24px);max-height:calc(100% - 24px)}
  body.ek-full .sm-walk{top:var(--ek-safe-top);max-height:calc(100% - var(--ek-safe-top) - 12px)}
  .sm-walk.sm-walk--big,body.ek-full .sm-walk.sm-walk--big{width:min(720px,calc(100% - 24px))} .sm-wfig img{height:200px} .sm-walk--big .sm-wfig img{max-height:60vh}
  .sm-wresume,body.ek-full .sm-wresume{top:auto;right:auto;left:50%;transform:translateX(-50%);bottom:24px}
}
/* the stage layer of the walk: a map with the site circled, or a render over the whole stage; it sits over the canvas
   and the building labels, under the caption */
.sm-wstage{position:absolute;inset:0;z-index:2;overflow:hidden;background:var(--paper);opacity:1;transition:opacity .3s ease}
.sm-wstage[hidden]{display:none} .sm-wstage--in,.sm-wstage--out{opacity:0}
.sm-wstage--zoom{opacity:0;transition:opacity .18s linear}  /* a map leaves in a short plain fade: measured, a longer fade or a zoom of a large drawing stalls the model's frames behind it for seconds on a slow renderer */
.sm-wsbox{position:absolute;left:0;top:0;width:100%;height:100%}
.sm-wsbox--move{transition:left 1.6s cubic-bezier(.4,0,.2,1),top 1.6s cubic-bezier(.4,0,.2,1),width 1.6s cubic-bezier(.4,0,.2,1),height 1.6s cubic-bezier(.4,0,.2,1)}
.sm-wsbox img{display:block;width:100%;height:100%;object-fit:cover} .sm-wstage--map .sm-wsbox img{object-fit:fill}
.sm-wsbox svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.sm-wstage--full .sm-wsbox svg,.sm-wstage--full .sm-wslbls{display:none}
.sm-wsline{fill:none;stroke:var(--marker);stroke-width:var(--lw,8px);stroke-linecap:round;stroke-linejoin:round;opacity:.8;stroke-dasharray:1;stroke-dashoffset:1;animation:smDraw 1.2s ease 1s forwards}
.sm-wsring{fill:none;stroke:var(--marker);stroke-width:var(--rw,6px);stroke-dasharray:1;stroke-dashoffset:1;animation:smDraw .8s ease .35s forwards}
@keyframes smDraw{to{stroke-dashoffset:0}}
.sm-wslbls{position:absolute;inset:0;pointer-events:none}
.sm-wslbl{position:absolute;white-space:nowrap;font-size:13px;font-weight:500;line-height:1.2;color:var(--ink);background:var(--card);border-radius:999px;padding:3px 10px;box-shadow:0 1px 4px rgba(0,0,0,.16);transform:translate(12px,-50%)}
.sm-wslbl--site{transform:translate(-50%,calc(-100% - 26px))} .sm-wslbl--line{transform:translate(12px,-120%)}
.sm-wscredit{position:absolute;right:12px;bottom:10px;font-size:11px;color:var(--mute);background:var(--sheet-a);border-radius:4px;padding:1px 6px} .sm-wscredit:empty{display:none}
/* a drawn map (context_osm.py): every colour and weight is the page's own, so the map and the page read as one drawing.
   Line weights are screen pixels (non-scaling), so the linework stays fine as the map closes in */
.sm-wstage--vec .sm-wsbox img{display:none} .sm-wstage--vec .sm-wsbox svg{overflow:hidden}
.sm-wstage--zoom .sm-m-hl,.sm-wstage--zoom .sm-m-ring{animation:none;opacity:.9}
.sm-m{fill:none;stroke:var(--ink);vector-effect:non-scaling-stroke;stroke-linejoin:round;stroke-linecap:round}
.sm-m-r3{stroke-width:.6px;opacity:.2} .sm-m-r2{stroke-width:1px;opacity:.38} .sm-m-r1{stroke-width:1.7px;opacity:.55}
.sm-m-coast{stroke:var(--plan);stroke-width:1.3px;opacity:.75} .sm-m-water{stroke:var(--plan);stroke-width:.8px;opacity:.5}
.sm-m-rail{stroke-width:.6px;opacity:.3;stroke-dasharray:5 3} .sm-m-parks{fill:var(--soft);stroke:var(--line);stroke-width:.5px}
.sm-m-bld{fill:var(--line);stroke:none;opacity:.75}
.sm-m-hl{stroke:var(--marker);stroke-width:5px;opacity:0;animation:smFade .9s ease 1s forwards}
.sm-m-ring{stroke:var(--marker);stroke-width:3px;opacity:0;animation:smFade .6s ease .4s forwards}
@keyframes smFade{to{opacity:.9}}
.sm-wslbl--vec{transform:translate(-50%,calc(-100% - 8px))}
@media(prefers-reduced-motion:reduce){.sm-m-hl,.sm-m-ring{animation:none;opacity:.9}}
@media(prefers-reduced-motion:reduce){.sm-wsline,.sm-wsring{animation:none;stroke-dashoffset:0} .sm-wstage,.sm-wsbox,.sm-wsbox--move{transition:none}}
/* admin: the stop fields and the walkthrough order in the capture form */
.sm-vchk{min-height:44px} .sm-vchk input{flex:0 0 auto;min-height:0;width:20px;height:20px;padding:0}
.sm-vstopf{display:flex;flex-direction:column;gap:6px;min-width:0} .sm-vstopf[hidden]{display:none}
.sm-vout textarea{flex:1;min-width:0;font:inherit;padding:8px 10px;border:1px solid var(--line);border-radius:var(--radius,6px);background:var(--paper);color:var(--ink);resize:vertical}
.sm-vwalk{margin:0;padding:0 0 0 22px;display:grid;gap:4px;font-size:14px;color:var(--ink)} .sm-vwalk:empty::after{content:"No stops yet.";color:var(--mute);margin-left:-22px}
.sm-vwalk li{overflow-wrap:anywhere} .sm-vwalk li div{display:flex;flex-wrap:wrap;gap:4px;margin-top:2px} .sm-vwalk button{min-height:44px;padding:2px 12px;font-size:13px}
</style>"""


SCRIPT = """<script data-feature="model">
(function siteModel() {
  const SM = %(data)s;  /* model buffers (base64 numbers) and building labels; rendered with textContent only */
  const stageEl = document.getElementById("sm"), view = document.getElementById("smView"), canvas = document.getElementById("smCanvas"), card = document.getElementById("smCard"), lblBox = document.getElementById("smLabels"), fb = document.getElementById("smFallback");
  /* full screen: the card folds to a tab named after the chosen building; turning the model folds it */
  const smPanel = (card && EK.float) ? EK.float(card, { label: "Buildings and views" }) : null;
  if (!stageEl || !view || !canvas || !card) return;
  const $ = id => document.getElementById(id);
  const T = window.THREE;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim() || "#888888";
  const dark = () => document.documentElement.dataset.theme === "dark" || (matchMedia("(prefers-color-scheme: dark)").matches && document.documentElement.dataset.theme !== "light");
  const hasVoice = () => EK.hasKind && EK.hasKind("voice");
  const B = SM.buildings; let sel = null;
  /* the guided walk: W = the stops in order (SM.walk, from site.walkthrough), mode = "intro" | "walk" | "free", wi = the stop */
  const W = SM.walk || []; let mode = "free", wi = 0, walkDone = false;
  const lowCaption = () => { const w = document.getElementById("smWalk"); return !!w && !w.hidden && !w.classList.contains("ek-float--min"); };
  const mine = () => EK.reactions().filter(r => r.feature === "model");
  const voteOf = t => { const v = mine().filter(r => r.kind === "vote" && r.target === t && (r.value === "keep" || r.value === "move")).pop(); return v ? v.value : ""; };
  const byLabel = l => B.find(b => b.label === l) || null;

  /* ---- decode buffers ---- */
  function bytes(b64) { const s = atob(b64); const a = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i); return a; }
  function geom(m, flat) { if (!T) return null; const p = new Float32Array(bytes(m.pos).buffer); const ib = bytes(m.idx).buffer; const idx = m.idx_type === "u16" ? new Uint16Array(ib) : new Uint32Array(ib);
    let g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(p, 3)); g.setIndex(new T.BufferAttribute(idx, 1)); if (flat) g = g.toNonIndexed(); g.computeVertexNormals(); return g; }

  /* ---- three ---- */
  let shadowDirty = true, sunKey = "";
  let gl = null, renderer, scene, camera, sun, hemi, skyL, fill, group, bMeshes = [], gMeshes = [], treeGroup, shadowsOn = true;
  const pickHooks = [], renderHooks = [];  /* extension point: see EK.feature.model.onPick / onRender */
  function fallback(msg) { fb.hidden = false; $("smFallbackText").textContent = msg; canvas.hidden = true; $("smViewBox").hidden = true; $("smStand").disabled = true; $("smOverview").disabled = true; if ($("smViews")) $("smViews").hidden = true;
    /* no camera to travel with: the guided walk goes too, and the card (chips, votes, notes) comes back */
    if ($("smWalk")) $("smWalk").hidden = true; if ($("smWResume")) $("smWResume").hidden = true; stageEl.classList.remove("sm-walking"); }
  if (!T) fallback("The 3D model could not load here (no connection to the script library). You can still react to each building from the list.");
  else { try { renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true }); gl = renderer.getContext(); } catch (e) { fallback("3D needs WebGL, which this device has turned off. You can still react to each building from the list."); } }

  /* palette: a daylight sky over quiet, warm greys (dusk in the dark theme); the proposed buildings are the only strong
     colour. Colours are sRGB hex, converted to linear for the renderer (sRGB output, filmic tone mapping). A lit study
     model, not a photoreal render: no materials, glass, people or reflections. */
  const P = () => { const d = dark(); return { skyTop: d ? 0x141c28 : 0x7fa9d6, skyHor: d ? 0x4a4f5a : 0xdfe7ee, skyLow: d ? 0x22252b : 0xcfd2d0, ground: d ? 0x4a4f55 : 0xc4c2b9, water: d ? 0x2f475c : 0x8fb3cc, existing: d ? 0x626870 : 0xe2dfd6, edge: d ? 0xffffff : 0x2a2f36, edgeA: d ? 0.2 : 0.22, path: d ? 0xa0a7b1 : 0x6c737c, trunk: d ? 0x5e4d38 : 0x7a6248, crown: d ? 0x55795a : 0x7ea676, hemiSky: d ? 0x8ea0bd : 0xdce9f7, hemiGround: d ? 0x2c2a28 : 0xb9ae9e, hemiI: d ? 0.45 : 0.55, sunC: d ? 0xffe8d2 : 0xfff0da, sunK: d ? 0.55 : 1, skyI: d ? 0.18 : 0.28, fillI: d ? 0.35 : 0.55, exposure: d ? 0.9 : 0.86 }; };
  const lin = c => new T.Color(c).convertSRGBToLinear();
  const bbox = { min: [Infinity, Infinity, Infinity], max: [-Infinity, -Infinity, -Infinity] };
  const grow = bb => { for (let k = 0; k < 3; k++) { bbox.min[k] = Math.min(bbox.min[k], bb[k]); bbox.max[k] = Math.max(bbox.max[k], bb[k + 3]); } };
  SM.meshes.forEach(m => grow(m.bbox)); B.forEach(b => grow(b.bbox));
  if (!isFinite(bbox.min[0])) { bbox.min = [-50, 0, -50]; bbox.max = [50, 10, 50]; }
  const span = Math.max(bbox.max[0] - bbox.min[0], bbox.max[2] - bbox.min[2], 40);
  const centre = B.length ? [B.reduce((s, b) => s + b.center[0], 0) / B.length, B.reduce((s, b) => s + b.center[1], 0) / B.length, B.reduce((s, b) => s + b.center[2], 0) / B.length] : [(bbox.min[0] + bbox.max[0]) / 2, (bbox.min[1] + bbox.max[1]) / 2, (bbox.min[2] + bbox.max[2]) / 2];

  /* set views (SM.views, built from the brief's site.model_views[] or defaults). HOME is the overview; the chip that
     reset / double-click / Overview marks is the first "overview" view, else a first orbit view, else none */
  const V = SM.views || [], vchips = [...document.querySelectorAll("#smVList .sm-vchip")];
  const ADMIN = !!(EK.project && EK.project.portal === "admin");
  let homeI = V.findIndex(v => v.kind === "overview"); if (homeI < 0 && V[0] && V[0].kind === "orbit") homeI = 0;
  let vi = homeI, tween = null;
  const HOME = () => { const o = homeI >= 0 ? V[homeI].orbit : { th: -0.9, ph: 0.95, r: 1, pan: [0, 0] }; return { th: o.th, ph: o.ph, r: o.r, pan: o.pan.slice() }; };
  let orbit = HOME(), standing = null;
  function dispose(obj) { obj.traverse(o => { if (o.geometry) o.geometry.dispose(); if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => m.dispose()); }); }
  function build() { try { buildScene(); } catch (e) { console.error("[ek] model build", e); fallback("The 3D model could not be drawn on this device. You can still react to each building from the list."); gl = null; } }
  function buildScene() {
    if (!gl) return; const C = P(); if (group) { scene.remove(group); dispose(group); } group = new T.Group(); scene.add(group); bMeshes = []; gMeshes = []; shadowDirty = true;
    const lam = (color, extra) => new T.MeshStandardMaterial(Object.assign({ color: lin(color), roughness: 0.94, metalness: 0 }, extra || {}));
    /* sky: a gradient dome around the model (top, horizon, a hazy lower half), not lit, not fogged, not tone mapped */
    { const R = span * 5, g = new T.SphereGeometry(R, 32, 16), p = g.attributes.position, col = new Float32Array(p.count * 3), top = new T.Color(C.skyTop), hor = new T.Color(C.skyHor), low = new T.Color(C.skyLow), c = new T.Color();
      for (let i = 0; i < p.count; i++) { const t = p.getY(i) / R; if (t >= 0) c.copy(hor).lerp(top, Math.pow(t, 0.55)); else c.copy(hor).lerp(low, Math.min(1, -t * 5)); c.convertSRGBToLinear(); col[i * 3] = c.r; col[i * 3 + 1] = c.g; col[i * 3 + 2] = c.b; }
      g.setAttribute("color", new T.BufferAttribute(col, 3)); const dome = new T.Mesh(g, new T.MeshBasicMaterial({ vertexColors: true, side: T.BackSide, fog: false, toneMapped: false, depthWrite: false })); dome.position.set(centre[0], centre[1], centre[2]); dome.renderOrder = -1; group.add(dome); }
    scene.fog = new T.Fog(lin(C.skyHor), span * 2.5, span * 11);
    SM.meshes.forEach(m => { const g = geom(m, m.kind === "existing"); if (!g) return; const mat = m.kind === "water" ? lam(C.water, { transparent: true, opacity: 0.9, roughness: 0.25 }) : lam(m.kind === "existing" ? C.existing : C.ground); const mesh = new T.Mesh(g, mat); mesh.receiveShadow = true; mesh.castShadow = m.kind === "existing"; if (m.kind === "terrain") mesh.userData.ground = true; mesh.userData.kind = m.kind; gMeshes.push(mesh); group.add(mesh);
      if (m.kind === "existing") { const e = new T.LineSegments(new T.EdgesGeometry(g, 25), new T.LineBasicMaterial({ color: C.edge, transparent: true, opacity: C.edgeA })); group.add(e); } });
    B.forEach(b => { const g = geom(b, true); if (!g) return; const mesh = new T.Mesh(g, lam(parseInt(css("--plan").slice(1), 16) || 0x4c6fa3)); mesh.castShadow = mesh.receiveShadow = true; mesh.userData.b = b; group.add(mesh); bMeshes.push(mesh);
      const e = new T.LineSegments(new T.EdgesGeometry(g, 20), new T.LineBasicMaterial({ color: C.edge, transparent: true, opacity: C.edgeA })); group.add(e); });
    if (SM.curves.length) { const mat = new T.LineBasicMaterial({ color: C.path, transparent: true, opacity: 0.7 }); SM.curves.forEach(c => { const pts = c.map(p => new T.Vector3(p[0], p[1] + 0.15, p[2])); group.add(new T.Line(new T.BufferGeometry().setFromPoints(pts), mat)); }); }
    treeGroup = new T.Group(); group.add(treeGroup);
    if (SM.trees.length) { const n = SM.trees.length; const trunk = new T.InstancedMesh(new T.CylinderGeometry(0.16, 0.26, 1, 7), lam(C.trunk), n); const crown = new T.InstancedMesh(new T.SphereGeometry(1, 10, 8), lam(C.crown), n); const o = new T.Object3D();
      SM.trees.forEach((t, i) => { const [x, y, z, h, r] = t; const cr = Math.max(0.8, Math.min(r, h * 0.45)); const cz = Math.max(cr, h - cr); o.position.set(x, y + cz / 2, z); o.scale.set(1, cz, 1); o.rotation.set(0, 0, 0); o.updateMatrix(); trunk.setMatrixAt(i, o.matrix); o.position.set(x, y + cz, z); o.scale.set(cr, cr * 1.15, cr); o.updateMatrix(); crown.setMatrixAt(i, o.matrix); });
      trunk.castShadow = crown.castShadow = true; crown.receiveShadow = true; treeGroup.add(trunk); treeGroup.add(crown); }
    treeGroup.visible = $("smTrees").checked; scene.background = null; renderer.setClearColor(new T.Color(C.skyHor), 1); renderer.toneMappingExposure = C.exposure;
    if (hemi) { hemi.color = lin(C.hemiSky); hemi.groundColor = lin(C.hemiGround); hemi.intensity = C.hemiI; }
    if (skyL) { skyL.color = lin(C.hemiSky); skyL.intensity = shadowsOn ? C.skyI : 0; skyL.castShadow = shadowsOn; if (hemi && !shadowsOn) hemi.intensity = C.hemiI + C.skyI * 0.6; }
    colour(); render(); }
  function colour() { const mk = css("--marker"), pl = css("--plan"); bMeshes.forEach(m => { try { m.material.color.set(m.userData.b === sel ? mk : pl).convertSRGBToLinear(); } catch (e) {} }); }

  function render() { if (!gl) return; const w = view.clientWidth, h = view.clientHeight; if (!w || !h) return; if (canvas.width !== Math.round(w * renderer.getPixelRatio()) || canvas.height !== Math.round(h * renderer.getPixelRatio())) renderer.setSize(w, h, false); camera.aspect = w / h;
    /* on a phone the walk's caption covers the lower part of the model: while it is open the picture is shifted up by a
       fifth of the view so the thing the stop is about sits above the caption (labels and taps use the same projection) */
    if (mode !== "free" && w < 900 && lowCaption()) camera.setViewOffset(w, h, 0, Math.round(h * 0.2), w, h); else if (camera.view) camera.clearViewOffset();
    camera.updateProjectionMatrix();
    let s = camState();
    /* a set view eases from the last frame to the new state in 300 ms; tween.to null holds the old frame while the state changes.
       The guided walk travels slower (tween.dur) and along a path you can read: between two orbit views the camera swings
       round the model (the orbit itself is interpolated, the short way round); leaving eye level it rises over what is in between */
    if (tween) { const a = tween.from, b = tween.to || a, k = tween.to ? Math.min(1, (performance.now() - tween.t0) / (tween.dur || 300)) : 0, e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
      const L = (p, q) => p.map((x, i) => x + (q[i] - x) * e);
      if (tween.to && tween.oa && tween.ob) { const A = tween.oa, Bo = tween.ob; s = orbitCam({ th: A.th + tween.dth * e, ph: A.ph + (Bo.ph - A.ph) * e, r: A.r + (Bo.r - A.r) * e, pan: [A.pan[0] + (Bo.pan[0] - A.pan[0]) * e, A.pan[1] + (Bo.pan[1] - A.pan[1]) * e] }); }
      else { s = { pos: L(a.pos, b.pos), look: L(a.look, b.look), fov: (a.fov || 36) + ((b.fov || 36) - (a.fov || 36)) * e }; if (tween.lift) s.pos[1] += tween.lift * Math.sin(Math.PI * e); }
      if (tween.to && k >= 1) { const done = tween.done; tween = null; if (done) setTimeout(done, 0); }  /* done: the walk's next leg, or its arrival */ else if (tween.to && !tween.raf) tween.raf = requestAnimationFrame(() => { if (tween) tween.raf = 0; render(); }); }
    /* at eye level the lens is wider than for the model seen from outside, and wider again on an upright phone, where 36
       degrees would show a strip a few metres across */
    { const f = s.fov || 36; if (Math.abs(camera.fov - f) > 0.01) { camera.fov = f; camera.updateProjectionMatrix(); } }
    camera.position.set(s.pos[0], s.pos[1], s.pos[2]); camera.lookAt(s.look[0], s.look[1], s.look[2]);
    if (sun) { const key = $("smAz").value + "/" + $("smAlt").value + "/" + $("smTrees").checked; if (key !== sunKey) { sunKey = key; shadowDirty = true; }
      const az = +$("smAz").value * Math.PI / 180, alt = +$("smAlt").value * Math.PI / 180; const D = span * 2.2; const cx = centre[0], cz = centre[2]; sun.position.set(cx + D * Math.cos(alt) * Math.sin(az), centre[1] + D * Math.sin(alt), cz - D * Math.cos(alt) * Math.cos(az)); sun.target.position.set(cx, centre[1], cz); const C = P(), sa = Math.sin(alt);
      /* lower sun: weaker and warmer */
      sun.intensity = C.sunK * (0.5 + 1.15 * sa); sun.color.copy(new T.Color(0xffb070).lerp(new T.Color(C.sunC), Math.min(1, sa * 1.6))).convertSRGBToLinear();
      /* the fill comes from the side away from the sun, so a facade in shade still reads (no shadow of its own) */
      if (fill) { fill.position.set(cx - D * 0.8 * Math.sin(az), centre[1] + D * 0.55, cz + D * 0.8 * Math.cos(az)); fill.target.position.set(cx, centre[1], cz); fill.intensity = C.fillI; } }
    /* the shadow maps depend on the sun and the model, not on the camera: they are redrawn only when one of those
       changed (shadowDirty), so turning the model and the walk's travel cost one pass per frame, not three */
    if (shadowDirty) { renderer.shadowMap.needsUpdate = true; shadowDirty = false; }
    renderer.render(scene, camera); labels(); renderHooks.forEach(fn => { try { fn(); } catch (e) { console.error("[ek] model onRender", e); } }); }
  /* where the camera is and what it looks at, from the orbit or the standing state */
  function camState() { if (standing) return { fov: view.clientWidth < view.clientHeight ? 62 : 46, pos: standing.pos.slice(), look: [standing.pos[0] + Math.sin(standing.az) * 50, standing.pos[1] + (standing.dy != null ? standing.dy : -3), standing.pos[2] - Math.cos(standing.az) * 50] };
    return orbitCam(orbit); }
  function orbitCam(o) { const R = span * 1.1 * o.r, c = [centre[0] + o.pan[0], centre[1], centre[2] + o.pan[1]];
    return { pos: [c[0] + R * Math.sin(o.ph) * Math.cos(o.th), c[1] + R * Math.cos(o.ph), c[2] + R * Math.sin(o.ph) * Math.sin(o.th)], look: c }; }
  /* world point → pixels in the view; on = in front of the camera and inside the frame (the labels' own test) */
  function project(p) { if (!gl) return null; const v = Array.isArray(p) ? new T.Vector3(p[0], p[1], p[2]) : p.clone(); v.project(camera); return { x: (v.x + 1) / 2 * view.clientWidth, y: (1 - v.y) / 2 * view.clientHeight, on: v.z <= 1 && Math.abs(v.x) <= 1.05 && Math.abs(v.y) <= 1.05 }; }
  function labels() { lblBox.textContent = ""; if (!gl || !$("smLabelsOn").checked) return; const w = view.clientWidth, h = view.clientHeight; const v = new T.Vector3();
    B.forEach(b => { v.set(b.center[0], b.bbox[4] + 1.2, b.center[2]).project(camera); if (v.z > 1 || Math.abs(v.x) > 1.05 || Math.abs(v.y) > 1.05) return; const s = document.createElement("span"); s.className = "sm-lbl" + (b === sel ? " sel" : ""); s.style.left = ((v.x + 1) / 2 * w).toFixed(0) + "px"; s.style.top = ((1 - v.y) / 2 * h).toFixed(0) + "px"; const i = document.createElement("i"); s.appendChild(i); s.appendChild(document.createTextNode(b.label)); lblBox.appendChild(s); }); }

  if (gl) {
    /* the look, all inside three.js r128 (no post-processing, no extra file): sRGB output with filmic tone mapping,
       a sky/ground hemisphere light, a warm sun whose shadow edge is blurred (PCF with a radius), and a weak light
       from straight overhead with a very soft shadow, which darkens the ground under trees and overhangs the way an
       overcast sky does (the nearest thing to ambient shading without a second render pass) */
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio)); renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFShadowMap; renderer.shadowMap.autoUpdate = false;
    renderer.outputEncoding = T.sRGBEncoding; renderer.toneMapping = T.ACESFilmicToneMapping; renderer.toneMappingExposure = 1;
    scene = new T.Scene(); camera = new T.PerspectiveCamera(36, 1, 0.5, span * 12);
    hemi = new T.HemisphereLight(0xffffff, 0x9aa1ab, 0.6); scene.add(hemi);
    const frame = (l, size) => { const sc = l.shadow.camera; sc.left = sc.bottom = -span * 0.75; sc.right = sc.top = span * 0.75; sc.near = 1; sc.far = span * 6; l.shadow.mapSize.set(size, size); };
    sun = new T.DirectionalLight(0xfff0da, 1.4); sun.castShadow = true; frame(sun, 2048); sun.shadow.bias = -0.0008; sun.shadow.radius = 2.5; scene.add(sun); scene.add(sun.target);
    skyL = new T.DirectionalLight(0xdce9f7, 0.34); skyL.castShadow = true; frame(skyL, 1024); skyL.shadow.bias = -0.0015; skyL.shadow.radius = 7; skyL.position.set(centre[0] + span * 0.06, centre[1] + span * 2.2, centre[2] + span * 0.04); skyL.target.position.set(centre[0], centre[1], centre[2]); scene.add(skyL); scene.add(skyL.target);
    fill = new T.DirectionalLight(0xdce9f7, 0.24); scene.add(fill); scene.add(fill.target);
    build();
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", build);
    ["smAz", "smAlt"].forEach(id => $(id).addEventListener("input", () => { $("smAzV").textContent = $("smAz").value + "\\u00b0"; $("smAltV").textContent = $("smAlt").value + "\\u00b0"; render(); }));
    $("smShadows").addEventListener("change", () => { shadowsOn = renderer.shadowMap.enabled = $("smShadows").checked; build(); });
    $("smTrees").addEventListener("change", () => { treeGroup.visible = $("smTrees").checked; render(); });
    $("smLabelsOn").addEventListener("change", render);

    /* pointer: orbit, pan (right / shift / two fingers), pinch, tap to pick */
    let od = null; const ptrs = new Map(); let pinchD = 0;
    canvas.addEventListener("contextmenu", e => e.preventDefault());
    canvas.addEventListener("pointerdown", e => { try { canvas.setPointerCapture(e.pointerId); } catch (err) {} ptrs.set(e.pointerId, [e.clientX, e.clientY]); tween = null; od = { x: e.clientX, y: e.clientY, btn: e.button, shift: e.shiftKey, moved: 0 }; if (ptrs.size === 2) { const p = [...ptrs.values()]; pinchD = Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]); } canvas.focus({ preventScroll: true }); });
    canvas.addEventListener("pointermove", e => { if (!ptrs.has(e.pointerId)) return; ptrs.set(e.pointerId, [e.clientX, e.clientY]); if (!od) return;
      if (ptrs.size === 2) { const p = [...ptrs.values()]; const dd = Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]); if (pinchD) orbit.r = Math.max(0.15, Math.min(4, orbit.r * pinchD / dd)); pinchD = dd; const mid = [(p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2]; pan(mid[0] - od.x, mid[1] - od.y); od = { x: mid[0], y: mid[1], btn: 0, moved: 99 }; markView(-1); render(); return; }
      const dx = e.clientX - od.x, dy = e.clientY - od.y; od.moved += Math.abs(dx) + Math.abs(dy); if (od.moved >= 6) markView(-1);
      if (standing) { standing.az -= dx * 0.005; } else if (od.btn === 2 || od.shift || e.buttons === 4) pan(dx, dy); else { orbit.th -= dx * 0.008; orbit.ph = Math.max(0.12, Math.min(1.52, orbit.ph - dy * 0.006)); }
      od.x = e.clientX; od.y = e.clientY; render(); });
    function pan(dx, dy) { if (standing) return; const k = span * 0.0025 * orbit.r; orbit.pan[0] += -dx * k * Math.sin(orbit.th) + dy * k * Math.cos(orbit.th); orbit.pan[1] += dx * k * Math.cos(orbit.th) + dy * k * Math.sin(orbit.th); }
    const endPtr = e => { ptrs.delete(e.pointerId); if (od && od.moved < 6 && ptrs.size === 0 && od.btn === 0) pick(e); if (ptrs.size === 0) od = null; pinchD = 0; };
    canvas.addEventListener("pointerup", endPtr); canvas.addEventListener("pointercancel", endPtr);
    canvas.addEventListener("wheel", e => { if (document.activeElement !== canvas) return; e.preventDefault(); if (standing) return; tween = null; markView(-1); orbit.r = Math.max(0.15, Math.min(4, orbit.r * (1 + e.deltaY * 0.001))); render(); }, { passive: false });
    canvas.addEventListener("dblclick", () => overview());
    canvas.addEventListener("keydown", e => { const k = e.key; if (k === "ArrowLeft") orbit.th += .1; else if (k === "ArrowRight") orbit.th -= .1; else if (k === "ArrowUp") orbit.ph = Math.max(0.12, orbit.ph - .08); else if (k === "ArrowDown") orbit.ph = Math.min(1.52, orbit.ph + .08); else if (k === "+" || k === "=") orbit.r *= .9; else if (k === "-") orbit.r *= 1.1; else if (k === "0") { overview(); return; } else return; e.preventDefault(); tween = null; markView(-1); if (standing && (k === "ArrowLeft" || k === "ArrowRight")) standing.az += k === "ArrowLeft" ? -0.15 : 0.15; render(); });
    const ray = new T.Raycaster(), ndc = new T.Vector2();
    function pick(e) { if (mode !== "free") return;  /* on the guided walk a tap on the model picks nothing: the stop says what the reaction is about */
      const r = canvas.getBoundingClientRect(); ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, camera); const hit = ray.intersectObjects(bMeshes)[0];
      /* extensions see the first surface the ray meets (buildings, terrain, water, existing); one returning true has handled the tap */
      if (pickHooks.length) { const s = ray.intersectObjects(bMeshes.concat(gMeshes))[0]; const h = s ? { point: [s.point.x, s.point.y, s.point.z], distance: s.distance, building: s.object.userData.b || null, kind: s.object.userData.b ? "building" : (s.object.userData.kind || "terrain"), object: s.object } : null;
        for (const fn of pickHooks) { try { if (fn(h, ray, e)) return; } catch (err) { console.error("[ek] model onPick", err); } } }
      select(hit ? hit.object.userData.b : null); }
    window.addEventListener("resize", render);
    if ("ResizeObserver" in window) new ResizeObserver(render).observe(view);
  }

  /* ---- selection, votes, notes ---- */
  const chips = [...$("smChips").querySelectorAll(".sm-chip")];
  let prevSel = null;
  function select(b, keepView) { prevSel = sel; sel = b; chips.forEach(c => c.setAttribute("aria-pressed", String(!!b && c.dataset.b === b.label))); $("smSel").hidden = !b; $("smNone").hidden = !!b; colour();
    /* once a building is chosen the card is only about it: the about-text and the chips fold away (phones have 240 px of card) */
    $("smAbout").hidden = !!b; $("smChips").hidden = !!b; if (!b) card.scrollTop = 0;
    /* one way to react at a time: the augment row (pins) belongs to the overview, the votes to a chosen building */
    $("smSlot").hidden = !!b;
    if (smPanel) { smPanel.label(b ? b.label : "Buildings and views"); if (b && EK.isFull && EK.isFull()) smPanel.open(); }
    if (b) { $("smName").textContent = b.label; const v = b.view; $("smMeta").textContent = (v ? "The presentation gives this building a view of " + bearingWord(v.bearing) + (v.slide ? " (slide " + v.slide + ")" : "") + "." : "The presentation gives no view bearing for this building; Stand here looks south.") + " Drag the model to look at it from every side.";
      if (EK.current() === "model") EK.context("model", b.label, "\\u2014 does its spot work, and why?"); }
    else { if (EK.current() === "model") EK.context("model", "the model", "\\u2014 tap a building to react to it"); }
    renderMine(); if (gl) render(); }
  const bearingWord = d => { const w = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][Math.round(d / 45) % 8]; return w + " (" + Math.round(d) + "\\u00b0)"; };
  chips.forEach(c => c.addEventListener("click", () => { const b = byLabel(c.dataset.b); select(sel === b ? null : b); if (b && gl && !standing) flyTo(b); }));
  function flyTo(b) { tween = null; markView(-1); orbit.pan = [b.center[0] - centre[0], b.center[2] - centre[2]]; orbit.r = Math.max(0.2, Math.min(orbit.r, 0.45)); render(); }
  function overview() { tween = null; standing = null; orbit = HOME(); $("smBack").hidden = true; $("smStand").hidden = false; markView(homeI); render(); }
  $("smOverview").addEventListener("click", overview); $("smAll").addEventListener("click", () => { select(null); if (standing) overview(); });
  /* eye level: just outside the facade on the bearing side, 1.6 m above the building's floor, looking along the bearing */
  /* with no building: the model's centre, 1.6 m above the terrain there (ray straight down), else the lowest floor */
  function groundY(x, z) { const low = B.length ? Math.min.apply(null, B.map(b => b.bbox[1])) : bbox.min[1]; if (!gl) return low;
    const rc = new T.Raycaster(new T.Vector3(x, bbox.max[1] + 50, z), new T.Vector3(0, -1, 0)); const s = rc.intersectObjects(gMeshes.filter(m => m.userData.kind !== "existing"))[0]; return s ? s.point.y : low; }
  /* a trunk right in front of the eye fills the frame: slide sideways along the facade (0, +0.5, -0.5, ... ±3 m, nearest
     first) to the first point more than 1.5 m from every trunk; none free → the original point */
  const TREE_CLEAR = 1.5;
  function clearOfTrees(x, z, az) { const sx = Math.cos(az), sz = Math.sin(az); const free = (px, pz) => SM.trees.every(t => Math.hypot(t[0] - px, t[2] - pz) > TREE_CLEAR);
    for (let k = 0; k <= 6; k++) for (const s of k ? [1, -1] : [1]) { const o = s * k * 0.5, px = x + sx * o, pz = z + sz * o; if (free(px, pz)) return [px, pz]; }
    return [x, z]; }
  function standFor(b, deg) { if (!gl) return false; const d = deg != null ? ((deg % 360) + 360) % 360 : (b && b.view ? b.view.bearing : 180); const az = d * Math.PI / 180; const dx = Math.sin(az), dz = -Math.cos(az);
    if (b) { const half = Math.max(Math.abs(b.bbox[3] - b.bbox[0]), Math.abs(b.bbox[5] - b.bbox[2])) / 2; const out = half + 2.5; const p = clearOfTrees(b.center[0] + dx * out, b.center[2] + dz * out, az); standing = { pos: [p[0], b.bbox[1] + 1.6, p[1]], az, b }; }
    else standing = { pos: [centre[0], groundY(centre[0], centre[2]) + 1.6, centre[2]], az, b: null };
    markView(-1); $("smBack").hidden = false; $("smStand").hidden = true; render();
    EK.toast((b ? "Standing just outside " + b.label + ", 1.6 m above its floor" : "Standing in the middle of the site, at eye level") + ", looking " + bearingWord(d).split(" (")[0] + ". Drag to look around."); return true; }
  $("smStand").addEventListener("click", () => { if (sel) standFor(sel); });
  /* for links from other sections (a view in the story, say): switch to the model first; the stage sizes on ek:show,
     and one more frame after a short timeout catches a layout that settles late */
  function goModel(fn) { if (EK.current() !== "model") EK.show("model"); const r = fn(); setTimeout(() => { if (gl) render(); }, 80); return r; }
  const findB = l => l == null ? null : byLabel(String(l)) || B.find(b => b.label.toLowerCase() === String(l).trim().toLowerCase()) || null;
  $("smBack").addEventListener("click", overview);
  $("smSay").addEventListener("click", () => { if (!sel) return; EK.context("model", sel.label, "\\u2014 why does its spot work, or where should it go?"); EK.focusNote(); EK.toast(hasVoice() ? "Speak or type below" : "Type below"); });
  $("smSel").querySelectorAll(".sm-vote").forEach(btn => btn.addEventListener("click", () => { if (!sel) return; const t = sel.label, v = btn.dataset.v, had = voteOf(t); const old = mine().filter(r => r.kind === "vote" && r.target === t);
    if (had === v) { old.forEach(r => EK.remove(r.id)); EK.toast("Choice removed"); return; }
    const rec = EK.react({ feature: "model", target: t, kind: "vote", value: v }); if (!rec) { EK.toast("Could not save on this phone (storage full?)"); return; } old.forEach(r => EK.remove(r.id)); EK.toast(v === "keep" ? "The spot works \\u2014 saved on this phone" : "It should move \\u2014 saved on this phone"); }));
  function renderMine() { const box = $("smMem"), chip = $("smCount"); box.textContent = ""; if (!sel) { chip.hidden = true; return; } const t = sel.label; const v = voteOf(t); $("smSel").querySelectorAll(".sm-vote").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.v === v)));
    const notes = mine().filter(r => r.target === t && r.kind !== "vote");
    notes.forEach(r => { const d = document.createElement("div"); d.setAttribute("role", "listitem");
      if (r.kind === "voice" && r.value && typeof r.value.mime === "string" && /^audio\\/[\\w.+-]+$/.test(r.value.mime) && typeof r.value.base64 === "string" && /^[A-Za-z0-9+\\/=]+$/.test(r.value.base64)) { const a = document.createElement("audio"); a.controls = true; a.src = "data:" + r.value.mime + ";base64," + r.value.base64; d.appendChild(a); const s = document.createElement("small"); s.textContent = (r.value.seconds || "?") + " s, voice"; d.appendChild(s); }
      else if (r.kind === "voice") d.textContent = "Unsupported voice note"; else if (r.value && typeof r.value.text === "string") { d.textContent = r.value.text; const sp = document.createElement("small"); sp.textContent = r.value.via === "voice" ? " (spoken)" : ""; d.appendChild(sp); } else d.textContent = typeof r.value === "string" ? r.value : "Unsupported note"; box.appendChild(d); });
    chip.hidden = !notes.length; chip.textContent = notes.length + (notes.length === 1 ? " note" : " notes") + " on this device";
    chips.forEach(c => { const cv = voteOf(c.dataset.b); c.setAttribute("aria-label", c.dataset.b + (cv ? (cv === "keep" ? ", you said the spot works" : ", you said it should move") : "")); }); }
  EK.on("ek:reaction", renderMine);

  /* ---- set views: chips, steppers, roving arrow keys; admin capture ---- */
  const vList = $("smVList");
  function markView(i) { vchips.forEach((c, j) => c.setAttribute("aria-pressed", String(j === i))); if (i < 0) { if ($("smVText")) $("smVText").textContent = ""; return; }
    vi = i; if ($("smVText")) $("smVText").textContent = V[i].text || "";
    if (EK.current() === "model" && EK.legend) EK.legend(V[i].hidden ? "" : "view " + (V.slice(0, i + 1).filter(v => !v.hidden).length) + " / " + shownViews());
    const c = vchips[i]; if (c && vList && vList.scrollWidth > vList.clientWidth) { const cr = c.getBoundingClientRect(), lr = vList.getBoundingClientRect(); vList.scrollLeft += cr.left - lr.left - (lr.width - cr.width) / 2; } }
  const orbitCopy = () => ({ th: orbit.th, ph: orbit.ph, r: orbit.r, pan: orbit.pan.slice() });
  function goView(i, slow) { const v = V[i]; if (!v) return false;
    if (!gl) { if (v.building) select(byLabel(v.building)); markView(i); return false; }
    const oa = standing ? null : orbitCopy();
    tween = reduced ? null : { from: camState(), to: null, t0: 0, raf: 0, dur: 300 }; let ok = true;
    if (v.orbit) { standing = null; orbit = { th: v.orbit.th, ph: v.orbit.ph, r: v.orbit.r, pan: v.orbit.pan.slice() }; $("smBack").hidden = true; $("smStand").hidden = false; select(null); }
    else if (v.kind === "camera") { /* a free camera: heights are above the terrain under each point, or above a building's top (roof) */
      const top = v.roof && byLabel(v.roof) ? byLabel(v.roof).bbox[4] : null, y = p => (top != null ? top : groundY(p[0], p[1])) + p[2];
      const pos = [v.eye[0], y(v.eye), v.eye[1]], dx = v.look[0] - v.eye[0], dz = v.look[1] - v.eye[1], d = Math.max(0.01, Math.hypot(dx, dz));
      select(null); standing = { pos, az: Math.atan2(dx, -dz), dy: Math.max(-200, Math.min(200, (y(v.look) - pos[1]) * 50 / d)), b: null, cam: true }; $("smBack").hidden = false; $("smStand").hidden = true; }
    else { const b = v.building ? byLabel(v.building) : null; select(b); ok = v.kind === "stand" ? standFor(b) : standFor(b, v.bearing); }
    /* the settle timer lands the final frame even where requestAnimationFrame is paused (a background tab) */
    if (tween) { tween.to = camState();
      if (slow) { const a = tween.from.pos, b = tween.to.pos, dist = Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]); let dth = 0;
        if (oa && !standing) { const ob = orbitCopy(); dth = ob.th - oa.th; dth = Math.atan2(Math.sin(dth), Math.cos(dth)); tween.oa = oa; tween.ob = ob; tween.dth = dth; }
        else if (!oa && v.kind !== "camera") tween.lift = Math.min(span * 0.25, dist * 0.2);  /* between free cameras the flight is straight: along a street, or straight up */
        tween.dur = Math.round(Math.max(1200, Math.min(2800, 1100 + dist / span * 1000 + Math.abs(dth) * 350))); }
      tween.t0 = performance.now(); setTimeout(() => { if (tween) render(); }, tween.dur + 20); }
    markView(i);
    /* a stand view keeps the building's context (set by select); every other view is itself the thing to react to */
    if (v.kind !== "stand" && EK.current() === "model") EK.context("model", v.name, "\\u2014 what do you think of this view?");
    render(); return ok; }
  /* hidden views (the walk's own cameras) keep their index but are skipped by the row */
  const step = d => { const n = V.length; if (!n) return; let j = vi < 0 ? (d > 0 ? 0 : n - 1) : (vi + d + n) % n; for (let k = 0; k < n && V[j].hidden; k++) j = (j + d + n) % n; if (!V[j].hidden) goView(j); };
  const shownViews = () => V.filter(v => !v.hidden).length;
  const viewLegend = () => (vi >= 0 && V[vi] && !V[vi].hidden) ? "view " + V.slice(0, vi + 1).filter(v => !v.hidden).length + " / " + shownViews() : "";
  function wireChip(c, i) { c.addEventListener("click", () => goView(i)); c.addEventListener("focus", () => vchips.forEach((o, j) => o.tabIndex = j === i ? 0 : -1)); }
  vchips.forEach(wireChip);
  if (vList) vList.addEventListener("keydown", e => { const i = vchips.indexOf(document.activeElement); if (i < 0) return; const n = vchips.length;
    const j = e.key === "ArrowRight" || e.key === "ArrowDown" ? (i + 1) % n : e.key === "ArrowLeft" || e.key === "ArrowUp" ? (i - 1 + n) % n : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : -1;
    if (j < 0) return; e.preventDefault(); vchips[j].focus(); });
  if ($("smVPrev")) { $("smVPrev").addEventListener("click", () => step(-1)); $("smVNext").addEventListener("click", () => step(1)); }
  /* the row shows when there is something to step through, or always in the admin portal (to save a view);
     the steppers only with two views or more */
  function rowState() { const box = $("smViews"); if (!box || !gl) return; box.hidden = !(shownViews() > 1 || ADMIN); $("smVPrev").hidden = $("smVNext").hidden = shownViews() < 2;
    /* the row's overview chip does what the Overview button does: one of them, not both */
    $("smOverview").hidden = !box.hidden && homeI >= 0 && V[homeI].kind === "overview"; }
  rowState();
  /* admin only: capture the camera as a line for the brief, and add it to the row for this session; nothing is stored or sent */
  let shot = null;
  function captureState() { if (standing) { const o = { kind: "bearing", bearing_deg: +(((standing.az * 180 / Math.PI) % 360 + 360) % 360).toFixed(1) }; if (o.bearing_deg >= 360) o.bearing_deg = 0; if (standing.b) o.building = standing.b.label; return o; }
    const th = Math.atan2(Math.sin(orbit.th), Math.cos(orbit.th)); return { kind: "orbit", orbit: { th: +th.toFixed(4), ph: +orbit.ph.toFixed(4), r: +orbit.r.toFixed(4), pan: [+orbit.pan[0].toFixed(2), +orbit.pan[1].toFixed(2)] } }; }
  function addSessionView(o) { const v = { name: o.name, kind: o.kind }; if (o.orbit) v.orbit = { th: o.orbit.th, ph: o.orbit.ph, r: o.orbit.r, pan: o.orbit.pan.slice() }; if (o.building) v.building = o.building; if (o.bearing_deg != null) v.bearing = o.bearing_deg;
    let i = V.findIndex(x => x.name.toLowerCase() === v.name.toLowerCase() && x.session);
    if (i >= 0) { v.session = true; V[i] = v; vchips[i].textContent = v.name; }
    else { v.session = true; i = V.length; V.push(v); const c = document.createElement("button"); c.type = "button"; c.className = "sm-chip sm-vchip"; c.dataset.vi = String(i); c.tabIndex = -1; c.textContent = v.name; c.title = "Saved in this session only"; vList.appendChild(c); vchips.push(c); wireChip(c, i); }
    rowState(); markView(i); }
  if ($("smVSave") && ADMIN && gl) {
    $("smVSave").hidden = false;
    /* the form saves the camera as a view and, when ticked, as a stop of the guided walk with its title, text, question
       and the file name of a render; "editing" is the stop being changed (its view stays). Typed text is trimmed and
       capped here and checked again by the build; it reaches the page through textContent only */
    let editing = -1; const one = (id, cap) => ($(id).value || "").replace(/\\s+/g, " ").trim().slice(0, cap);
    const stopFields = s => { $("smVTitle").value = s ? s.title : ""; $("smVBody").value = s ? (s.text || "") : ""; $("smVQ").value = s ? (s.q || "") : ""; $("smVImg").value = s ? (s.image || "") : ""; };
    const openForm = () => { $("smVOut").hidden = false; $("smVLine").hidden = false; $("smVStopF").hidden = !$("smVStop").checked; $("smVName").readOnly = editing >= 0; $("smVStop").disabled = editing >= 0; $("smVMake").textContent = editing >= 0 ? "Save the stop" : "Save the view"; listSaved(); listWalk(); };
    $("smVSave").addEventListener("click", () => { shot = captureState(); editing = -1; $("smVStop").checked = true; $("smVName").value = vi >= 0 && V[vi] && vchips[vi] && vchips[vi].getAttribute("aria-pressed") === "true" ? V[vi].name : ""; stopFields(null); openForm(); $("smVName").focus(); });
    $("smVStop").addEventListener("change", () => { $("smVStopF").hidden = !$("smVStop").checked; });
    $("smVOut").addEventListener("submit", e => { e.preventDefault();
      const fields = () => ({ title: one("smVTitle", 60), text: one("smVBody", 280), q: one("smVQ", 140), image: one("smVImg", 200) });
      if (editing >= 0 && W[editing]) { const s = W[editing], f = fields(); s.title = f.title || s.view; s.text = f.text; if (f.q) s.q = f.q; else delete s.q;
        if (f.image !== (s.image || "")) { delete s.img; delete s.alt; if (f.image) s.image = f.image; else delete s.image; }
        editing = -1; openForm(); EK.toast("Stop changed: " + s.title); return; }
      if (!shot) return; const name = one("smVName", 40), asStop = $("smVStop").checked;
      if (!name) { EK.toast("Give the view a name first"); $("smVName").focus(); return; }
      const old = V.find(x => x.name.toLowerCase() === name.toLowerCase() && !x.session);
      if (old && !asStop) { EK.toast("The brief already has a view called that; pick another name"); $("smVName").focus(); return; }
      /* a name the brief already has, ticked as a stop: that existing view becomes the stop, its saved camera kept */
      if (!old) addSessionView(Object.assign({ name }, shot));
      if (asStop) { if (W.length >= %(max_stops)s) { EK.toast("The walkthrough holds at most %(max_stops)s stops; the view was saved without one"); }
        else { const f = fields(), vw = old || V.find(x => x.name.toLowerCase() === name.toLowerCase()), s = { view: vw.name, title: f.title || vw.name, text: f.text }; if (f.q) s.q = f.q; if (f.image) s.image = f.image; if (vw.building) s.building = vw.building; W.push(s); } }
      shot = null; stopFields(null); $("smVName").value = ""; openForm(); if (mode === "free") setMode("free");
      EK.toast((old ? "Added the view " + old.name : "Saved for this session: " + name) + (asStop && W.length ? " \\u00b7 stop " + W.length + " of the walkthrough" : "")); });
    $("smVClose").addEventListener("click", () => { $("smVOut").hidden = true; shot = null; editing = -1; $("smVSave").focus(); });
    /* the views file: every view in the row (the brief's, or the defaults, plus this session's) and the walkthrough stops in order */
    const fileText = () => JSON.stringify({ model_views: EK.feature.model.views().map(v => { delete v.session; return v; }), walkthrough: EK.feature.model.walkStops() }, null, 2) + "\\n";
    function listSaved() { const ul = $("smVSaved"); ul.textContent = ""; const ss = V.filter(v => v.session); $("smVSavedL").hidden = !ss.length; ss.forEach(v => { const li = document.createElement("li"); li.textContent = v.name; ul.appendChild(li); }); }
    /* the walkthrough order: one line per stop with Up, Down, Edit and Remove */
    function listWalk() { const ol = $("smVWalk"); ol.textContent = "";
      W.forEach((s, i) => { const li = document.createElement("li"); li.appendChild(document.createTextNode(s.title + (!s.view ? (s.map ? " (map)" : "") : s.title.toLowerCase() === s.view.toLowerCase() ? "" : " (view: " + s.view + ")") + (s.image && !s.img ? " \\u00b7 image after a rebuild" : ""))); const row = document.createElement("div");
        const btn = (txt, lab, fn, off) => { const b = document.createElement("button"); b.type = "button"; b.textContent = txt; b.setAttribute("aria-label", lab + ": " + s.title); b.disabled = !!off; b.addEventListener("click", fn); row.appendChild(b); };
        const move = d => () => { const j = i + d; if (j < 0 || j >= W.length) return; W.splice(j, 0, W.splice(i, 1)[0]); editing = -1; wi = 0; openForm(); };
        btn("Up", "Move up", move(-1), i === 0); btn("Down", "Move down", move(1), i === W.length - 1);
        btn("Edit", "Edit the stop", () => { editing = i; shot = null; $("smVStop").checked = true; $("smVName").value = s.view; stopFields(s); openForm(); $("smVTitle").focus(); });
        btn("Remove", "Remove the stop", () => { W.splice(i, 1); editing = -1; wi = 0; openForm(); if (mode === "free") setMode("free"); });
        li.appendChild(row); ol.appendChild(li); }); }
    function showText(t) { let ta = $("smVJsonOut"); if (!ta) { ta = document.createElement("textarea"); ta.id = "smVJsonOut"; ta.className = "sm-vjson"; ta.readOnly = true; ta.setAttribute("aria-label", "Views file text"); $("smVLine").appendChild(ta); } ta.value = t; ta.focus(); ta.select(); }
    $("smVDl").addEventListener("click", () => { const t = fileText(); try { const u = URL.createObjectURL(new Blob([t], { type: "application/json" })); const a = document.createElement("a"); a.href = u; a.download = "model-views.json"; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(u); a.remove(); }, 1000); EK.toast("Download started: model-views.json"); } catch (e) { showText(t); EK.toast("Could not download here; the text is below to copy"); } });
    $("smVCopy").addEventListener("click", () => { const t = fileText(); const done = () => EK.toast("Copied the views file text");
      const manual = () => { showText(t); try { if (document.execCommand("copy")) { done(); return; } } catch (e) {} EK.toast("Selected; copy it with your keyboard"); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, manual); else manual(); });
  }

  /* ---- guided walk: the default way into the section when the brief has site.walkthrough ---- */
  const walkEl = $("smWalk"), resumeBtn = $("smWResume");
  const walkFloat = (walkEl && EK.float) ? EK.float(walkEl, { label: "Guided walk", group: "model-walk" }) : null;
  const walkOn = () => !!(walkEl && gl && W.length);
  const stopView = s => V.findIndex(v => v.name.toLowerCase() === String(s.view).toLowerCase());
  /* what a reaction at a stop is about: its building when it has one, else the stop itself (its title) */
  const stopTarget = s => s.building || s.title;
  const stopHint = s => "\\u2014 " + (s.q || "what do you think of this?");
  function stopContext() { if (mode !== "walk" || EK.current() !== "model") return; const s = W[wi]; if (!s) return;
    EK.context("model", stopTarget(s), stopHint(s)); if (EK.legend) EK.legend("stop " + (wi + 1) + " / " + W.length); }
  function setMode(m) { mode = m; if (!walkEl) return; const on = m !== "free";
    stageEl.classList.toggle("sm-walking", on); walkEl.hidden = !on; $("smWIntro").hidden = m !== "intro"; $("smWStop").hidden = m !== "walk";
    resumeBtn.hidden = on || !walkOn(); resumeBtn.textContent = walkDone ? "Take the walkthrough again" : "\\u2039 Back to the walkthrough";
    if (m === "intro") { $("smWITitle").textContent = SM.walk_title || "Walk the site with the design team";
      $("smWIText").textContent = SM.walk_intro || (W.length + (W.length === 1 ? " stop" : " stops") + " the team chose, " + (W.length <= 6 ? "about a minute" : "a couple of minutes") + ". Leave to explore on your own whenever you like.");
      $("smWDraft").hidden = !(SM.walk_draft && ADMIN); if (walkFloat) walkFloat.label("Guided walk").open(); } }
  function showStop(i) { const s = W[i]; if (!s || !walkOn()) return false; wi = i; walkDone = false; setMode("walk");
    $("smWCount").textContent = "Stop " + (i + 1) + " of " + W.length; $("smWTitle").textContent = s.title; $("smWText").textContent = s.text || ""; $("smWSay").textContent = s.q || "Say what you think";
    /* the stop's render: a data: URI the build embedded, checked again here before it reaches src */
    const fig = $("smWFig"), img = $("smWImg"), ok = typeof s.img === "string" && /^data:image\\/(?:jpeg|png|webp);base64,[A-Za-z0-9+\\/=]+$/.test(s.img);
    fig.hidden = !ok || !!s.full; if (ok && !s.full) { img.src = s.img; img.alt = s.alt || ""; } else { img.removeAttribute("src"); img.alt = ""; } bigImage(false);
    $("smWBack").disabled = i === 0; $("smWNext").textContent = i === W.length - 1 ? "Finish" : "Next \\u203a";
    if (walkFloat) walkFloat.label("Stop " + (i + 1) + " of " + W.length + " \\u00b7 " + s.title).open();
    /* what covers the model at this stop: a map (the site circled on a drawing), or a render over the whole stage once the
       camera has arrived ("walking in"); between them the camera flies through the stop's via views to its own view */
    const seq = ++walkSeq, wasMap = stageKind === "map"; stageOff(wasMap);
    if (s.map && (s.mapv || okImg(s.mapimg))) { tween = null; standing = null; orbit = { th: Math.PI / 2, ph: 0.12, r: 2.4, pan: [0, 0] }; $("smBack").hidden = true; markView(-1); select(null); render(); mapOn(s); stopContext(); return true; }
    if (wasMap && gl) { tween = null; standing = null; orbit = { th: Math.PI / 2, ph: 0.12, r: 2.4, pan: [0, 0] }; render(); }  /* leaving the map: the model appears from straight above, north up, then the camera comes down */
    const arrive = () => { if (seq !== walkSeq || mode !== "walk") return; stopContext(); if (s.full && okImg(s.img)) fullOn(s); };
    const path = (s.via || []).map(n => V.findIndex(v => v.name.toLowerCase() === String(n).toLowerCase())).filter(k => k >= 0); const k = stopView(s); if (k >= 0) path.push(k);
    if (!path.length) { arrive(); return true; }
    if (reduced) { goView(path[path.length - 1], true); arrive(); return true; }
    const leg = j => { if (seq !== walkSeq || mode !== "walk") return; goView(path[j], true); stopContext(); const last = j === path.length - 1; if (tween) tween.done = () => last ? arrive() : leg(j + 1); else if (last) arrive(); else leg(j + 1); };
    leg(0);
    /* if the visitor takes hold of the model mid-flight the legs stop; the stop's render still comes up a moment later */
    setTimeout(arrive, path.length * 2900 + 400);
    stopContext(); return true; }
  /* ---- the stage layer: a map or a full render over the canvas ---- */
  let walkSeq = 0, stageKind = "", mapTimer = 0, mapState = null;
  const okImg = u => typeof u === "string" && /^data:image\\/(?:jpeg|png|webp);base64,[A-Za-z0-9+\\/=]+$/.test(u);
  const stageEl2 = $("smWStage"), sBox = $("smWSBox"), sImg = $("smWSImg"), sSvg = $("smWSvg"), sLbls = $("smWSLbls");
  function stageOff(zoom) { clearTimeout(mapTimer); if (!stageEl2 || !stageKind) { stageKind = ""; return; } const was = stageKind; stageKind = ""; mapState = null;
    if (reduced) { stageEl2.hidden = true; stageEl2.className = "sm-wstage"; return; }
    /* a map leaves by zooming into the site as it fades, so the 3D model appears where the circle was */
    stageEl2.classList.add(zoom && was === "map" ? "sm-wstage--zoom" : "sm-wstage--out"); setTimeout(() => { if (!stageKind) { stageEl2.hidden = true; stageEl2.className = "sm-wstage"; sSvg.textContent = ""; } }, zoom ? 220 : 320); }
  function stageShow(kind) { stageKind = kind; stageEl2.className = "sm-wstage sm-wstage--" + kind + (reduced ? "" : " sm-wstage--in"); stageEl2.hidden = false; if (!reduced) requestAnimationFrame(() => requestAnimationFrame(() => stageEl2.classList.remove("sm-wstage--in"))); }
  function fullOn(s) { if (!stageEl2) return; sSvg.textContent = ""; sLbls.textContent = ""; $("smWSCredit").textContent = ""; sBox.removeAttribute("style"); sImg.src = s.img; sImg.alt = s.alt || ""; stageShow("full"); }
  /* the map box: first the whole drawing (contain), then it closes in on the site (cover, the site a little above the middle) */
  function mapBox(cover) { const m = mapState; if (!m) return; const Wv = view.clientWidth, Hv = view.clientHeight, iw = m.iw || sImg.naturalWidth, ih = m.ih || sImg.naturalHeight; if (!iw || !ih) return;
    /* closed in: the smallest size at which the drawing covers the stage AND the site can sit at its place (the middle
       across; a little above the middle, higher on a phone where the caption is below), capped at four times the cover size */
    const u = Math.min(0.98, Math.max(0.02, m.site[0])), v0 = Math.min(0.98, Math.max(0.02, m.site[1])), ty = Wv < 900 ? 0.3 : 0.45, base = Math.max(Wv / iw, Hv / ih);
    /* a drawn map also closes in until the ring round the site is a twentieth of the stage across: neighbourhood scale */
    const rk = m.r && m.vec ? 0.055 * Math.min(Wv, Hv) / m.r : 0;
    const k = cover ? Math.min(base * (m.vec ? 10 : 4), Math.max(base, rk, 0.5 * Wv / (u * iw), 0.5 * Wv / ((1 - u) * iw), ty * Hv / (v0 * ih), (1 - ty) * Hv / ((1 - v0) * ih))) : Math.min(Wv / iw, Hv / ih), w = iw * k, h = ih * k;
    const cl = (v, lo, hi) => lo > hi ? (lo + hi) / 2 : Math.max(lo, Math.min(hi, v));
    const left = cover ? cl(Wv / 2 - m.site[0] * w, Wv - w, 0) : (Wv - w) / 2, top = cover ? cl(Hv * ty - m.site[1] * h, Hv - h, 0) : (Hv - h) * (Wv < 900 ? 0.3 : 0.5);
    sBox.style.width = w + "px"; sBox.style.height = h + "px"; sBox.style.left = left + "px"; sBox.style.top = top + "px"; sBox.style.transformOrigin = (m.site[0] * 100) + "% " + (m.site[1] * 100) + "%"; m.cover = cover; }
  /* a drawn map: the build's path strings (digits and M, L, Z only, checked again here) in the page's own colours */
  function mapVec(s) { const v = s.mapv, m = s.map, NS = "http://www.w3.org/2000/svg"; mapState = { site: [v.site[0] / v.w, v.site[1] / v.h], iw: v.w, ih: v.h, r: v.r, vec: true, cover: false };
    sImg.removeAttribute("src"); sImg.alt = ""; sSvg.setAttribute("viewBox", "0 0 " + v.w + " " + v.h); sSvg.setAttribute("role", "img"); sSvg.setAttribute("aria-label", m.alt || "A map of the area round the site"); sSvg.removeAttribute("aria-hidden"); sSvg.textContent = ""; sLbls.textContent = ""; $("smWSCredit").textContent = v.credit || "";
    ["parks", "water", "bld", "rail", "r3", "r2", "r1", "coast", "hl"].forEach(k => { const d = v.d && v.d[k]; if (typeof d !== "string" || !/^[MLZ0-9,\\-]+$/.test(d)) return; const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); p.setAttribute("class", "sm-m sm-m-" + k); sSvg.appendChild(p); });
    const c = document.createElementNS(NS, "circle"); c.setAttribute("cx", v.site[0]); c.setAttribute("cy", v.site[1]); c.setAttribute("r", v.r); c.setAttribute("class", "sm-m sm-m-ring"); sSvg.appendChild(c);
    const lbl = (text, x, y, cls) => { if (!text) return; const e = document.createElement("span"); e.className = "sm-wslbl " + cls; e.textContent = text; e.style.left = (x / v.w * 100) + "%"; e.style.top = (y / v.h * 100) + "%"; sLbls.appendChild(e); };
    if (v.hl_at) lbl(v.hl_label, v.hl_at[0], v.hl_at[1], "sm-wslbl--line"); lbl(m.site_label, v.site[0], v.site[1] - v.r, "sm-wslbl--site sm-wslbl--vec");
    sBox.classList.remove("sm-wsbox--move"); stageShow("map"); stageEl2.classList.add("sm-wstage--vec"); mapBox(false);
    clearTimeout(mapTimer); if (!reduced) mapTimer = setTimeout(() => { if (stageKind === "map") { sBox.classList.add("sm-wsbox--move"); mapBox(true); } }, 2200); }
  function mapOn(s) { if (!stageEl2) return; if (s.mapv) return mapVec(s); const m = s.map, NS = "http://www.w3.org/2000/svg"; mapState = { site: m.site, cover: false }; sSvg.setAttribute("aria-hidden", "true"); sSvg.removeAttribute("role"); sSvg.removeAttribute("aria-label");
    sImg.alt = m.alt || ""; $("smWSCredit").textContent = m.credit || ""; sSvg.textContent = ""; sLbls.textContent = "";
    const lbl = (text, u, v, cls) => { if (!text) return; const e = document.createElement("span"); e.className = "sm-wslbl " + cls; e.textContent = text; e.style.left = (u * 100) + "%"; e.style.top = (v * 100) + "%"; sLbls.appendChild(e); };
    const draw = () => { const iw = sImg.naturalWidth, ih = sImg.naturalHeight; if (!iw) return; sSvg.setAttribute("viewBox", "0 0 " + iw + " " + ih); sSvg.textContent = "";
      sSvg.style.setProperty("--lw", (iw * 0.006).toFixed(1) + "px"); sSvg.style.setProperty("--rw", (iw * 0.004).toFixed(1) + "px");
      m.lines.forEach(l => { const p = document.createElementNS(NS, "polyline"); p.setAttribute("points", l.points.map(q => (q[0] * iw).toFixed(1) + "," + (q[1] * ih).toFixed(1)).join(" ")); p.setAttribute("class", "sm-wsline"); p.setAttribute("pathLength", "1"); sSvg.appendChild(p); const a = l.points[Math.floor(l.points.length / 2)]; lbl(l.label, a[0], a[1], "sm-wslbl--line"); });
      const c = document.createElementNS(NS, "circle"); c.setAttribute("cx", (m.site[0] * iw).toFixed(1)); c.setAttribute("cy", (m.site[1] * ih).toFixed(1)); c.setAttribute("r", (m.radius * iw).toFixed(1)); c.setAttribute("class", "sm-wsring"); c.setAttribute("pathLength", "1"); sSvg.appendChild(c);
      lbl(m.site_label, m.site[0], m.site[1], "sm-wslbl--site"); mapBox(false);
      clearTimeout(mapTimer); if (!reduced) mapTimer = setTimeout(() => { if (stageKind === "map") { sBox.classList.add("sm-wsbox--move"); mapBox(true); } }, 2200); };
    sBox.classList.remove("sm-wsbox--move"); sImg.onload = draw; sImg.src = s.mapimg; stageShow("map"); if (sImg.complete && sImg.naturalWidth) draw(); }
  window.addEventListener("resize", () => { if (stageKind === "map" && mapState) mapBox(mapState.cover); });
  function bigImage(on) { walkEl.classList.toggle("sm-walk--big", !!on); $("smWFig").setAttribute("aria-pressed", String(!!on)); $("smWFig").setAttribute("aria-label", on ? "Make the image smaller" : "Make the image larger"); }
  /* leave the walk for the free viewer; quiet = no toast and no focus move (the tour, the API) */
  function walkFree(quiet, done) { walkSeq++; stageOff(false); if (done) { walkDone = true; wi = 0; } setMode("free"); select(sel, true); if (EK.legend && EK.current() === "model") EK.legend(viewLegend());
    if (quiet) return; if (smPanel && EK.isFull && EK.isFull()) smPanel.peek(6000);
    EK.toast(done ? "That was the last stop. The model is yours: drag to turn it." : "The model is yours: drag to turn it, tap a building to react."); if (!resumeBtn.hidden) resumeBtn.focus({ preventScroll: true }); }
  const walkStep = d => { const j = wi + d; if (j < 0) return; if (j >= W.length) { walkFree(false, true); return; } showStop(j); };
  if (walkEl) {
    $("smWStart").addEventListener("click", () => { showStop(0); $("smWNext").focus({ preventScroll: true }); });
    $("smWSkip").addEventListener("click", () => walkFree(false)); $("smWFree").addEventListener("click", () => walkFree(false));
    $("smWNext").addEventListener("click", () => walkStep(1)); $("smWBack").addEventListener("click", () => walkStep(-1));
    $("smWFig").addEventListener("click", () => bigImage(!walkEl.classList.contains("sm-walk--big")));
    $("smWSay").addEventListener("click", () => { const s = W[wi]; if (!s) return; EK.context("model", stopTarget(s), stopHint(s)); EK.focusNote(); EK.toast(hasVoice() ? "Speak or type below" : "Type below"); });
    resumeBtn.addEventListener("click", () => { if (walkDone || !W[wi]) { walkDone = false; wi = 0; } showStop(Math.min(wi, W.length - 1)); $("smWNext").focus({ preventScroll: true }); });
    /* arrow keys step through the stops while the caption has the focus (not inside a text field) */
    walkEl.addEventListener("keydown", e => { if (mode !== "walk" || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return; if (e.key === "ArrowRight") { e.preventDefault(); walkStep(1); } else if (e.key === "ArrowLeft") { e.preventDefault(); walkStep(-1); } });
    /* the bar folds the caption when it opens (the shell's rule); once the reaction is kept the caption comes back so Next is in reach */
    EK.on("ek:reaction", r => { if (!(r && mode === "walk" && EK.current() === "model" && walkFloat) || (EK.tourRunning && EK.tourRunning())) return; walkFloat.open();
      /* the bar hands the focus back to its own React button a moment after a note is added; on the walk the next thing
         to do is Next, so a keyboard user is put there instead (only when the focus did land on that button) */
      setTimeout(() => { const a = document.activeElement; if (mode === "walk" && a && a.id === "barOpen" && walkFloat.isOpen()) $("smWNext").focus({ preventScroll: true }); }, 800); });
    /* the shell's arrival peek folds an open float after four seconds; the walk's caption is the way in, so it stays */
    window.addEventListener("load", () => setTimeout(() => { if (mode !== "free" && walkFloat) walkFloat.open(); }, 0));
    /* folding or opening the caption changes where the picture sits on a phone: draw again */
    if ("MutationObserver" in window) new MutationObserver(() => { if (gl) render(); }).observe(walkEl, { attributes: true, attributeFilter: ["class", "hidden"] });
    if (walkOn()) { const s0 = W[0], k0 = stopView(s0); if (k0 >= 0 && V[k0].orbit) { const o = V[k0].orbit; orbit = { th: o.th, ph: o.ph, r: o.r, pan: o.pan.slice() }; }  /* the intro already looks at the first stop */
      setMode("intro"); }
  }

  /* ---- sizing: phones get a fixed-pixel view per show, desktop a side card ---- */
  let viewW = 0;
  function layoutView(force) { if (window.innerWidth >= 900 || (EK.isFull && EK.isFull())) view.style.height = ""; else if (force || window.innerWidth !== viewW) { viewW = window.innerWidth; const h = stageEl.clientHeight; view.style.height = Math.round(h * (h < 520 ? 0.5 : 0.56)) + "px"; } if (gl) render(); }
  EK.fitStage(stageEl, "model", { onResize: () => layoutView(false) });
  EK.on("ek:show", id => { if (id === "model") { layoutView(true); if (gl) render(); select(sel, true); if (smPanel && EK.isFull && EK.isFull()) smPanel.peek(6000);
    try { if (EK.legend && viewLegend()) EK.legend(viewLegend()); } catch (e) {}  /* the legend is cleared on every show */
    /* back on the walk: its caption is open again and the bar is about the stop, not the model */
    if (mode !== "free") { if (walkFloat) walkFloat.open(); stopContext(); } } });
  layoutView(true); if (EK.current() === "model") select(null);

  EK.feature = EK.feature || {}; EK.feature.model = { buildings: B, select: l => select(byLabel(l)), selected: () => sel, overview, fallback: !gl, render: () => render(), rebuild: () => build(), renderer: gl ? renderer : null, camera: gl ? camera : null, canvas, view,
    /* extension point (ek-model-pins): the scene survives rebuilds (only the model group is replaced), ground() is the
       current terrain / water / existing meshes, onPick(fn(hit|null, raycaster, event)) runs before the default select,
       onRender(fn) after every frame, project([x,y,z]) gives view pixels, bbox/span are the model's extent in metres */
    scene: gl ? scene : null, ground: () => gMeshes.slice(), onPick: fn => { if (typeof fn === "function") pickHooks.push(fn); }, onRender: fn => { if (typeof fn === "function") renderHooks.push(fn); }, project, bbox: { min: bbox.min.slice(), max: bbox.max.slice() }, span,
    /* stand(label): select that building and Stand here on its own bearing; standAt(deg, label?): stand at that building
       (or the model's centre) looking along deg from north. Both show the model section first; true when the camera moved */
    stand: l => goModel(() => { const b = findB(l); if (!b) return false; select(b); return standFor(b); }),
    standAt: (deg, l) => goModel(() => { const d = Number(deg); const b = findB(l); if (!isFinite(d) || (l != null && !b)) return false; select(b); return standFor(b, d); }),
    /* views(): the set views as the brief would write them (admin session-only ones carry session:true); goView(name): show the model and ease to that view (true when the camera moved) */
    views: () => V.map(v => { const o = { name: v.name, kind: v.kind }; if (v.session) o.session = true; if (v.kind === "orbit") o.orbit = { th: v.orbit.th, ph: v.orbit.ph, r: v.orbit.r, pan: v.orbit.pan.slice() }; if (v.building) o.building = v.building; if (v.bearing != null) o.bearing_deg = v.bearing; if (v.text) o.text = v.text;
      if (v.kind === "camera") { o.eye = v.eye.slice(); o.look = v.look.slice(); if (v.roof) { o.base = "roof"; o.building = v.roof; } } if (v.hidden) o.hidden = true; return o; }),
    goView: name => goModel(() => { const n = String(name == null ? "" : name).trim(); let i = V.findIndex(v => v.name === n); if (i < 0) i = V.findIndex(v => v.name.toLowerCase() === n.toLowerCase()); return i < 0 ? false : goView(i); }),
    /* the guided walk: walkStops() = the stops as the brief would write them (no image data); walkMode() = "intro" | "walk" | "free";
       walkGo(i) shows the model and goes to stop i (0-based; true when it is a stop and the walk can run); walkFree() leaves quietly */
    walkStops: () => W.map(s => { const o = { view: s.view, title: s.title }; if (s.text) o.text = s.text; if (s.q) o.question = s.q; if (s.image) o.image = s.image; if (s.alt) o.image_alt = s.alt; if (s.building) o.building = s.building;
      if (s.via) o.via = s.via.slice(); if (s.full) o.display = "full"; if (s.map) o.map = JSON.parse(JSON.stringify(s.map)); if (!o.view) delete o.view; return o; }),
    walkMode: () => mode, walkGo: i => goModel(() => showStop(Number(i))), walkFree: () => { if (mode !== "free") walkFree(true); } };

  /* ---- tour ---- */
  const first = B[0]; const tourFree = () => { if (mode !== "free") walkFree(true); };
  EK.registerTour([
    walkOn() ? { go: "model", do: () => { if (mode === "free") setMode("intro"); }, text: "The model opens on a guided walk: " + W.length + (W.length === 1 ? " stop" : " stops") + " the design team chose. Start the walkthrough, then Next and Back; Explore freely hands you the model." } : { text: "" },
    { go: "model", do: () => { tourFree(); overview(); }, text: (SM.simplified ? "The model: a simple massing of the site, with the sun where you put it." : "The model: the site as the design team has it today, with the sun where you put it.") + " Drag to turn it, pinch to zoom." },
    { go: "model", do: () => { tourFree(); if (first) { select(first); if (gl) flyTo(first); } }, undo: () => select(prevSel && prevSel !== first ? prevSel : null), text: first ? "Tap a building to pick it out. " + first.label + ": say whether its spot works, and why." : "No proposed buildings are in the model yet." },
    { go: "model", do: () => { tourFree(); if (first) { select(first); $("smStand").click(); } }, undo: () => overview(), text: first ? "Stand here puts you at its floor, looking out the way the presentation says it faces. Drag to look around." : "" }
  ].filter(s => s.text));
})();
</script>"""


def splice(doc: str, section: str, style: str, script: str) -> str:
    doc = re.sub(r'\n?<style data-feature="model">.*?</style>', "", doc, flags=re.S)
    doc = re.sub(r'\n?<script[^>]*data-feature="model"[^>]*>.*?</script>', "", doc, flags=re.S)
    sec_re = re.compile(r'<section data-feature="model"[^>]*>.*?</section>', re.S)
    if not sec_re.search(doc):
        raise SystemExit("no <section data-feature=\"model\"> slot in the output; is ek-site-model installed in the manifest and the shell built?")
    doc = sec_re.sub(lambda m: section, doc, count=1)
    for marker in ("<!-- ek:styles -->", "<!-- ek:scripts -->"):
        if marker not in doc:
            raise SystemExit(f"shell marker {marker} missing from the output")
    doc = doc.replace("<!-- ek:styles -->", "<!-- ek:styles -->\n" + style, 1)
    # three.js once per page, as one shared tag right after the scripts marker that no feature's cleanup removes;
    # every three.js feature's script goes after that tag, whatever order the skills were run in
    if THREE_TAG not in doc:
        doc = doc.replace("<!-- ek:scripts -->", "<!-- ek:scripts -->\n" + THREE_TAG, 1)
    doc = doc.replace(THREE_TAG, THREE_TAG + "\n" + script, 1)
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--brief", type=Path, default=Path("work/brief.json"))
    ap.add_argument("--model", default="model.json", help="viewer JSON from export_3dm.py, relative to --root")
    ap.add_argument("--out", type=Path, default=Path("output/index.html"))
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--views", default=None, help="a views file (model-views.json from the admin portal), relative to --root; "
                    "used in place of the brief's site.model_views (the brief's site.model_views_file does the same)")
    args = ap.parse_args(argv)
    for p in (args.brief, args.out):
        if not p.is_file():
            sys.exit(f"not a file: {p}")
    brief = json.loads(args.brief.read_text(encoding="utf-8-sig"))
    doc = args.out.read_text(encoding="utf-8")
    warnings: list[str] = []
    model = load_model(args.model, args.root, warnings)
    if model is None:
        for w in warnings:
            log(f"warning: {w}")
        sys.exit("no model to build from; run export_3dm.py first")
    data = model_data(model, brief, warnings)
    if not data["meshes"] and not data["buildings"]:
        sys.exit("the model has no drawable meshes")
    # views: --views, else the brief's site.model_views_file, else site.model_views, else the defaults
    override = None
    site = brief.get("site") if isinstance(brief.get("site"), dict) else {}
    walk_raw, walk_from = site.get("walkthrough"), "site.walkthrough"
    loaded = None
    if args.views is not None:
        vw: list[str] = []
        loaded = load_views_file(args.views, args.root, "--views file", vw)
        if loaded is None:
            for w in warnings + vw:
                log(f"warning: {w}")
            sys.exit("the --views file could not be used; nothing written")
    elif site.get("model_views_file") not in (None, ""):
        loaded = load_views_file(site["model_views_file"], args.root, "site.model_views_file", warnings)
        if loaded is None:
            warnings.append("site.model_views_file not used; falling back to site.model_views or the default views")
    if loaded is not None:
        override = loaded[0]
        if loaded[1] is not None:   # a views file that carries a walkthrough replaces the brief's
            walk_raw, walk_from = loaded[1], ("--views" if args.views is not None else "site.model_views_file")
    data["views"] = model_views(brief, data, warnings, override)
    data["walk"] = walkthrough(walk_raw, data["views"], data, args.root, warnings)
    data["walk_draft"] = site.get("walkthrough_draft") is True
    data["walk_title"] = capped(site.get("walkthrough_title"), 60, "site.walkthrough_title", warnings)
    data["walk_intro"] = capped(site.get("walkthrough_intro"), 200, "site.walkthrough_intro", warnings)
    data["simplified"] = isinstance(brief.get("model_about"), str) and bool(brief["model_about"].strip())   # the tour says so too
    views_from = "--views" if args.views is not None else ("site.model_views_file" if override is not None else
                  ("site.model_views" if isinstance((brief.get("site") or {}).get("model_views"), list) else "defaults"))
    new_doc = splice(doc, section_html(data, brief), STYLE, SCRIPT.replace("%(max_stops)s", str(MAX_STOPS)).replace("%(data)s", json_inline(data), 1))
    args.out.write_text(new_doc, encoding="utf-8", newline="\n")
    for w in warnings:
        log(f"warning: {w}")
    print(json.dumps({"out": str(args.out), "bytes": len(new_doc.encode("utf-8")), "meshes": [m["kind"] for m in data["meshes"]],
                      "buildings": [b["label"] for b in data["buildings"]], "with_view": sum(1 for b in data["buildings"] if b["view"]),
                      "views": [v["name"] for v in data["views"]], "views_from": views_from,
                      "walkthrough": [s["title"] for s in data["walk"]], "walkthrough_from": walk_from if data["walk"] else None,
                      "walkthrough_images": sum(1 for s in data["walk"] if s.get("img")),
                      "walkthrough_image_bytes": sum(len(s.get("img", "")) for s in data["walk"]),
                      "trees": len(data["trees"]), "curves": len(data["curves"]), "warnings": len(warnings)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
