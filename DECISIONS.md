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
- **Savings are measured against the default profile with the supports the part needs**, and also shown against the bare
  default. Most default profiles leave supports off, so the bare default can look cheap by printing in mid-air.
- **The overhang limit is one fixed value (60 degrees from vertical)**, not each vendor's support threshold. Vendors
  range from 20 to 40 degrees, and the optimizer may only lower a threshold down to the limit.
- **Changed print settings are recorded in the exported 3MF** (`different_settings_to_system`). OrcaSlicer's command line
  leaves that field empty, and the app could then fall back to the system preset when it opens the file.
- **Every slot gets its own colour, and multi-filament jobs use `--arrange 1`.** Two slots with the same preset and colour
  count as one filament for OrcaSlicer, which then drops the prime tower without saying so. Without arranging, the
  tower stays at a fixed spot that can lie outside small beds.
- **On-request tools take two calls.** The first returns a preview and stores it apart from the models. The second, with
  its `preview_id`, asks the user and applies it. The question can so be built from the call's arguments alone, and the
  user sees the image before the form. Clients without forms cannot apply anything unless the operator sets
  `PRINT_PREP_CONFIRM=permission`.
- **manifold3d primitives cover all joints**, so build123d is not used.
- **Pins are separate parts, printed lying down.** Pins moulded onto a cut face would stand across the layers and keep
  that face off the bed.
- **Snap-fit strain limits** follow Bayer's snap-fit guide (70 % of yield strain once, 60 % of that for repeated use),
  applied to data sheets of printed specimens. Values and sources are in `limits.json`.
- **Clip arms must lie along the layers.** add_connectors refuses clips when that orientation costs much more support, and
  optimize_print skips orientations that would stand the arms up.
- **Smoothing moves points only along the surface normal.** Plain Taubin smoothing folded the surface next to holes.
- **The MCP server is declared in `plugin.json`, not in `.mcp.json`.** A `.mcp.json` at the root would also be read as
  project configuration when someone opens this repository, where the plugin variables are not set.
- **The server starts with `uv run --project`, not `--directory`**, so relative paths such as `bracket.stl` mean the folder
  the user works in.
- **A lighter setup that keeps a shape problem is reported next to the winner.** The first full run showed why: a 0.3 mm
  fin only passes lying flat, which made the winner twice as heavy as the setup most users would choose.
- **STEP is read with `cascadio`**, 42 MB, not with CadQuery or build123d, which are several times larger and mostly
  unused here. It gives triangles, not CAD faces. It runs in its own process, since damaged files can crash native code.
- **`edit_model` has four fixed actions, not free modelling.** They cover what `check_printability` can find. A tool that
  runs CAD scripts would execute arbitrary code, which the brief rules out.
- **OrcaSlicer arranges the plate**, because it knows the prime tower, brims and spacing. It moves what does not fit to
  further plates without an error, so more than one plate is refused here.
- **Parts are designed from a list of features, not from CAD scripts.** The brief rules out tools that run arbitrary code.
  Values are numbers or arithmetic, read by a small parser that knows no attributes, no indexing and only seven functions.
- **`build123d` builds the shapes**, about 330 MB. CadQuery needs about 1 GB and `cadquery-ocp` alone 580 MB. It runs in
  its own process with a time limit, because impossible shapes can crash or stall a CAD kernel.
- **`design_part` and `revise_part` ask for no confirmation**, unlike `edit_model`. They make the user's own new part step by
  step, and every version is kept.
- **Six small skills instead of one long one**, so that only the one in use fills the conversation. A test keeps each below
  3,200 characters and its description, which is always loaded, below 340.
- **Colours belong to parts of a design, not to regions cut out afterwards.** Boxes cannot follow a tilted face such as the
  valve cover of a V engine. A feature names its part, and the part that began later wins where two overlap.
