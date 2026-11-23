---
name: ek-site-model
description: Add the design team's own 3D site model to a Pocket Charrette tool — terrain, water, trees, existing and proposed buildings exported from a Rhino .3dm file — as a viewer with Massing Studio's interaction (orbit, pan, pinch, sun with shadows, floating labels, eye level at each building), where every proposed building is a reaction target. Use whenever the team has a Rhino site model, the user asks to "put the model in the tool", wants people to walk the site in 3D, stand at a building, or react to where things are placed; not for options drawn as boxes from a deck (that is ek-site-massing-3d).
---

# Site model

Two scripts. `export_3dm.py` turns a Rhino file into a compact viewer JSON with `rhino3dm` (no Rhino
needed): it uses the render meshes Rhino saved with the breps, bakes block instances to world
coordinates one mesh per building, reduces tree meshes to one record per tree, and samples curves to
polylines. `build.py` writes the viewer into the shell's `model` slot ("The model").

## Run it
```
python -m pip install -r skills/ek-site-model/requirements.txt   # rhino3dm, once
python skills/ek-site-model/export_3dm.py --in <site.3dm> --out work/model.json \
       --terrain "3D Site::Surface" --water "3D Site::Waterbody" --trees "3D Site::NEW" \
       --existing "3D Site::NEW" --buildings "Massings" --curves "3D Site::Site Features" \
       --label "Hermitage Single=Hermitage cabin" --label "Chaplain Residence=Chaplain's House"
python skills/ek-site-model/build.py --brief work/brief.json --model model.json --out output/index.html --root work
```
Layer names are the team's; pass the ones the file uses (`::` separates parents). Hidden layers and
hidden sub-layers inside blocks stay out. The exporter prints what it found (vertices per mesh, buildings
with labels, trees, curves) and warns about breps without render meshes. Keep the `.3dm` and the exported
JSON out of the public repo; the JSON is embedded into the built page.

Brief fields read by `build.py`: `site.views[]` = `{building, bearing_deg, source_slide}` from the deck's
views page; a building whose label matches gets "Stand here" looking that way and the bearing in its card.

`site.model_views[]` (optional, at most 8) = the set views in the card's "Views" row. Each entry is one of
```json
{"name": "Overview", "kind": "overview"}
{"name": "From the river", "kind": "orbit", "orbit": {"th": 1.25, "ph": 1.06, "r": 0.8, "pan": [0, 0]}}
{"name": "At the hall", "kind": "stand", "building": "Hall"}
{"name": "Hall door", "kind": "bearing", "bearing_deg": 250, "building": "Rooms wing"}
```
with an optional one-line `"text"` shown under the row. `th`/`ph` are the orbit angles in radians, `r` the zoom
(1 = the overview distance), `pan` metres east / south of the model's centre; `bearing` without `building` stands
at the model's centre. The build checks finite numbers, known building labels and names of at most 40
characters; a bad entry is warned and skipped, and entries past 8 are dropped. **When the field is present the
row is exactly that list**; when absent the build makes at most five defaults with no near-duplicates: Overview,
From the south, From above, then at most two "At <building>" views, one per building. Buildings with a
`site.views[]` bearing come first (in that order), as a bearing view named "At <building>" with the presentation's
bearing and slide in its text; then modelled buildings without one, as a stand view.

**A free camera** (for the walk's street-level, facade and roof stops) is a fifth view kind:
```json
{"name": "6th Avenue at the plaza", "kind": "camera", "eye": [52, 30, 9], "look": [2, -8, 5], "hidden": true}
{"name": "On the roof", "kind": "camera", "base": "roof", "building": "Hall", "eye": [-17, 4, 1.7], "look": [-17, -60, -2]}
```
`eye` and `look` are `[x east, z south, height]` in the model's own metres (the exporter's frame); the height is
above the terrain under that point, or with `"base": "roof"` above the top of the named building. Any view may
carry `"hidden": true`: the walk can use it but the Views row does not offer it. Up to 16 views in all. At eye
level (stand, bearing, camera) the lens is 46 degrees, 62 on an upright phone; from outside it stays 36. The
admin capture cannot save a free camera yet: they are written by hand from the site plan and checked in a
contact sheet.

`site.walkthrough[]` (optional, at most 12) = the guided walk: the stops in the order the designer wants them
seen. When it has at least one usable stop, the section opens on the walk instead of the free viewer.
```json
{"view": "From the plaza", "title": "The plaza side",
 "text": "The ground floor opens onto the plaza: paving, trees and places to sit.",
 "image": "views/plaza.jpg", "image_alt": "The plaza side: paving, trees and benches in front of the ground floor",
 "question": "Would you stop here, or walk through?", "building": "Hall"}
```
- `view` (required unless the stop has a `map`): the name of one of the model views above (case-insensitive). A stop is a saved view plus
  what to show there; the same view may be used by two stops.
- `title` (60 characters, default the view's name), `text` (280: one or two sentences), `question` (140,
  optional: it becomes the reaction prompt at the stop).
- `image` (optional): one of the team's renders, jpg / png / webp, a path relative to `--root` that resolves
  under it. It is re-encoded to a 960 px JPEG and embedded;
  `image_alt` (200) describes it, and the build warns when it is missing.
- `building` (optional): a model label. A reaction at the stop targets this building; without it, the view's
  own building (a stand or bearing view); without that, the stop's title.
- `via` (optional, at most 4 view names): views the camera passes through on the way to this stop, in order,
  for a flight along a street or an "elevator" straight up a facade before stepping onto the roof.
- `"display": "full"` (with `image`): once the camera has arrived the render covers the whole stage ("walking
  in"), embedded at 1500 px; the caption floats over it and carries no small image.
- `map` (optional; `view` may then be left out): a drawing shown over the whole stage with the site circled.
  `{"image": "walk/city-map.jpg", "site": [0.774, 0.653], "radius": 0.022, "site_label": "…", "alt": "…",
  "credit": "…", "lines": [{"label": "Main Street", "points": [[0.81, 0.44], [0.80, 0.90]]}]}`: positions are
  fractions of the image from its left and top; at most 4 lines of 2 to 12 points. The whole drawing shows
  first, the ring and the lines draw themselves, then the drawing closes in on the site; on Next it fades quickly
  and the model appears from straight above, north up, before the camera comes down (a longer fade or a zoom
  of the drawing was measured to stall the model's frames on a slow renderer). Under
  reduced motion the whole drawing stays and nothing animates.
- **A drawn map, in the page's own style** (preferred): `map` = `{"data": "context/map.json", "highlight":
  ["Main Street"], "radius_m": 90, "site_label": "…", "alt": "…"}`. `data` is a context file made by
  `context_osm.py` (below). The build checks it number by number and turns it into SVG path strings; the page
  draws streets (three weights), coast, water, parks, rail and the footprints near the site with the shell's
  tokens (`--ink`, `--plan`, `--line`, `--soft`, the ring and the highlighted streets in `--marker`), so the
  map follows the palette, the dark theme and any style preset, and reads as one drawing with the rest of the
  page. Streets are highlighted **by name** from the data (a name not in the data is warned, not guessed). The
  closed-in view stops when the ring is about a twentieth of the stage across (neighbourhood scale). The
  file's credit line is shown on the map. An image map is for a drawing the team wants shown as it is.
- All stop images together: at most 2.8 MB embedded.
- `site.walkthrough_title` (60) and `site.walkthrough_intro` (200) replace the start card's words;
  `site.walkthrough_draft: true` marks a sequence nobody has confirmed (the admin portal's start card says so).

A stop that is not an object, names an unknown view, or carries a field that is not text is warned and skipped
(or the field left out); an over-long string is cut and the cut is warned; an image that is missing, outside
`--root`, of another type or over the budget is left out with a warning and the stop stays. The build's JSON
line lists `walkthrough` (the titles), `walkthrough_from` and the embedded image bytes.

**Views file.** The admin portal's "Save this view" hands out `model-views.json`:
`{"model_views": [...], "walkthrough": [...]}`, every view in the row (the brief's views, or the defaults, plus
the session's new ones) and the walkthrough stops in order. A file that is a plain array (the format before the
walkthrough) is still read as views only. When the file has a `walkthrough` key it replaces `site.walkthrough`.
Nobody edits the brief to use it:
```
python skills/ek-site-model/build.py --brief work/brief.json --model model.json --out output/index.html --root work --views model-views.json
```
or set `site.model_views_file: "model-views.json"` in the brief (what `chain.py` builds pick up). Either path is
relative to `--root` and must resolve under it (absolute, drive, UNC and `..`-escaping paths are refused); the
file (at most 200 KB) is validated entry by entry exactly like `site.model_views` and `site.walkthrough`, and it
replaces those fields. Precedence: `--views`, then `site.model_views_file`, then `site.model_views`, then the defaults. A bad
`--views` file stops the build with nothing written; a bad `site.model_views_file` is warned and the build falls
back. The build's JSON line says `views_from`.

**A model that is not the working file.** `brief.model_about` (optional, plain text, 400 characters) replaces the card's
sentence "The design team's working model, as exported: …" when the model is something else, for example a simplified
massing made for the page; the tour then says "a simple massing of the site". Say what is in it and what is not. With
one proposed building the lede says "stand at the building", not "at each building".

## Site context: find it or upload it (`context_osm.py`)
The page should draw its own context so everything reads as one hand, not paste in a map from elsewhere. When a
walk opens on a map, or a project has no drawn surroundings, **offer the person both routes and let them pick**:
- **Find it.** "I can fetch the streets, water, parks and nearby building footprints from OpenStreetMap and
  draw the map in your page's style. I would send only a bounding box of coordinates (no address, no project
  name), save a few MB in the project's `work/context/`, and the map would carry the credit '© OpenStreetMap
  contributors', which its licence requires. Shall I?" **Fetch only after a yes.** Place the site from where two
  named streets cross (`--site-streets`, plus `--site-offset` east / north in metres) so the address never goes
  to a geocoding service.
  ```
  python skills/ek-site-model/context_osm.py --bbox <south,west,north,east> --site-streets "East 6th Avenue" "Quebec Street" \
         --site-offset 26 30 --detail-radius 450 --out projects/<p>/work/context/map.json
  ```
  The raw replies stay next to the output (`osm-raw*.json`); `--offline` converts again without a request.
  Other open sources (a city's open-data portal, a survey) go through the upload route once exported.
- **Upload it.** "If you already modelled or drew the context, give me that instead." A Rhino model goes through
  `export_3dm.py` as before (that is the 3D context). For the map, a GeoJSON in longitude / latitude: streets as
  LineStrings (`name`, optional `class` 1 to 3), footprints, parks and water as Polygons (`kind`):
  ```
  python skills/ek-site-model/context_osm.py --geojson work/context/site-context.geojson --site-lonlat <lon> <lat> --credit "<who made it>" --out work/context/map.json
  ```
Both write the same compact file (whole metres from the north-west corner, simplified polylines in layers, the
site point, a credit line). Keep it and the raw replies out of the public repo; the drawing is embedded in the
built page. The script uses the standard library only. Not built yet: 3D context (extruded footprints,
terrain) from open data; today the 3D surroundings come from the designer's own model.

## Interview before building (the orchestrator asks, one question at a time)
Visitors rarely find the places the designers care about in a free viewer, so the walk is the designer's to
craft. Before the first build with a walkthrough, and whenever the model or the renders change, ask the person
these, one at a time, and write the answers into `site.walkthrough` (and `site.model_views` for new views):
1. **The sequence.** "In what order should someone meet the site? Name the places, first to last." Offer the
   current views and the renders in `brief.places` as a starting list. Six stops or fewer reads in a minute.
2. **Which views are stops.** For each place: "Is one of the saved views right for it (name them), or do you
   want to set the camera yourself?" For a new camera, send them to the admin portal: Explore freely, turn the
   model, **Save this view**, tick "Make it a stop", and send back `model-views.json`.
3. **What shows at each stop.** For each stop: a title, one or two sentences in the team's own words, whether
   one of the renders belongs there (which file), and the one question they want answered at that spot. Ask
   whether reactions there are about a building (which one) or about the place itself.
4. **Read it back.** List the stops in order with their text and ask for a yes before building.
Until the person has answered, a sequence the orchestrator writes from the views and the render captions is a
**draft**: set `site.walkthrough_draft: true`, add a line to `to_confirm`, and say so in the handoff. Never
present a drafted text as the team's words.

## Markup it writes
```html
<section data-feature="model" data-title="The model" hidden>
  <h2>The site in 3D</h2>
  <p class="lede">Turn the model, move the sun, stand at each building and look out. Then say whether its spot works for you, and type why.</p>
  <div class="sm ek-stage">
    <div class="sm-view"> <canvas tabindex="0"> <div class="sm-labels"> <details class="sm-ovl sm-viewbox"> trees · labels · shadows · sun az/alt </details> <div class="sm-fallback" hidden>
      <div class="sm-walk" id="smWalk" hidden>   <!-- the walk's caption, an EK.float in group "model-walk" -->
        <div class="sm-wintro"> kicker · title · text · (admin: draft line) · [Start the walkthrough] [Explore freely] </div>
        <div class="sm-wstop" hidden> [image, tap to enlarge] · "Stop 2 of 5" · title · text · [‹ Back] [Next ›] · [the question, or Say what you think] [Explore freely] </div>
      </div>
      <button class="sm-wresume" hidden>‹ Back to the walkthrough</button>
    </div>
    <div class="sm-card">
      <div class="sm-views" id="smViews" hidden> kicker "Views" · [‹ Previous view] <div class="sm-vlist" role="toolbar"> one pill per view </div> [Next view ›] · text · [Save this view] (admin) · <form class="sm-vout"> name · [Save the view] · saved list · [Download views file] [Copy] </form> </div>
      <small>about</small> <div class="sm-chips">one chip per building</div>
      <div class="sm-sel" hidden> name · view bearing · [The spot works] [It should move] · [Say why] [Stand here] [Back to overview] · notes </div>
      <div class="sm-none"> [Overview] hint </div>   <!-- the Overview button hides while the Views row (whose overview chip does the same) shows -->
      <div class="sm-slot" data-slot="pins" id="smSlot"></div>   <!-- empty; ek-model-pins mounts here; hidden while a building is selected -->
    </div>
  </div>
</section>
```

## Behaviour
- **Guided walk** (when `site.walkthrough` has a stop and WebGL runs): the section opens on a start card over
  the model, already looking at the first stop: **Start the walkthrough** (primary) or **Explore freely**.
  On the walk one caption shows the stop's image, "Stop 2 of 5", title, text, **Back** / **Next** (the last
  stop says **Finish**), the stop's question as a button (else "Say what you think") and **Explore freely**.
  The caption is an `EK.float` (it folds to a tab named "Stop 2 of 5 · title", reopens at every stop and after
  a reaction is kept) and the legend reads "stop 2 / 5". On a phone it sits above the reaction button and the
  picture is shifted up a fifth of the view while it is open, so the subject stays above it; from 900 px it
  sits top-right where the card was. The free viewer's card is away while the walk runs, and a tap on the
  model picks nothing (dragging still looks around).
  - **Travel.** The camera takes 1.2 to 2.8 s per leg (longer for a longer move), eased: between two orbit
    views it swings round the model the short way; leaving an eye-level view it rises over what is between.
    Under reduced motion it is there at once.
  - **Reactions.** Arriving at a stop sets `EK.context('model', <target>, '— ' + question)`, where the target
    is the stop's building label when it has one, else the stop's title; the question button puts the cursor
    in the bar. The note is recorded as `{feature:'model', target:<that>, kind:'note'|…}` like any other.
  - **Leaving and returning.** Explore freely (or Finish) brings back the free viewer and its card, with a
    **Back to the walkthrough** pill (top-right on a phone, bottom-centre from 900 px) that returns to the
    stop that was left; after Finish it says "Take the walkthrough again" and starts at stop 1. The mode is
    kept while the visitor visits other sections. Focus moves to the pill on leaving and to Next on return.
  - **Keys.** Every control is a button in Tab order; with the focus in the caption, Left / Right arrows step
    between stops; Escape folds the caption (the shell's float rule).
  - Without WebGL or three.js the walk is not offered (there is no camera to move): the fallback message,
    chips, votes and notes work as before.
- **Look** (three.js r128 only, no post-processing, no new request): sRGB output with filmic (ACES) tone
  mapping, a gradient sky dome, a sky/ground hemisphere light, a warm sun whose colour and strength follow its
  height, a fill light from the side away from the sun, shadows with a blurred edge (PCF with a radius), a
  weak overhead light with a very soft shadow that darkens the ground under trees and overhangs (the stand-in
  for ambient shading), thin edges on buildings, light haze far out. Shadow maps are redrawn only when the sun
  or the model changes, not per frame. Dark theme: a dusk sky. **This is a lit study model, not a photoreal
  render**: no materials, glass, reflections, people or planting detail, and the page should never suggest
  otherwise. The sky dome is a backdrop, not site geometry.
- **Interaction** (from Massing Studio): drag orbits, right-drag / shift-drag / two fingers pan, pinch or
  scroll (canvas focused) zooms, double-click or `0` resets; arrows orbit, `+`/`-` zoom. Sun azimuth and
  altitude sliders move a shadow-casting light; shadows, trees and labels can be switched off. The palette is
  quiet warm greys under a daylight sky; the proposed buildings are the only strong colour
  (`--plan`, selected `--marker`); trees are a trunk and a crown drawn per record with instancing.
- **Labels** float over each proposed building and follow the camera.
- **Tap a building** (in the model or its chip) to select it: the card names it, quotes the view bearing the
  presentation gives it, and sets `EK.context('model', <label>, …)`. **The spot works / It should move**
  records `{feature:'model', target:<label>, kind:'vote', value:'keep'|'move'}` (one per building per
  device, tap again to remove; the new choice is stored before the old is removed). **Say why** puts the
  cursor in the shared bar (voice if registered). Notes and clips for the building list in the card.
- **Stand here** puts the camera 1.6 m above the building's floor, looking along its bearing (south when
  none is given); drag turns the head; **Back to overview** returns. A tree trunk right in front of the eye fills
  the frame, so in stand / bearing positioning the point just outside the facade is nudged sideways along the
  facade (0, then ±0.5 m steps up to ±3 m, nearest first) to the first point more than 1.5 m from every tree
  record's trunk (`[x, y, z, h, r]`, horizontal distance); when none qualifies the original point is kept.
- **Views row** (top of the card, in overview and with a building selected): one pill per set view. On a phone
  it is one horizontally scrolling row with 44 px Previous / Next buttons at its ends (they wrap around); from
  900 px it wraps and the steppers go. Tapping a view eases the camera there in about 300 ms (instant under
  reduced motion), marks it `aria-pressed` and, for overview / orbit / bearing views, sets
  `EK.context('model', <view name>, '— what do you think of this view?')`; a stand view selects its building and
  keeps that building's context. Arrow keys / Home / End move between pills. Dragging, zooming or a building
  chip clears the pressed view; reset / double-click / Overview marks the overview view. The row is hidden when
  there is one view or none in the user portal (nothing to step through). While the row shows and has an
  overview view, the card's separate Overview button is hidden (the row's first chip does the same); with no
  row (one view, or the fallback) the button stays.
- **Admin capture** (`PROJECT.portal === "admin"` only; in the card, so choose Explore freely first): "Save this
  view" freezes the current camera (the orbit, or the standing building and bearing) and opens an inline form:
  a name, and, ticked by default, **Make it a stop in the walkthrough** with its title, text, question and the
  file name of a render. **Save the view** adds the view to the row for this session and the stop to the end of
  the walk. A name the brief already uses is refused unless the stop box is ticked: then that existing view
  becomes the stop and its saved camera is kept. Under the form, **Walkthrough order** lists every stop with
  **Up**, **Down**, **Edit** (title, text, question, image; the view stays) and **Remove**; the walk in the
  same page uses the new order at once, so the designer can try it. An image typed here shows only after a
  rebuild with that file in the project folder. Under the list: **Download views file** (primary) downloads
  `model-views.json`, `{"model_views": [...], "walkthrough": [...]}` (every view in the row, `session` flags
  removed; the stops in order, no image data), and **Copy** (secondary) copies the same text, with "Send this file to whoever builds the tool, or ask the kit's assistant to add these views." The
  builder runs `build.py --views model-views.json` or sets `site.model_views_file` (above). The page writes
  nothing: new views last until a reload. The row always shows in the admin portal, even with one view, so a
  first view can be saved.
- Fallback: no three.js or no WebGL → a message, and the chips, votes and notes still work (the Views row hides).
- Tour: with a walkthrough, one step on the start card first; then three steps in the free viewer (turn; pick
  the first building; stand there).

## Extension point
`EK.feature.model` = `{buildings, select(label), selected(), overview, fallback, render(), rebuild(), renderer,
camera, canvas, view, stand(label), standAt(bearingDeg, label?), views(), goView(name)}` plus, for augments such as `ek-model-pins`:
- `scene` — the three.js scene (null in fallback). Rebuilds (theme, shadows) replace only the model's own group,
  so objects an augment adds to `scene` survive them.
- `ground()` — the current terrain, water and existing meshes (`userData.kind` = `terrain|water|existing`).
- `onPick(fn)` — `fn(hit, raycaster, event)` runs on every tap before the default building select. `hit` is the
  first surface the ray meets among buildings and ground, `{point:[x,y,z], distance, building|null, kind, object}`,
  or null. Returning `true` means handled (no building select). The default select still raycasts buildings only,
  so its behaviour is unchanged.
- `onRender(fn)` — runs after every frame (after the building labels), for an augment's own projected labels.
- `project([x,y,z])` — `{x, y, on}` in view pixels; `on` is the labels' own in-front-and-in-frame test.
- `bbox` `{min:[x,y,z], max:[x,y,z]}` and `span` — the model's extent in metres (copies).
- The card ends with an empty `<div class="sm-slot" data-slot="pins" id="smSlot">` for the augment's controls.
  It shows only in overview: selecting a building hides it (`hidden`), so one way to react is on screen at a time.
- `stand(label)` — selects that building (exact label, else case-insensitive) and runs Stand here (outside the
  facade on its bearing, south when none). `standAt(bearingDeg, label?)` — stands at the named building, or at the
  model's centre 1.6 m above the terrain when no label is given, looking along `bearingDeg` (degrees from north).
  Both call `EK.show('model')` first when another section is showing (the stage sizes on `ek:show`) and render
  again after 80 ms, so they work straight from a link in another section. Return `true` when the camera moved,
  `false` for an unknown label, a non-numeric bearing or the fallback (the section still shows).
- `views()` — the set views as the brief would write them (`{name, kind, orbit?|building?|bearing_deg?, text?}`;
  admin session-only views carry `session: true`). `goView(name)` — shows the model section first (as `stand`
  does) and moves to that view (exact name, else case-insensitive); `true` when the camera moved, `false` for an
  unknown name or the fallback.

- `walkStops()` — the stops as the brief would write them (no image data). `walkMode()` — `"intro"`, `"walk"`
  or `"free"`. `walkGo(i)` — shows the model section and goes to stop `i` (0-based); `true` when it is a stop
  and the walk can run. `walkFree()` — leaves the walk quietly (no toast, no focus move). While the mode is
  not `"free"`, `onPick` hooks do not run: an augment's taps wait for the free viewer.

## Rules
- A walkthrough's words are the design team's. A sequence written by the orchestrator is a draft
  (`site.walkthrough_draft: true`, a `to_confirm` line) until the person confirms it; run the interview above.
- The model is the team's working file as exported, and the card says so: what is not modelled is not in
  the tool, and the brief's `to_confirm` lists it. Never add geometry the file does not have.
- Labels are public words (`--label` maps block names to them); a definition placed more than once gets a
  position word (north / middle / south) rather than a number the deck may use differently.
- three.js r128 from cdnjs, pinned with SRI, loaded once per page even when `ek-site-massing-3d` is also
  installed. No other external request.
- Buffers are base64 numbers checked at build time (charset, index type, bbox); labels, bearings and notes
  are rendered with `textContent`. Caps: 12 buildings as targets, 3,000 trees, 400 curves, 6 MB model.
- Keep the page honest about size: the model is embedded; the build prints the byte count.
