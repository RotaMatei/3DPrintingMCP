---
name: multi-material
description: Give parts of one 3D model different filaments or colours, check that the materials work together, and keep filament-change waste low. Use for rubber feet, a soft grip, TPU with PLA, soluble supports or a coloured logo, or when the user asks whether two filaments go together.
---

# Several materials in one print

Needs a printer and a loaded model (see the prepare-print skill).

1. Match the user's words to regions. `inspect_model` lists bodies and protrusions: "feet" are usually equal protrusions
   at the bottom. Highlight your match with `render_model` and `regions`, and look at the image yourself.
2. Show the user the match when more than one reading is possible. Four equal feet need no question; "the top part" does.
3. `assign_materials` with one entry per region and `rest` for everything else. If no region fits, use a `box` in mm.
   For two colours of one material, give each its own `slot`. Set `colour` when the user names one. Parts of a designed
   model go by the names they were given there.
4. Pass on every warning. [references/pairs.md](references/pairs.md) explains them and offers ways out.
5. `optimize_print`, then report `filament_change_waste_g` as its own number.

If the pair cannot be sliced, stop and offer the ways out. Do not swap a material on your own.

## Low waste

Every layer that holds two filaments costs a filament change with purge and a prime tower. So:

- waste follows the number of shared layers, not the size of the second part. A 4 mm foot is cheap, a stripe up the side is not
- if the waste is larger than the smaller part, say so and suggest printing that part separately and joining it
- without a filament changer every change is done by hand, so few changes matter even more
