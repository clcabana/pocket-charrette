# Style study: eight reference sites (2026-12-04)

The person picked eight sites, most of them built on cargo.site, as examples of the graphic style they want the
kit to be able to produce. This note records the conventions they share. It is a study of conventions only:
nothing here copies a site's layout, artwork, text or exact palette, and no font or image was downloaded.

## How it was done
One Playwright script (installed Edge, headless) opened each home page at 1280 × 800 and 390 × 844, saved the
first and second screen, and read facts from the page: the type styles weighted by how many characters use them,
background colours by painted area, image sizes and left edges, fixed elements that hold links, grid containers,
transitions, animations and hover rules. The screenshots were tiled into two contact sheets and looked at once.

Limits: home pages only; no clicking, so hover and page-to-page behaviour is read from the style rules, not seen.
On four sites (lailamajid, day01, simonemarcolin, p-o-s-t-c-o-d-e) the lazy-loaded images did not paint in the
headless capture, so image treatment there comes from the element geometry (size, position, crop), not from
looking at pictures. Typeface names are what the pages declare; all are commercial or hosted faces and none is used.

Sites: cuaik.com · simonemarcolin.com · p-o-s-t-c-o-d-e.com · lailamajid.net · 9030661.cargo.site ·
day01.gallery · dominiklang.ch · jeremyschipper.com

## The recurring moves

1. **A bare white ground, black type, nothing else.** Seven of eight paint pure white and set type in pure or
   85 % black. No cards, no shadows, no rounded corners, no borders, no tinted panels. (All but jeremyschipper,
   which uses a light grey ground.)

2. **One type size does almost everything.** Hierarchy comes from position, weight or colour, not from a scale.
   Two directions:
   - *Small and quiet*: 8 to 12 px for body, navigation and captions alike (day01 8 / 11.5 px; lailamajid 11.5 px;
     9030661 11.5 px; p-o-s-t-c-o-d-e 10.4 px; dominiklang 15 px). The page reads like a label on a gallery wall.
   - *Large and plain*: one big size for running text, links and headings (jeremyschipper 28.8 px everywhere, a
     single 57.6 px title; simonemarcolin 19.6 px everywhere).

3. **Navigation is a few plain words pinned to the edges of the window.** No pills, no buttons, no bar, often no
   menu icon. Words at the corners (simonemarcolin: top-left, top-centre, bottom-centre, bottom-right; dominiklang:
   left, centre, right of the top edge), spread evenly across the top in tracked capitals (9030661), three words
   across the top (p-o-s-t-c-o-d-e), or stacked top-left over the image (cuaik: three heavy condensed words). On a
   phone the same words stack or stay in the corners; the navigation stays fixed while the page scrolls under it.

4. **The index is the content.** Lists, counters and small tables of facts stand where a designed "hero" would be:
   fractions as counters ("1/19", p-o-s-t-c-o-d-e), rows of "Client / Type / Area / Completion" in tiny columns
   (simonemarcolin), a list of names set bold above the text (day01), a CV as running prose with arrows
   (jeremyschipper).

5. **Images are left alone.** Natural aspect ratio, no crop, no radius, no filter, no overlay; a tiny caption under
   or beside. Either one full-bleed image that is the whole first screen with white words on it (cuaik), or a single
   column of images with a generous empty margin that holds the navigation (lailamajid: images start 256 px in;
   day01: text column left, images from 568 px). On a phone every image goes edge to edge (lailamajid, jeremyschipper).

6. **Colour is rare and then total.** When a colour appears it is one hot hue used two ways: as the colour of links
   and names, and as a full flat field behind a whole block (jeremyschipper: orange-red links, a salmon panel, a
   light grey ground). Nobody uses tints, gradients or a second accent.

7. **Type choices.** Neutral grotesks at regular weight (the Diatype, Monument Grotesk, Neue Haas / Helvetica Neue
   families: simonemarcolin, day01, jeremyschipper); a book serif at small size (lailamajid, dominiklang, day01's
   headings); wide-tracked small capitals for navigation (9030661, about 0.2 em); one heavy condensed sans in
   capitals for a three-word menu (cuaik, weight 900); an ultra-light weight (p-o-s-t-c-o-d-e, 200). Monospace
   companions are loaded on several sites for captions and data.

8. **Typographic ornaments instead of icons.** Arrows in running text (jeremyschipper: "→→→" between a label and
   its list, "→" before a link), a plain "+" as the menu or "more" mark (day01, cuaik), fractions as position marks.

9. **Almost no motion.** No scroll effects, no parallax, no animated entrances were detected. What exists is an
   opacity fade of 0.2 to 0.5 s (cuaik, dominiklang, jeremyschipper) and blend-mode rules that let fixed navigation
   invert over images (the Cargo 3 sites).

10. **Emptiness is the layout.** Three home pages are one screen with a handful of words on it (dominiklang,
    9030661, p-o-s-t-c-o-d-e). Items sit on a loose invisible grid with large gaps (p-o-s-t-c-o-d-e: counters on
    roughly six columns; simonemarcolin: fact rows on six columns of about 80 px).

## What this means for the kit
The current look (soft off-white or dark ground, light weights, a left rail of uppercase pills, cards with a soft
shadow, 6 px radii) is the opposite of moves 1, 3 and 5. Two presets cover the two directions in move 2:

- **`index`** (small and quiet): moves 1, 2a, 3, 4, 5, 8, 9, 10. Draws on dominiklang, 9030661, lailamajid,
  day01, simonemarcolin, p-o-s-t-c-o-d-e.
- **`poster`** (large and plain, one colour used totally): moves 2b, 3 (cuaik's stacked words), 5 (the full-bleed
  first image with words on it), 6, 8. Draws on jeremyschipper and cuaik.

What the kit cannot take from the references: text under 13 px (the accessibility floor and phones), links with no
visible target size (44 px targets stay), navigation that disappears, and pure reliance on colour for state.
