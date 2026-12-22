---
name: prepare-print
description: Get a 3D model (STL, OBJ, 3MF or STEP) ready to print on the user's printer with the print-prep tools - check it, repair it, find the setup with the least material, report time and grams, put several parts on one plate, export a 3MF for OrcaSlicer. Use whenever the user wants to print, slice, check, orient or fix a 3D model, or asks how long a print takes or how much filament it needs, even if they only name a file.
---

# Prepare a print

Take these steps in order. Skip one only if it was already done for this model.

1. `set_printer`. With a saved printer it returns at once. Otherwise pass what the user said; a form asks for the rest.
   Every limit and estimate depends on this, so never guess a printer.
2. `load_model`. If `unit_warnings` is not empty, settle the size with the user before going on.
3. `inspect_model` and `render_model`. Look at the image: numbers alone do not tell what the part is.
4. `check_printability`. Findings with `fix: repair` need `repair_model`. Findings with `fix: geometry`, such as walls
   thinner than one line, stay whatever the slicer does: tell the user now and offer `edit_model`, with the thickness
   as their choice. Two line widths print more reliably than one. The rest is settled in step 6.
   See [references/findings.md](references/findings.md) for what each finding means and how to explain it.
5. If the user wants several materials or colours, follow the multi-material skill now, because it changes the parts.
6. `optimize_print`. Pass `intended_use` only if the user said what the part is for.
7. `export_print` with the winner's model_id, next to the original file, for example `bracket-print.3mf`. Ask before
   overwriting.

For several models, do steps 2 to 6 for each, then `arrange_plate` with the winners, and export that one model_id. Look at
the picture it returns. `edit_model` comes before materials and optimizing, because it drops the settings and renames
the regions.

The model_id changes when a step makes a new version. Always continue with the newest one.

## Report

Keep it short:

- print time and total grams, then the grams by purpose (model, supports, brim, filament changes)
- the saving against the default profile, and what it was compared with. Say "the lowest of N candidates tried", never "optimal"
- the assumed use, if the user did not state one
- why any support or brim is there
- `lighter_but_fails_a_limit`, if present: a cheaper setup that keeps a shape problem. Give both options and let the user
  choose; it has its own model_id, so it can be exported as it is
- findings that remain, and what only a real print can confirm

Take time and grams only from the tools. Your own estimate would look just as exact and be wrong.

## What to suggest but not do

Edits, smoothing, splitting, connectors and fit tests change the user's design. If one would clearly help, such as a split that
removes most supports, say so in one sentence and stop there. The user starts it, with `/print-prep:split-and-join` for
cuts and joints.
