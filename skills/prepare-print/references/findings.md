# What check_printability reports

| Code | Meaning | What helps |
|---|---|---|
| `non_manifold` | The surface is open, doubled or inside out. The slicer may fill or drop areas. | `repair_model`, then check again |
| `thin_wall` | Thinner than one printed line, or thinner than one layer when it lies flat. It prints with gaps or not at all. | `edit_model` with `thicken` on a face the finding lists, if the user agrees, or a smaller nozzle. No slicer setting fixes it |
| `floating_island` | A region starts in mid-air. | Supports, or another orientation |
| `overhang` | Leans out further than the limit from vertical. | Supports, or another orientation |
| `long_bridge` | A flat span between two supports is longer than the limit. | Supports, or another orientation |
| `small_hole` | A vertical hole that may close up. | `edit_model` with `resize_hole`, if the user agrees, or drill it after printing |
| `small_bed_contact` | Little area holds the part on the bed. | Brim, or another orientation |
| `tips_over` | The centre of mass lies near or outside the footprint. | Another orientation |
| `tall_and_thin` | May wobble or come loose. | Brim, or another orientation |
| `exceeds_build_volume` | Too large for this printer. | Check the unit first. Then suggest a split |

- `limits_from` names the printer profile the limits come from. Without a printer they are general defaults: say so.
- Call `check_printability` with `supports` or `brim_mm` to see which findings a setting would remove.
- To show a finding to the user, use `render_model` with `show: "thin_walls"` or `show: "overhangs"`, or with `regions`.
- A finding is a risk by the stated limit. Only a print proves a failure, and no findings is no proof of success.
