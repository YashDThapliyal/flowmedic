# Approved UI mockups (visual reference for phase 13)

These three files are the approved visual direction for the FlowMedic UI. They are design-canvas
files (HTML with a small templating layer), not production code: read them as the reference for
layout, spacing, type, color, copy tone and Pip's construction, then build the real React app to
match them as closely as practical.

- `Main.dc.html`: the case view, mid-verification. Header, Pip status row (verb + object + purpose),
  timeline on the left (real event order, including a rejected hypothesis), Waveform tab in the
  center (lanes, divergence cursor, expected vs observed, driver line below), diagnosis + one-line
  diff + review gate on the right, with "Approve → create branch" disabled until verification is
  green and a never-empty "Not verified" list.
- `PipStates.dc.html`: Pip's construction (SVG, viewBox 0 0 64 64) and the 8 states. The face is
  one constant gentle smile in every state; only pins, eyes, the scan line, thinking dots, the
  blue "needs you" badge, the orange escalation flag, and pin colors change.
- `Showcase.dc.html`: the launch-page hero and highlights strip.

Content in the mockups is sample data (the picorv32 bug, cycle numbers, costs, the calibration
line). Replace it with real run data; keep placeholders like [n] until real numbers exist.

Design tokens used: system font stack with Inter fallback; text #1D1D1F, secondary #6E6E73;
backgrounds #FFFFFF / #F5F5F7 / #FBFBFD; separators rgba(0,0,0,0.1); accent for text and buttons
#0066CC; Pip accent #0A84FF; success text #1A7F37; warning text #B25000; error text #A1231F with
tint #FDECEC; radii 6 (controls), 8-12 (cards), 20 (showcase tiles). Dark mode is not mocked:
derive it from the dark tokens in docs/phase-13-ui.md.
