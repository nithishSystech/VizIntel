# VizIntel UI — design record

Built with the ultimate-ui skill (2026-12-16).

**Direction:** Futuristic (+ Aurora lending one dim light field behind the welcome stage only). The product is an AI research instrument shown to client executives: precise and trustworthy, with one memorable moment.
**Metaphor:** a release radar on a smoked-glass instrument panel.
**Signature:** the radar that sweeps while the Foundry agent researches, then drops one blip per cited source when the answer lands. It appears in the welcome hero (rings labelled with recent versions, one intro sweep), as the loader (sweeps only while a request is in flight) and in every answer header (blip count = source count). The favicon and brand mark are the same radar.

## Tokens
`src/tokens.css`: colour roles for light and dark (dark is the default; the theme toggle persists in `localStorage` under `vizintel-theme`), type scale, spacing, shape, motion. Contrast checked with `ultimate-ui/scripts/contrast.mjs`: 24 pairs, 0 failing.

- Accent: ion mint `#5cf2c0` (dark) / `#00795a` (light), only for live, active and primary elements.
- Status tags: GA → `--ok`, Beta/Preview/Workaround → `--warn`, Coming soon → `--info`, Open/Investigating → `--danger`.
- Type: IBM Plex Sans Variable for everything (headlines at weight 650 with slight negative tracking), IBM Plex Mono only for version numbers, timers and counts. Self-hosted through `@fontsource`. (Michroma was replaced on 2026-12-16 for a more professional, corporate read.)
- Shape: razor 3px surfaces with HUD corner ticks, 6px controls, one chamfered panel (the version launcher).

## Motion (crisp)
Durations 90/160/280/480/900ms, `--ease-out` for entrances, `--ease-in-out` for linework. Moves: welcome rise and stagger (once), radar rings draw in and one sweep passes (once), radar sweep loop only while the agent is working, blips drop in, turns rise in. Under `prefers-reduced-motion`, travel and the intro are removed and the working sweep becomes a slow opacity pulse.

## Layout
App shell: a left rail (brand, New research, the session's versions, agent status, theme toggle) and a stage (sticky session title bar, conversation feed, sticky question box). The welcome screen leads with an interactive demo: version launcher, recent releases and example questions, with the radar beside them. Under 860px the rail becomes a drawer (Escape closes it). Under 1100px the radar moves below the main action.

## Answer layout (structured brief)
The agent returns JSON (`brief` in the `/api/agent/chat` response): headline, 2-4 summary points, new features vs the previous version, known issues (with workaround and issue ID), security notes, one recommendation. The UI shows the headline, a checklist summary, an at-a-glance count strip (only when two or more sections have items), feature cards in two columns, issue and security rows with status tags, and a recommendation callout. Empty sections are hidden; sources fold into a "Sources (n)" toggle. Answers without a `brief` fall back to the formatted text view.
