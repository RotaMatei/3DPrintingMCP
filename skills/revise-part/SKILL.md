---
name: revise-part
description: Change a part that design_part made - other measurements, moved or added holes, rounded edges, a feature removed. Use when the user corrects or adjusts a design shown before.
---

# Change a designed part

1. If the names are no longer in view, call `revise_part` with only the model_id. It returns all parameters and features.
2. Call it again with only what changes. Prefer changing a parameter to rewriting a feature. A value the user now gave
   gets `source: "user"`.
3. Compare the new picture with the request, and check that nothing else moved.
4. Show it and say in one line what changed, with old and new values. Mention side effects, such as less wall around a
   larger hole.

Make one round of changes at a time. Every version stays available under its own model_id, so going back is easy.

A part that was edited, split or joined afterwards cannot be revised. The error names the version to change; then repeat
the later step. Files the user loaded have no parameters: `edit_model` makes small changes to those.

To continue in a CAD program: `export_step`. To print: the prepare-print skill, from its step 3.
