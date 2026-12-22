---
name: print-together
description: Put several parts, copies or the pieces of a split model on one plate and export them as a single print. Use when the user wants more than one object printed at once.
---

# Print several parts together

1. Prepare each different part first with the prepare-print skill, up to and including `optimize_print`. Do not export yet.
2. `arrange_plate` with the winning model_ids. Repeat an id for copies. Each part keeps its own settings.
3. Look at the picture it returns, then `export_print` with the plate's model_id.

If the parts do not fit on one plate, make several. Mixed filaments cost a filament change on every shared layer: compare
`filament_change_waste_g` with one plate per filament, and say so if that saves much.

Report time and grams for the whole plate. If one part fails, all parts on the plate can be lost: mention that for long
prints.
