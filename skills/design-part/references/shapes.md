# Shapes

x is right, y is back, z is up, z = 0 is the bed. `at` is a point, or a list of points to repeat the feature.

| type | Placed by | Notes |
|---|---|---|
| `box` | middle of its underside | `corner_radius` rounds the upright edges |
| `cylinder` | middle of its first end | `direction`; `top_diameter` makes a cone |
| `extrude` | its own points plus `at` | plane xy pulls up, xz pulls to +y, yz pulls to +x |
| `revolve` | the z axis plus `at` | points are [radius, z] |
| `hole` | middle of the opening, on the surface | `direction` is the way the drill moves, `depth` 0 goes through |
| `round`, `chamfer` | `parallel_to`, `side`, `near` | changes edges that exist at that moment |
| `shell` | whole part | walls stay inside the outer size; `open` lists sides without a wall |

Any body with `cut: true` removes material.

Order that works: large bodies, then `shell`, then ribs and bosses, then holes, then `round` and `chamfer` last.

`shell` fails on pointed or strongly tapered shapes. Hollow a `revolve` with a second, smaller `revolve` and `cut: true`.

Several colours or filaments: give features a `part` name, such as `"part": "red"`. Cuts go through every part made so
far; `round`, `chamfer` and `shell` change only their own part. Where parts overlap, the one that began later wins. Then
`assign_materials` with those names. Stack colours by height where the design allows it: see the multi-material skill.

Let bodies overlap by 0.01 mm or more instead of only touching.

Ring of six holes: list six points such as `["r*cos(60)", "r*sin(60)", "t"]`. Angles are in degrees.

L-bracket with a rib, wall at the back:

```json
[{"id": "base", "type": "box", "size": ["width", "depth", "t"]},
 {"id": "wall", "type": "box", "size": ["width", "t", "height"], "at": [0, "depth/2 - t/2", 0]},
 {"id": "rib", "type": "extrude", "plane": "yz", "points": [[0, 0], [0, "rib"], ["-rib", 0]], "height": "t",
  "at": ["-t/2", "depth/2 - t + 0.01", "t - 0.01"]},
 {"id": "screws", "type": "hole", "diameter": "screw + 2*clearance", "direction": "+y",
  "at": [["-width/2 + 12", "depth/2 - t", "height - 12"], ["width/2 - 12", "depth/2 - t", "height - 12"]]}]
```
