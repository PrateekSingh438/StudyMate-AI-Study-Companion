# StudyMate — "The Marker & The Pen"

## Direction

StudyMate's one honest visual fact: when you click a citation, the backend renders your own
PDF page with the evidence swiped in **highlighter yellow** (PyMuPDF `add_highlight_annot`,
`backend/app/routers/documents.py`). The redesign promotes that to the identity. Two
instruments, two meanings:

- **The marker (`--mark`, #F9E04A / #F2D93B)** = evidence. Citations, the verified badge,
  ready states, focus rings. **Law: the marker is never the ink.** It only appears as a
  field *behind* dark text — like a real highlighter — so it can't collapse into
  "dark app with yellow accent."
- **The red pen (`--pen`, #C0392B / #F0796C)** = doubt. Unverified claims, failures,
  destructive actions, exam references. An examiner's margin voice, used rarely.
- **No color at all** = honesty. "Not found" and retrieved-but-uncited sources get a dashed
  hairline and muted ink — the system refuses to decorate what it can't prove.

Ground: cool exam-hall white `#F2F3F0` / graphite ink `#1B1D1A` (dark: `#161815` / `#EBEDE8`)
— deliberately the opposite temperature of the warm-cream "academic paper" cliché.
Surfaces are flat sheets with hairline rules; glass, aurora, gradients and glows are gone.

## Type

- **Schibsted Grotesk** — UI + display. Sharp editorial grotesk: newsroom/fact-check
  register, not startup register.
- **STIX Two Text** — answer prose (`.md`). Designed for scientific publishing to harmonize
  with math typesetting, so KaTeX formulas sit *in* the paragraph instead of on top of it.
- **IBM Plex Mono** — citation tags, page numbers, statuses, benchmark figures, the
  cold-start trace.

## Signature: the marker travels from claim to source

Inline `[S1]` chips are miniature highlighter swipes that draw themselves in as they arrive
in the stream (`.cite-chip`, transform-only scaleX with a hand-pulled skew). Clicking one
slides the drawer in with weight (`.drawer-slide`, 380ms `cubic-bezier(.32,.72,0,1)`) to the
same yellow sitting on the actual PDF page. When the verifier finishes after the stream, the
trust badge is revealed by the same marker pass (`.mark-swipe`). Everything else stays quiet:
message entrances are a 6px fade-rise, and the only "live" signal during streaming is the
answer's margin rule running yellow (`.rule-entry.streaming`), settling to gray when done.
All motion is transform/opacity, 150–380ms, `prefers-reduced-motion` respected.

## Per-screen

- **globals.css** — full token rewrite (light + dark), `.md` re-set in STIX with all colors
  via tokens (dark mode needs zero overrides), signature classes, marker-chisel streaming
  cursor, ink-outline + marker-halo keyboard focus.
- **layout.tsx** — Geist/Sora/aurora out; Schibsted/STIX/Plex Mono in.
- **ui.tsx** — primitives on tokens: ink primary button, marker accent (yellow field +
  ink text), pen danger; flat cards; marker focus rings; StatusBadge (ready = marker wash,
  failed = pen).
- **MessageBubble / MarkdownMessage** — bubbles replaced by ruled transcript entries;
  cite-chips inline; verification = mark-swipe / pen-note with plain-spoken copy
  ("Verified against your sources"); exam links styled as red-pen margin notes.
- **CitationDrawer** — weighty slide, solid surface, mono metadata labels, snippet under a
  marker-washed rule.
- **ServerWaking** — the cold start, told plainly in mono: "Waking the server — it sleeps
  when nobody's using it. Usually 10–60 s · 12 s", over a sweeping marker line. No stages
  and no progress bar, because nothing can report progress before the server answers.
  After 90 s it says the wake-up is slower than usual.
- **Dashboard / landing / benchmark / auth** — carried by the token layer (`--lp-*` remapped,
  `.glass` now flat, `.text-gradient` now renders as a highlight swipe under ink).
