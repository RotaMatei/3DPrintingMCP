---
name: design-part
description: Design a new 3D part from a description and measurements - brackets, cases, holders, adapters, spacers, hooks. Use when the user wants something made or modelled that does not exist as a file yet.
---

# Design a part

For exact, functional parts. Figures and organic shapes need a sculpting program such as Blender: say so.

1. **Ask what matters, once.** What does it hold, fit or attach to, and which measurements does that fix? Ask only for
   what you cannot choose sensibly, at most four questions in one message. If the user already gave enough, ask nothing.
2. **List your assumptions** before building: every measurement they did not give, with a short reason. Go on without
   waiting, unless a wrong guess would make the part useless, such as the size of the thing it must fit.
3. **`design_part`.** Every measurement is a named parameter, with `source` set honestly. Position features with
   expressions such as `width/2 - wall`, so that one change moves everything that belongs together.
   - Shapes and how to combine them: [references/shapes.md](references/shapes.md)
   - Holes for screws, parts that fit together, sensible thicknesses: [references/fits.md](references/fits.md)
4. **Check the picture yourself** against the request: right side, right direction, nothing floating or missing. Fix your
   own mistakes with `revise_part` before showing it.
5. **Show it** with its size and the assumed values, and ask what to change.

A part made of several pieces is several designs. Give pieces that meet the same parameters.

Changes afterwards: the revise-part skill. When the user is happy: the prepare-print skill, from its step 3, with this
model_id. Read those only when you get there.
