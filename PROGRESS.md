# Progress

## Done
- Stage 1, the risky parts, shown with `scripts/stage1_*.py`:
  - A 20 mm cube slices headless on two printers in about 1 s, with time and grams split by purpose.
  - Claude Code 2.1.354 answers form elicitation on protocol 2026-07-28. In `claude -p` a hook can answer;
    without one the form comes back as cancelled.
  - A two-filament 3MF is accepted, and the exported project re-slices to the same grams.

- Stage 2: set_printer, load_model, inspect_model, render_model, check_printability, repair_model, tested through
  a real MCP client on protocol 2026-07-28 and on the older handshake.

- Stage 3: slice_and_estimate, optimize_print, export_print. Exported projects reopen in OrcaSlicer's command line with
  the same settings and grams.

- Stage 4: assign_materials, with warnings for nozzle and bed temperatures, bonding, flexible filament and missing slots.

- Stage 5: smooth_model, split_model, add_connectors, make_fit_test. Each shows a preview first and changes nothing
  until the user confirms, tested for yes, no, decline, cancel and clients without forms on both protocols.

- Stage 6: skills, plugin manifest, README. Full run in Claude Code 2.1.354 (`claude -p`, Sonnet) from
  `examples/bracket.stl` to a 3MF. The OrcaSlicer 2.5.4 app opens that file without warnings once the printer is added.

- 0.1.1, after the first use in the Claude Code window (Bambu Lab P2S): the printer form, `split_model` and
  `add_connectors` worked. A declined form changed nothing, an accepted one applied the cut. Two faults found there are
  fixed: pins could be printed upright, and a brim the slicer skipped still counted.
- `examples/` holds the exported files: the whole bracket, and the bracket cut at x = 10 with two halves and pins.

- 0.2.0: STEP files, `edit_model` (thicken, remove, resize_hole, scale) and `arrange_plate`.

- 0.3.0: `design_part`, `revise_part`, `export_step`, and the skills design-part, revise-part and print-together. A
  three-turn run in Claude Code (design a hook, change it, print it) read one skill per turn at most.
- 0.3.1: nine test designs (complex, funky, playful) were built, checked by eye and sliced. They showed two faults, now fixed:
  pictures left out holes and raised details seen straight on, and `optimize_print` spent its time on orientations that topple.

- 0.4.0: a design can have several named parts, and filaments have real colours. Tried on a cathedral front, an abstract
  sculpture, a space station and a V12 maquette with turbochargers and radiator (up to 176 features and four filaments).

## Next
- Nothing planned.

## Open problems
- The brief asks that optimize_print beats the default profile on the T-shape. The default profile prints the arms in
  mid-air (3.34 g on a Bambu Lab A1), so it cannot be beaten by a printable setup (3.36 g). Compared with the default
  plus the supports it needs, the saving is 1.72 g (34 %). Both numbers are reported.
- With two filaments the model stays centred next to the prime tower, so parts within about 70 mm of the bed size
  are refused with an explanation, even if they would fit pushed to one side.
- Snap-fits are offered for PLA, PETG, ABS, ASA and PC-ABS only. No sourced strain limit was found for other printed
  filaments, so the tool refuses them and suggests another joint.
- Not tested inside Claude Code: `smooth_model` and `make_fit_test`. They use the same preview and form as the two tools
  that were, and are tested through a real MCP client.
