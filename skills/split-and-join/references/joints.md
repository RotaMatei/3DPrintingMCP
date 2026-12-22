# Choosing a joint

| Joint | Good for | Limits |
|---|---|---|
| `pins` | Lining pieces up for glue | Hold nothing by themselves. The pins are separate parts, printed lying down |
| `dovetail` | Pull and sideways load without extra parts | Slides out along one direction. Needs a straight, solid stretch across the whole face |
| `snap_fit` | Closing without tools, little load | Two arms on `piece_a`. Must be printed with the arms lying flat. Can break when opened often |
| `heat_set_insert` | Strong, opened often | Needs brass inserts, screws and a soldering iron. Hole sizes differ between insert makers |
| `screw` | Strong, opened rarely | The screw cuts its own thread in the plastic, which wears out |
| `magnet` | Lids and covers opened often | Little force. Check the polarity before gluing |

`piece_a` gets the tongue, the arms or the thread. `piece_b` gets the slot, the pockets or the through holes.

## Snap-fits

An arm of length L, thickness t and width w that hooks y behind an edge:

- strain at the root = 3 t y / (2 L^2)
- force to bend it P = w t^2 E strain / (6 L)
- force to push it in W = P (mu + tan a) / (1 - mu tan a)

The strain must stay below what the filament allows, and below 60 % of that when it is opened often. The most effective
change is a longer arm, because length counts squared. After that a smaller undercut, then a thinner arm.

An arm that stands upright on the bed bends across its layers and snaps off between them. The tool therefore refuses
clips when the piece prints much better in that position.

Limits exist for PLA, PETG, ABS, ASA and PC-ABS, each with its source in the result. For other filaments use another joint.
