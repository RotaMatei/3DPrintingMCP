# Material pairs

The tool reads temperatures and adhesion families from the printer's own OrcaSlicer presets. This page is for explaining
its warnings.

| Warning | Why | Ways out |
|---|---|---|
| Incompatible nozzle temperatures | One nozzle prints both, and each needs a temperature outside the other's range. OrcaSlicer refuses. PLA with PETG is the usual case | A pair with overlapping ranges, or separate prints that are joined |
| Different bed temperatures | One bed serves both. Too cold and one comes loose, too hot and the other goes soft | The material that touches the bed decides. Suggest a brim |
| Different adhesion families | Unlike plastics hold together weakly. TPU on PLA often peels under load | A shape that interlocks, or a joint with screws or a dovetail |
| Soft filament in a changer | TPU can bend and jam in the feeder of many filament changers | Check what the maker of the changer allows, or use a TPU sold for it, or feed that filament from outside |
| Slot not available | The printer has fewer slots than the model needs | Fewer materials, or separate prints |
| No room for the prime tower | The tower needs bed space beside the part | One filament, or separate prints |

A weak bond is only a likelihood: a small printed sample tells more than any table.

Poor bonding is also useful: a material that does not stick well makes supports that come off cleanly.
