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

## Next
- Stage 5: smooth_model, split_model, add_connectors, make_fit_test.

## Open problems
- The brief asks that optimize_print beats the default profile on the T-shape. The default profile prints the arms in
  mid-air (3.34 g on a Bambu Lab A1), so it cannot be beaten by a printable setup (3.36 g). Compared with the default
  plus the supports it needs, the saving is 1.72 g (34 %). Both numbers are reported.
- With two filaments the model stays centred next to the prime tower, so parts within about 70 mm of the bed size
  are refused with an explanation, even if they would fit pushed to one side.
