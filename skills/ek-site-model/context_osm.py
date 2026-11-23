#!/usr/bin/env python3
"""
ek-site-model — make the drawn context map for the walk's map stop, from open data or from the designer's own file.

  # find it: OpenStreetMap through the Overpass service (ask the person first; see SKILL.md)
  python skills/ek-site-model/context_osm.py --bbox 49.255,-123.150,49.292,-123.075 \
         --site-streets "East 6th Avenue" "Quebec Street" --site-offset 26 30 --detail-radius 450 \
         --out projects/<p>/work/context/map.json
  # upload it: the designer's own GeoJSON (streets as LineStrings, footprints / parks / water as Polygons, WGS84)
  python skills/ek-site-model/context_osm.py --geojson work/context/site-context.geojson --site-lonlat -123.10 49.26 --out work/context/map.json

What is sent to Overpass: the bounding box and the kinds of thing asked for. Nothing about the project.
What comes back is OpenStreetMap data, (c) OpenStreetMap contributors, Open Database Licence: the page must
show that credit, and build.py puts it on the map from the file's "credit". The raw reply is kept next to --out
(osm-raw*.json) so a rebuild needs no second request; pass --offline to convert from it.

The output is a compact drawing, not a GIS file: polylines in whole metres from the box's north-west corner
(x east, y south), simplified, in layers (roads by class with names, coast, water, parks, rail, buildings near
the site), plus the site point. build.py draws it as SVG in the page's own colours. Data only; nothing is run.
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import sys
import urllib.request
from pathlib import Path

OVERPASS = "https://overpass-api.de/api/interpreter"
UA = "engage-kit-context/0.1 (static site builder)"
ROADS = {"motorway": 1, "trunk": 1, "primary": 1, "motorway_link": 1, "trunk_link": 1, "primary_link": 1,
         "secondary": 2, "tertiary": 2, "secondary_link": 2, "tertiary_link": 2,
         "residential": 3, "unclassified": 3, "living_street": 3, "pedestrian": 3}
CREDIT_OSM = "Map data © OpenStreetMap contributors"


def log(msg: str) -> None:
    print(f"[ek-site-model context] {msg}", file=sys.stderr)


def overpass(query: str, raw: Path, offline: bool) -> dict:
    if raw.is_file() and (offline or raw.stat().st_size > 0):
        if offline:
            return json.loads(raw.read_text(encoding="utf-8"))
    if offline:
        sys.exit(f"--offline, but {raw} is not there")
    req = urllib.request.Request(OVERPASS, data=("data=" + urllib.request.quote(query)).encode("ascii"),
                                 headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=180) as r:
        body = r.read()
    if len(body) > 60_000_000:
        sys.exit("the reply is over 60 MB; ask for a smaller box")
    data = json.loads(body.decode("utf-8"))
    raw.write_bytes(body)
    log(f"fetched {len(body) // 1024} KB, {len(data.get('elements', []))} elements -> {raw.name}")
    return data


def simplify(pts: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Douglas-Peucker, iterative."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        d2 = dx * dx + dy * dy
        worst, wi = 0.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            if d2 == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / d2))
                d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d > worst:
                worst, wi = d, i
        if worst > tol and wi > 0:
            keep[wi] = True
            stack += [(a, wi), (wi, b)]
    return [p for p, k in zip(pts, keep) if k]


class Frame:
    """Whole metres from the box's north-west corner: x east, y south."""

    def __init__(self, s: float, w: float, n: float, e: float):
        self.s, self.w, self.n, self.e = s, w, n, e
        self.kx = math.cos(math.radians((s + n) / 2)) * 111_320.0
        self.ky = 110_540.0
        self.width, self.height = (e - w) * self.kx, (n - s) * self.ky

    def xy(self, lon: float, lat: float) -> tuple[float, float]:
        return (lon - self.w) * self.kx, (self.n - lat) * self.ky

    def line(self, geom, tol: float, pad: float = 150.0) -> list[int] | None:
        pts = [self.xy(g["lon"], g["lat"]) for g in geom if isinstance(g, dict) and "lon" in g and "lat" in g]
        # ways run past the box; keep the stretch near it (whole way dropped when none of it is inside)
        if not any(-1 <= x <= self.width + 1 and -1 <= y <= self.height + 1 for x, y in pts):
            return None
        pts = [(max(-pad, min(self.width + pad, x)), max(-pad, min(self.height + pad, y))) for x, y in pts]
        pts = simplify(pts, tol)
        if len(pts) < 2:
            return None
        return [int(round(v)) for p in pts for v in p]


def from_osm(args) -> dict:
    s, w, n, e = args.bbox
    f = Frame(s, w, n, e)
    kinds = "|".join(ROADS)
    q = (f"[out:json][timeout:120][bbox:{s},{w},{n},{e}];("
         f'way["highway"~"^({kinds})$"];way["natural"="coastline"];way["natural"="water"];relation["natural"="water"];'
         f'way["leisure"="park"];relation["leisure"="park"];way["railway"="rail"];);out geom;')
    raw_dir = args.out.parent
    data = overpass(q, raw_dir / "osm-raw.json", args.offline)
    out = {"roads": [], "coast": [], "water": [], "parks": [], "rail": [], "buildings": []}
    named: dict[str, list[dict]] = {}
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        ways = [el] if el.get("type") == "way" else [m for m in el.get("members", []) if m.get("type") == "way" and m.get("role") in ("outer", "")]
        for wy in ways:
            geom = wy.get("geometry") or []
            if tags.get("highway") in ROADS and el.get("type") == "way":
                if tags.get("tunnel") in ("yes", "building_passage") and tags.get("highway") != "primary":
                    pass
                ln = f.line(geom, 2.0)
                if ln:
                    name = str(tags.get("name") or "")[:60]
                    out["roads"].append({"c": ROADS[tags["highway"]], "n": name, "p": ln})
                    if name:
                        named.setdefault(name.lower(), []).append(el)
            elif tags.get("natural") == "coastline":
                ln = f.line(geom, 4.0)
                if ln:
                    out["coast"].append(ln)
            elif tags.get("natural") == "water":
                ln = f.line(geom, 4.0)
                if ln and len(ln) >= 6:
                    out["water"].append(ln)
            elif tags.get("leisure") == "park":
                ln = f.line(geom, 4.0)
                if ln and len(ln) >= 6:
                    out["parks"].append(ln)
            elif tags.get("railway") == "rail":
                ln = f.line(geom, 3.0)
                if ln:
                    out["rail"].append(ln)
    # the site: a point given, or the crossing of two named streets (a shared node) plus an offset in metres
    site = None
    if args.site_lonlat:
        site = f.xy(args.site_lonlat[0], args.site_lonlat[1])
    elif args.site_streets:
        a, b = (named.get(x.lower(), []) for x in args.site_streets)
        if not a or not b:
            sys.exit(f"street not in the data: {args.site_streets[0] if not a else args.site_streets[1]!r}; names in the data look like {sorted(named)[:8]}")
        nodes_b = {nid: g for wy in b for nid, g in zip(wy.get("nodes", []), wy.get("geometry", []))}
        hit = next((g for wy in a for nid, g in zip(wy.get("nodes", []), wy.get("geometry", [])) if nid in nodes_b), None)
        if not hit:
            sys.exit(f"{args.site_streets[0]!r} and {args.site_streets[1]!r} do not cross in the data")
        x, y = f.xy(hit["lon"], hit["lat"])
        site = (x + args.site_offset[0], y - args.site_offset[1])
        log(f"crossing of {args.site_streets[0]} and {args.site_streets[1]} at {hit['lat']:.5f}, {hit['lon']:.5f}")
    if site and args.detail_radius > 0:
        r = args.detail_radius
        lat = n - site[1] / f.ky
        lon = w + site[0] / f.kx
        dlat, dlon = r / f.ky, r / f.kx
        q2 = f'[out:json][timeout:120][bbox:{lat - dlat},{lon - dlon},{lat + dlat},{lon + dlon}];(way["building"];);out geom;'
        d2 = overpass(q2, raw_dir / "osm-raw-buildings.json", args.offline)
        for el in d2.get("elements", []):
            ln = f.line(el.get("geometry") or [], 0.8, pad=0)
            if ln and len(ln) >= 6:
                out["buildings"].append(ln)
    return finish(out, f, site, CREDIT_OSM, "OpenStreetMap (Overpass), Open Database Licence")


def from_geojson(args) -> dict:
    gj = json.loads(args.geojson.read_text(encoding="utf-8-sig"))
    feats = gj.get("features") if isinstance(gj, dict) else None
    if not isinstance(feats, list):
        sys.exit("not a GeoJSON FeatureCollection")
    lons, lats = [], []

    def walk(c):
        if isinstance(c, list) and len(c) >= 2 and all(isinstance(v, (int, float)) for v in c[:2]):
            lons.append(c[0]); lats.append(c[1])
        elif isinstance(c, list):
            for v in c:
                walk(v)
    for ft in feats:
        walk((ft.get("geometry") or {}).get("coordinates"))
    if not lons or max(abs(v) for v in lons) > 180 or max(abs(v) for v in lats) > 90:
        sys.exit("coordinates are not longitude / latitude (WGS84); export the file in EPSG:4326")
    f = Frame(min(lats), min(lons), max(lats), max(lons))
    out = {"roads": [], "coast": [], "water": [], "parks": [], "rail": [], "buildings": []}
    for ft in feats:
        g, p = ft.get("geometry") or {}, ft.get("properties") or {}
        t, c = g.get("type"), g.get("coordinates")
        lines = [c] if t == "LineString" else c if t == "MultiLineString" else None
        rings = [c[0]] if t == "Polygon" and c else [poly[0] for poly in c if poly] if t == "MultiPolygon" else None
        kind = str(p.get("kind") or p.get("layer") or p.get("natural") or p.get("leisure") or ("building" if p.get("building") else "")).lower()
        for ln in lines or []:
            pts = f.line([{"lon": q[0], "lat": q[1]} for q in ln], 2.0)
            if pts:
                out["roads"].append({"c": int(p.get("class") or 3) if str(p.get("class") or "3") in "123" else 3, "n": str(p.get("name") or "")[:60], "p": pts})
        for rg in rings or []:
            pts = f.line([{"lon": q[0], "lat": q[1]} for q in rg], 1.0)
            if pts and len(pts) >= 6:
                out["water" if "water" in kind else "parks" if "park" in kind else "buildings"].append(pts)
    site = f.xy(args.site_lonlat[0], args.site_lonlat[1]) if args.site_lonlat else None
    return finish(out, f, site, args.credit or "", f"the designer's file {args.geojson.name}")


def finish(out: dict, f: Frame, site, credit: str, source: str) -> dict:
    doc = {"kind": "ek-context-map", "version": 1, "source": source, "credit": credit, "made": datetime.date.today().isoformat(),
           "bbox": [f.s, f.w, f.n, f.e], "size": [int(round(f.width)), int(round(f.height))], **out}
    if site:
        doc["site"] = [int(round(site[0])), int(round(site[1]))]
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bbox", type=lambda v: [float(x) for x in v.split(",")], help="south,west,north,east in degrees")
    ap.add_argument("--geojson", type=Path, help="the designer's own context instead of a fetch")
    ap.add_argument("--site-lonlat", type=float, nargs=2, metavar=("LON", "LAT"))
    ap.add_argument("--site-streets", nargs=2, metavar=("STREET", "CROSS_STREET"), help="place the site from where two named streets cross")
    ap.add_argument("--site-offset", type=float, nargs=2, default=[0, 0], metavar=("EAST_M", "NORTH_M"), help="from that crossing to the site")
    ap.add_argument("--detail-radius", type=float, default=0, help="metres round the site for building footprints (0 = none)")
    ap.add_argument("--credit", default=None, help="credit line for an uploaded file")
    ap.add_argument("--offline", action="store_true", help="convert from the raw reply kept next to --out; no request")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if bool(args.bbox) == bool(args.geojson):
        sys.exit("give --bbox (fetch) or --geojson (the designer's file), one of them")
    if args.bbox and (len(args.bbox) != 4 or not (args.bbox[0] < args.bbox[2] and args.bbox[1] < args.bbox[3]) or (args.bbox[2] - args.bbox[0]) > 0.2 or (args.bbox[3] - args.bbox[1]) > 0.3):
        sys.exit("--bbox is south,west,north,east, at most about 20 km across")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    doc = from_osm(args) if args.bbox else from_geojson(args)
    text = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({"out": str(args.out), "bytes": len(text.encode("utf-8")), "size_m": doc["size"], "site": doc.get("site"),
                      **{k: len(doc[k]) for k in ("roads", "coast", "water", "parks", "rail", "buildings")},
                      "named_roads": len({r["n"] for r in doc["roads"] if r["n"]}), "credit": doc["credit"]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
