# Legacy UI (pre-V3)

The screens replaced by the V3 redesign: the guided demo, System map, Showcase, Bins, the old
queue, case and results pages, and Pip. They are excluded from the TypeScript build and the bundle
(`tsconfig.json` excludes `src/legacy`). To bring one back, move it out of this folder, update its
imports to the V3 tokens in `src/styles.css`, and add a route in `src/main.tsx`.
