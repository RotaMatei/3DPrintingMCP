# Decisions

- **Profiles are read from `.opc` files.** Release builds of OrcaSlicer 2.5 ship no profile JSON, only one binary
  `<vendor>.opc` per vendor, and no command exports them. `profiles.py` reads that format (cache version 2) as
  defined in `PresetCacheFormat.cpp` at tag v2.5.4, and refuses any other version instead of guessing.
- **OrcaSlicer runs with its own `--datadir`** inside the project's work folder, so the user's OrcaSlicer settings are never touched.
- **Statistics come from `--export-statistics`**, which splits grams into model, support, prime tower and flush.
  This makes OrcaSlicer 2.5.0 the minimum version.
- **Elicitation uses the SDK's `Resolve`/`Elicit` parameters.** They cover both protocol 2026-07-28 (the tool is run
  again with the answer) and older clients, and run before the tool body, so no side effect can come first.
- **On-request tools carry `_meta["anthropic/requiresUserInteraction"]`.** Plugins cannot ship permission rules, and
  Claude Code always prompts for tools with this mark, even in permissive modes.
- **OrcaSlicer itself refuses filaments whose nozzle temperature ranges do not overlap** (PLA with PETG, for example).
  `assign_materials` checks the same rule first, so the user hears about it before slicing.
- **Overhangs, bridges and islands are found layer by layer**, comparing each cross-section with the one below. One
  method covers all three and measures what the printer will meet, unlike a face angle test.
- **Images are drawn by casting one ray per pixel** with embree, which trimesh already uses. No GPU or window is needed.
- **Protrusions are regions with a volume**: what sticks out past a flat face (a foot, a stem). They let a user's word
  such as "feet" map to ids, and let assign_materials cut them off cleanly.
- **Self-intersections inside one shell are reported, not fixed.** Overlapping shells are merged. Rebuilding a single
  tangled shell needs remeshing, which would round off sharp edges.
