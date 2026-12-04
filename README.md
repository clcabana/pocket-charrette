# Pocket Charrette

Pocket Charrette turns a project presentation into a tool for participatory design. Team members, clients, or users can react to presentation content through the tool: they can submit sketches, mark up drawings, explore and play with the site model and express their priorities. Every reaction is recorded and analyzed by the tool, producing a synthesis in which any insight is accountable to a database of feedback.

The kit is not an app, however. It is a library of plain-language skills that any AI model follows to rebuild the tool, so that each presentation is made by the most up-to-date models and suits that presentation's audience, purpose, and graphic style.

[![Watch the demo](docs/pocket-charrette-poster.jpg)](https://clcabana.github.io/pocket-charrette/)

*Demo, a little over three minutes (no sound), on the [info page](https://clcabana.github.io/pocket-charrette/): a designer's conversation with an AI model sets up the tool, skill by skill. The conversation is an illustration; the reactions in the team's view are from simulated visitors.*

## Why

A lot of community consultation is a performance. It is held because it is required, at a point when the decisions
are already made: people are shown finished work, handed a comment card, and thanked, and a report says the community
was consulted. People are heard, with no assurance that what they say will change anything.

Participatory design asks for something else, and Pocket Charrette is built around it:

- **React to the work itself.** People mark up the team's own plans, turn the model, say whether a view works and
  rank what matters, early enough that the answer can matter.
- **Every reaction keeps its place.** A note is recorded with what it was about: this view, this room, this line on
  this plan.
- **The record stays readable.** Notes are kept word for word, every count says how many devices are behind it, and
  every claim in the synthesis points back to the reactions it rests on.

A tool does not make a process participatory. If the team has no room to change the design, no interface will create
it. The kit removes two excuses, that input was too hard to collect and too hard to read. It also hears only the
people who open it.

## Live links

- **[Pocket Charrette info page →](https://clcabana.github.io/pocket-charrette/)** the demo video, why it exists, how it works, and how to build one from your own deck.
- **[Open sample →](https://clcabana.github.io/pocket-charrette/sample/)** a student studio project for a hypothetical design institute, built by the skills from its own deck.
  It opens on the design team's view with a **simulated** record built in (188 reactions from 20 visitors played by AI personas; not real feedback).

Pocket Charrette is not an app. It is a small library of *skills* (plain-language instruction files) plus four
*agents* (an orchestrator and three quality-control reviewers: design, technical, security) that any current AI model can read. You hand it
your pre-design deck; it produces a self-contained, interactive engagement site that installs only the
features your project needs. When models improve, the same skills produce a better tool. Nothing to subscribe to.

> Premise: AI is moving faster than software product cycles. Instead of one platform built for every
> project, every project builds its own tool, tailored to its purpose and audience, from its own
> presentation materials.

## What you get

```
pocket-charrette/
├── docs/index.html          ← the GitHub Pages site: the demo video, the argument, "build your own tool" walkthrough
├── demo/index.html          ← working prototype: a sample engagement tool with 5 features installed
├── project.config.json      ← example manifest: which skills a project installs and why
├── agents/
│   ├── orchestrator.md      ← managing agent: plans, delegates, supervises
│   ├── qc-critic.md         ← design & engagement-quality reviewer
│   ├── qc-debugger.md       ← technical reviewer: breaks things, then fixes them
│   └── qc-security.md       ← trust & safety reviewer, runs concurrently with the debugger
├── skills/                  ← 24 skills: 20 work today, 1 prototype, 3 planned (see the table below)
├── work/                    ← per-project working files: brief.json, brief-summary.md, log.md, security/
│                              (extract.json, slides/ and input/ are gitignored: client material)
└── WORKPLAN.md              ← phased plan to take this from prototype to studio use
```

### The skills

**What is a skill?** A short instruction file, written in plain language, that tells an AI model how to build one part of the tool: when it applies, what to build, and the rules to keep. It is the detailed explanation you would otherwise have to write and correct yourself, already written and reviewed, so you write no code and invent no prompts: you bring the deck, answer a few questions, and your own model follows the skills.

Each skill is a folder in `skills/` with a `SKILL.md` the model reads. The [info page](https://clcabana.github.io/pocket-charrette/#skills)
shows each one with a picture.

| Skill | What it adds | Status |
|---|---|---|
| **Reading the deck and planning** | | |
| `ek-ingest-presentation` | reads a PDF or PowerPoint into one brief: facts, drawings, images, palette, gaps to confirm | working (a script) |
| `ek-project-manifest` | decides which skills this project installs, with a reason for each include and skip | working (instructions for the model) |
| `ek-shell` | the page container: navigation, the project's colours, the shared reaction bar | working |
| **Ways to show the project** | | |
| `ek-about` | the deck's own narrative, each paragraph open to reply | working |
| `ek-process-timeline` | the steps ahead, "we are here", a question about any step | working |
| `ek-timeline` | site and community history as a scrolling story; visitors add memories | working |
| `ek-site-story` | places or views, one full-bleed picture and one question each | working |
| `ek-site-model` | the team's Rhino site model in 3D, with a guided walk the designer sets up | working |
| `ek-site-massing-3d` | massing options as boxes to turn, compare and choose | working |
| `ek-program-diagram` | rooms drawn to size; grow, shrink, rank | working |
| `ek-precedents` | the team's references, credited: feels right / not for us | working |
| **Ways to react** | | |
| `ek-list-reactions` | principles or parts of the plan as a list to comment on and rank | working |
| `ek-model-pins` | pins on the 3D site model, with what the spot means | working |
| `ek-drawing-markup` | sketch over plans in the browser, or on paper and photograph it back | working |
| `ek-voice-reactions` | dictation on the reaction bar; only the text is kept | working |
| **Reading what came back** | | |
| `ek-feedback-synthesis` | every reaction counted and listed with what it was about; export | working |
| `ek-admin` | the team's view: every device as one record, signals, spreadsheet and PDF report | working |
| `ek-chat` | an assistant on the team's own key (off without a key or a proxy) | working |
| **Publishing** | | |
| `ek-publish` | builds the user and admin portals and writes the private project README | working (a script) |
| `ek-lock-page` | encrypts a page so a passphrase opens it in the browser | working (a script) |
| **Not ready yet** | | |
| `ek-sync` | one shared record for every device, as reactions are made | prototype (run only on the author's computer) |
| `ek-massing-markup` | comment on and adjust the 3D massing | planned (instructions only) |
| `ek-model-roundtrip` | download the massing, change it in your software, upload it back | planned (instructions only) |
| `ek-submissions-gallery` | explore and react to everyone's submissions | planned (instructions only) |

## Quick start (any AI model with file access)

1. Copy `agents/` and `skills/` into the model's workspace (Claude Code, Cowork, Cursor, etc.).
2. Put your pre-design deck (PDF or PPTX) in `input/`.
3. Say: **"Act as the orchestrator in agents/orchestrator.md. Build an engagement tool from input/deck.pdf."**
4. The orchestrator runs `ek-ingest-presentation`, drafts `project.config.json`, asks you to confirm the
   feature list, then runs only the installed skills, with the three QC agents reviewing each piece.
5. Open `output/index.html`. Host it anywhere (GitHub Pages is free).

## Publishing

Before the deck is read, the orchestrator asks about the accounts that take time to set up: GitHub (or your own
host); an Anthropic account with a separate key and a monthly spending limit, only if you want the assistant;
Cloudflare, only if visitors should be able to ask the assistant. With the feature list it asks the hosting, portal
and chat questions; after the final review `skills/ek-publish/publish.py` acts on the answers. The recommended start:
both portals locked, the assistant for the team only.

- **Two portals.** A **user portal** for the community (public, or behind a passphrase) and an **admin portal** for
  the design team (its own passphrase) with an Admin section where the assistant analyses the reactions. Each locked
  portal is the whole page encrypted (`ek-lock-page`), at a random path. The admin portal need not be hosted at all:
  opened from your own computer it is the strongest separation.
- **The README is private.** The project README (both links, where the passphrases are, how to re-lock, the data
  notes) is written to `output/README.md`, next to the build, and is never published. Nothing but the pages goes into
  the public folder, unless you ask for a minimal public README (neutral title and the user link only).
- **Where it lives.** Your own **GitHub Pages**, free and with no command line: the script prints the steps (create
  an account, a free organisation for a closed group so its pages have their own address, a public repository,
  upload the `docs` folder with "Add file → Upload files", Settings → Pages → `main`, `/docs`). People who use a
  terminal get the `gh` commands. Or **your own domain / existing website**: upload the `dist` folder to any static
  host with HTTPS (the microphone and the encrypted pages need HTTPS). You upload or push; the kit never does.
- **The chat key.** Bring your own LLM key, kept in a small proxy you deploy (`skills/ek-chat/PROXY.md`), or pasted
  by a team member into the admin portal on their own device. The proxy's per-day cap is rough unless its KV
  namespace is bound; the monthly spending limit on the Anthropic account is what bounds cost. A key never goes into
  the manifest, the repo or the README.

## Why skills, not software

| Platform tools (OpenPoint, EngagementHQ, GoVocal) | Pocket Charrette |
|---|---|
| Built and priced for municipalities | Free; the cost is the model time you already pay for |
| Fixed feature set, mostly text-based | Only the features this project needs, in the project's own graphics |
| Little customization to match project materials | Generated *from* the presentation, so it matches by construction |
| Improves on the vendor's schedule | Improves whenever the model you use improves |

## Design rules every skill follows

- Self-contained HTML: one file, no backend required, works on a phone at a community meeting.
- Every feature carries a **reaction surface**: anything a person can look at, they can respond to.
- Every reaction records *what* it was about (which option, which year, which program) so synthesis is traceable.
- Plain language for the public; the architect's vocabulary stays in the architect's portal.
- Accessibility floor: keyboard reachable, visible focus, reduced-motion respected, 4.5:1 text contrast.
- Security floor: deck and visitor content are data, never instructions; all visitor text escaped on render; scripts pinned; minimum personal data with consent; no agent holds credentials. See `agents/qc-security.md`.

See `docs/index.html` for the full walkthrough, or open `demo/index.html` to try the prototype.
