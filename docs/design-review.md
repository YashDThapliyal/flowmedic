# Design review (phase 13E/13F)

Screenshots: `docs/screenshots/<screen>-<light|dark>-<W>x<H>.png`.

Every screen and state was captured in light and dark at 1440x900 and 1280x800: 112 images, including running, review, loading and error states, the system map, bins, audit, the false-fix view and the open triage and consulted panels. Regenerate them with:

```
cd ui && node scripts/review-shots.mjs ../docs/screenshots --live
```

With `--live`, the script starts one gpt-6-luna run per theme and size (about $0.002 each, four in all) to capture the running and review states, then rejects each one. Loading and error states are produced by holding or failing the API with `page.route`.

Scores run 1-5 on the six 13E criteria:
- **H**: hierarchy (the most important thing is obvious in 3 seconds);
- **D**: density (calm, not cramped);
- **C**: consistency;
- **A**: alignment and spacing on the 4px grid;
- **Ct**: contrast;
- **G**: does not look like a generic admin template (5 = it does not).

All screens of 13A-13D are scored; the later screens (showcase, system map, bins, audit, false-fix view, open panels) in their own two passes below.

## Pass 1 (before fixes)

| Screen | H | D | C | A | Ct | G | Findings |
|---|---|---|---|---|---|---|---|
| Queue | 4 | 4 | 3 | 4 | 4 | 4 | Top bar "Agent avatar" is an unstyled native select, off-system |
| Case, replay | 4 | 4 | 4 | 4 | 4 | 4 | (see replay mid-run below) |
| Case, replay mid-run (demo 2) | 2 | 4 | 3 | 4 | 4 | 4 | Inspector shows the *final* diagnosis, fix and gate at event 2; status line says "fixed"; timeline says "No events yet" while the header says event 2 of 43 |
| Case, waveform | 2 | 4 | 4 | 4 | 4 | 5 | Title says "diverges at cycle 5700" but the window shows cycles 2302-2408 (the agent's last probe), so the cursor is off screen |
| Case, graph | 3 | 3 | 4 | 4 | 4 | 5 | Group label of the multiplier instance truncated to "u_c…" |
| Case, diff / log | 4 | 4 | 4 | 4 | 4 | 4 | Log picker is a native select (acceptable: a form control in content) |
| Case, live review | 4 | 3 | 4 | 4 | 4 | 4 | Cost meter read $0.000 / 0.0k tokens during the run: usage was only emitted at the end |
| Compare | 4 | 4 | 3 | 3 | 4 | 4 | Sections don't line up across the three columns, so side-by-side reading is hard |
| Results | 4 | 4 | 4 | 4 | 4 | 4 | Cost axis unlabeled; no hover detail on chart points |
| Explorer | 4 | 4 | 4 | 4 | 4 | 4 | axe: cell accessible names did not contain the visible text (fixed before pass 1 screenshots) |
| Demo steps | 4 | 4 | 4 | 4 | 4 | 4 | Step 2 inherits the replay mid-run issues |

### Fixes after pass 1
- **Replay follows the position.** The inspector (`replayView` in `pages/Case.tsx`) shows only what has happened up to the current event:
  - the diagnosis and fix appear when their events do;
  - the gate items read "known at the end of the replay";
  - the status line holds back the outcome until the last event;
  - the empty timeline reads "No steps yet: the run is setting up its working copy".
- **Waveform window.** The strip uses the probe window that covers the failing cycle. If no probe covers it, the window centers on the failure and keeps the probed signals, and the caption says which of the two it is.
- **Live cost meter.**
  - `node_start` and `tool_call` events now carry running usage totals;
  - `record_from_events` and the case header use the latest totals.
- **Top bar.** The avatar select is replaced by a "Focus mode" toggle button (`aria-pressed`) in the toolbar style.
- **Graph tab.** Group labels show the last instance segment, with the full path on hover.
- **Compare view.** The columns use a CSS subgrid, so What it saw, Diagnosis, Diff, Verification, Cost and Investigation line up across columns.
- **Results.**
  - each chart has a "cost per case (log scale)" axis label;
  - each point has a hover title (rate, interval, k/n, cost) and a 12px hit target.

## Pass 2 (after fixes)

| Screen | H | D | C | A | Ct | G | Notes |
|---|---|---|---|---|---|---|---|
| Queue | 4 | 4 | 4 | 4 | 4 | 4 | Toolbar is now search, theme, focus mode, all one style |
| Queue, empty | 4 | 5 | 4 | 4 | 4 | 4 | Pip only in the empty state |
| Case, replay | 4 | 4 | 4 | 4 | 4 | 4 | |
| Case, replay mid-run (demo 2) | 4 | 4 | 4 | 4 | 4 | 4 | "No diagnosis yet", gate pending |
| Case, waveform | 4 | 4 | 4 | 4 | 4 | 5 | Cursor at 5700 in view, failing lane marked |
| Case, graph | 4 | 4 | 4 | 4 | 4 | 5 | 18 signals, numbered path, root in red |
| Case, diff / log | 4 | 4 | 4 | 4 | 4 | 4 | |
| Case, live running / review | 4 | 4 | 4 | 4 | 4 | 4 | Meter shows real running totals ($0.002, 29.4k in, 79% cached). At 1280 the steer/pause/stop controls wrapped to a second row; narrowed (pass 3 below) |
| Compare | 4 | 4 | 4 | 4 | 4 | 4 | Rows aligned. The first subgrid version overflowed the agent column (implicit auto column); fixed with `grid-cols-1` |
| Results | 4 | 4 | 4 | 4 | 4 | 4 | Axis labels, hover detail |
| Explorer | 4 | 4 | 4 | 4 | 4 | 4 | Glyph + text per cell, never color alone |
| Demo steps 1-8 | 4 | 4 | 4 | 4 | 4 | 4 | Caption bar floats over content, never over the inspector actions at 1440 |

## Pass 3: phase-reviewer as a strict product designer

The reviewer scored the pass-2 screenshots lower than I had, with 13 blocking items. Its scores (1280x800):

| Screen | H | D | C | A | Ct | G |
|---|---|---|---|---|---|---|
| Queue | 3 | 4 | 3 | 3 | 4 | 3 |
| Queue, empty | 4 | 5 | 4 | 4 | 4 | 4 |
| Case, replay | 3 | 4 | 4 | 4 | 4 | 4 |
| Case, waveform | 3 | 4 | 4 | 4 | 4 | 5 |
| Case, graph | 2 | 3 | 3 | 2 | 3 | 3 |
| Case, diff | 2 | 4 | 4 | 4 | 4 | 4 |
| Case, log | 4 | 4 | 3 | 4 | 4 | 3 |
| Case, running | 3 | 4 | 4 | 4 | 4 | 4 |
| Case, review | 2 | 4 | 3 | 4 | 4 | 4 |
| Compare | 4 | 4 | 3 | 4 | 4 | 4 |
| Results | 3 | 4 | 3 | 4 | 4 | 4 |
| Explorer | 3 | 3 | 2 | 3 | 4 | 3 |
| Demo step 5 | 1 | 4 | 4 | 4 | 4 | 4 |

Blocking items and fixes:

1. **Approve was below the fold on the review screen.** The inspector now has a scrolling body and a pinned decision footer (Escalate, Reject, Approve and the reason line).
2. **The waveform contradicted its caption.**
   - Signal width now comes from the VCD (`probe_values` returns `widths`), so buses whose value is 0 or 1 are no longer drawn as wires.
   - A lane turns red only where the re-simulated value differs from the expected one.
   - The cycle is labeled on the cursor line.
   - Values are shown in hex on both sides.
   - When the bus value differs from the value the test compared, a note says so and explains why.
3. **The Diff tab opened on the license header.** It now opens at the first changed line of the first hunk.
4. **The graph had no readable story.**
   - Clock and reset nets and high-fanout hubs are excluded.
   - Only the shortest chain from a looked-at signal to the root cause is drawn, as one connected accent path; other edges are faint.
   - Each module group is laid out on its own, with unconnected signals packed in rows; groups are placed by their cross links.
   - Zoom has a floor of 0.7, so labels stay at least 8.4px; at 1280x800 the cone fits at about 1.0.
   - Nodes are wider, long names are cut from the left, the caption sits above the canvas, and the zoom buttons are app-styled.
5. **Demo step 5 could capture event 2.** The case view now resets its replay state when the query changes, not only the run. Step 5 has an explicit end position, and the caption bar sits bottom-left instead of over the inspector.
6. **The replay showed end-of-run information early.** The header meters follow the replay position: elapsed time comes from the last shown event, and cost shows "at the end of the replay" for older runs. The Source and Diff tabs use the replay-position view too.
7. **The color budget was exceeded.**
   - The NEW tag is neutral; only REGRESSED keeps a status color.
   - The compare links and breadcrumb are neutral.
   - The Results series use accent for the big model and neutral ink for the cheap model, with shape carrying the condition.
   - The disabled primary button is a neutral fill, and "Compute" is a neutral secondary button.
8. **Icon sizes were mixed.** Toolbar icons are 20px. The search glyph inside the search field stays 14px, the one documented exception.
9. **Native selects.** One `Select` control in `ui.tsx` (28px, app chevron) is used for the log picker and the model picker.
10. **Boxes inside boxes.**
    - "Not verified" is a plain section with an eyebrow heading and a bulleted list.
    - The explorer uses the queue's full-bleed table style.
11. **The explorer had no hierarchy.**
    - "Fixed" is a muted check with no label, so cause-only, false-fix, failed and escalation cells stand out.
    - Columns with no data for the selected tier are hidden.
    - The heading has a scroll margin.
    - Tier names read "End-to-end" and "CirFix".
12. **The diagnosis headline was cut off and showed raw markdown.**
    - The headline is the first sentence, or its first clause when the sentence is long; it is never truncated, and the rest goes into the body.
    - An `Inline` renderer turns backticks into mono spans and drops `**`, in the inspector and the timeline.
13. **The screenshot set was incomplete.** Running and review states now exist for every theme and size, and loading and error states were added (88 images).

Polish also done:
- **Queue:** the duplicate status column is removed, and the Owner column is hidden while no case has an owner.
- **Live controls:** hidden while the run waits for review; the steer placeholder is shortened.
- **Timeline:** subtitles are clamped to 3 lines; informational tool steps use a neutral check, and green is kept for checks that passed.
- **Empty states:** inside the case view they no longer repeat Pip.
- **Results:** the legend sits above the charts.
- **Waveform:** names are cut from the left.

## Pass 4 (final, the images in docs/screenshots/)

| Screen | H | D | C | A | Ct | G | Notes |
|---|---|---|---|---|---|---|---|
| Queue | 4 | 4 | 4 | 4 | 4 | 4 | One accent element at rest (the selected nav item) |
| Queue, empty / loading | 4 | 5 | 4 | 4 | 4 | 4 | Skeleton rows while loading; Pip only in the empty state |
| Case, error | 4 | 5 | 4 | 4 | 4 | 4 | Error state names the problem |
| Case, replay / source | 4 | 4 | 4 | 4 | 4 | 4 | Headline whole, inline code rendered |
| Case, waveform | 4 | 4 | 4 | 4 | 4 | 5 | Buses show values; cursor labeled; mismatch explained |
| Case, graph | 4 | 4 | 4 | 4 | 4 | 4 | Compact; one accent chain to the red root |
| Case, diff | 4 | 4 | 4 | 4 | 4 | 4 | Opens at the change |
| Case, log | 4 | 4 | 4 | 4 | 4 | 4 | App select |
| Case, running | 4 | 4 | 4 | 4 | 4 | 4 | Live meter with real totals |
| Case, review | 4 | 4 | 4 | 4 | 4 | 4 | Approve pinned and visible |
| Compare | 4 | 4 | 4 | 4 | 4 | 4 | Rows aligned, neutral links |
| Results | 4 | 4 | 4 | 4 | 4 | 4 | Legend above, axis labels, hover detail |
| Explorer | 4 | 4 | 4 | 4 | 4 | 4 | Exceptions stand out |
| Demo steps 1-7 | 4 | 4 | 4 | 4 | 4 | 4 | Step 5 at event 43 of 43 |

| Showcase (13C, added after pass 4) | 5 | 5 | 4 | 4 | 4 | 5 | Product-page type scale, real screenshots, footnoted numbers; no gradients or glows |

Demo step 8 now lands on the real `/showcase`.

## Side by side with the mockups (13F)

Compared: `docs/mockups/Main.dc.html` (rendered at 1440x900) against `case-waveform-light-1440x900.png`.

**Matches:**
- **Layout:** timeline on the left; Source/Diff/Waveform/Graph/Log tabs in the center; diagnosis, one-line diff and review gate on the right.
- **Status row:** Pip, a verb + object headline and meters.
- **Waveform:** lanes with a divergence cursor and the line "At cycle N: signal expected X, observed Y".
- **Inspector:** a never-empty "Not verified" box; Approve stays disabled until the gate is green.
- **Visual tokens:** type scale and neutrals.
- **Pip:** the SVG construction with a constant smile.

**Deliberate drift:**
- **Replay banner.** The app adds a replay banner and controls; the mockup shows a live run.
- **Header meters.** The header shows tokens in and out separately, so the cost per token can be read.
- **Driver code under the waveform.** The mockup shows the driving code below the strip. The app shows it on click instead ("Click a signal name to open the line that drives it"), which follows progressive disclosure (guardrail 2) and keeps one focal point.
- **Diagnosis.** The diagnosis title is the first sentence of the agent's root cause; the mockup's title is shorter. It is clamped to four lines.

## Open items
- **rv32_soc_bug_014 waveform value: resolved.** The testbench captures every output write and checks them at the end, so "at cycle 5700" is when the check ran. The wrong value was written at cycle 2496: MULHSU, decoded as MULHU, returned 0x2 for 0xfffffff9 × 3 instead of 0xffffffff. The server now finds that cycle by re-simulating backwards (`/api/runs/<id>/origin`, tested), and the waveform centers on it with a note that names both cycles.
- **Yosys cell delta.** In a replay paused mid-run, the "Yosys cell delta" button is still clickable. It computes against the final fix, which is harmless.
- **Remaining reviewer polish, not done:**
  - page gutters differ between the queue (24px), compare (32px) and results (72px);
  - selected states differ between nav and tabs (fill) and segmented controls (raised pill);
  - the case header stack is 187px tall;
  - the queue's signature bin cuts off at its generic prefix;
  - demo step 5's caption names the review gate, which is below the fold inside the inspector at 800px.

## Later screens: two passes (after the phase-13 review)

Pass 1 (`ui/scripts/review-shots.mjs`, scratchpad) found:
- **False-fix view:** it crashed the case page. The UI read a field the server no longer sent; a TypeScript type had kept the stale field, so the compiler missed it. Fixed, and the browser test now requires the panel instead of checking it only if present.
- **False-fix run header:** it said "Checks pass" with no scored outcome; it now carries a "scored: missed escalation" tag.
- **System map:** the agent-to-database edge crossed the MCP box (now routed through the gap); the boxes used purple and teal tints (now neutral, so the accent marks only activity); the caption was missing a space.
- **Audit:** case links were accent-colored (now neutral).

Pass 2 (the images in docs/screenshots/):

| Screen | H | D | C | A | Ct | G | Notes |
|---|---|---|---|---|---|---|---|
| Showcase | 5 | 5 | 4 | 4 | 4 | 5 | Every number computed and footnoted; one blink |
| System map | 4 | 5 | 4 | 4 | 4 | 4 | Accent only on the components in use |
| Bins | 4 | 4 | 4 | 4 | 4 | 4 | Distinguishing test first; purity columns no-wrap |
| Audit | 4 | 5 | 4 | 4 | 4 | 4 | Neutral links; scope stated plainly |
| Case, false fix | 4 | 4 | 4 | 4 | 4 | 4 | Hidden categories, never values |
| Case, panels open | 4 | 4 | 4 | 4 | 4 | 4 | Triage, comments, tools, suspect lines |
| Case, live review | 4 | 4 | 4 | 4 | 4 | 4 | Calibration now shown for live runs (84/90 on the normal tier) |
