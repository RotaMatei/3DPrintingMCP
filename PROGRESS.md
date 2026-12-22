# Progress

## Done
- Stage 1, the risky parts, shown with `scripts/stage1_*.py`:
  - A 20 mm cube slices headless on two printers in about 1 s, with time and grams split by purpose.
  - Claude Code 2.1.354 answers form elicitation on protocol 2026-07-28. In `claude -p` a hook can answer;
    without one the form comes back as cancelled.
  - A two-filament 3MF is accepted, and the exported project re-slices to the same grams.

- Stage 2: set_printer, load_model, inspect_model, render_model, check_printability, repair_model, tested through
  a real MCP client on protocol 2026-07-28 and on the older handshake.

## Next
- Stage 3: slice_and_estimate, optimize_print, export_print.

## Open problems
- None.
