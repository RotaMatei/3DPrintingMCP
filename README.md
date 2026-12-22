# 3DPrintingMCP
This is a public repo that is meant to sit in my resume over MCP, skills and tools for AI Agents. This project came to my mind as I want to get a 3D Printer and for efficiency reason, I would like my 3D models to be automatically extended with support for a printing session.

## print-prep

A Claude Code plugin: a local MCP server and six small skills. You describe a part or give Claude a 3D model and say
what you want. It designs the part from your measurements, checks and
repairs the model, finds the setup that uses the least filament and still passes the printability limits, gives each part
its material, and writes a 3MF that opens in OrcaSlicer ready to print.

- Every time and weight comes from slicing with OrcaSlicer, never from an estimate.
- It works for FDM printers, with one or several filaments. It reads STL, OBJ, 3MF and STEP and writes 3MF.
- It never talks to a printer, and it needs none: a slicer is enough to try everything.

## Install

You need Windows, [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) 2.5.4 and [uv](https://docs.astral.sh/uv/).
Other systems are untested. If OrcaSlicer is not found, set `ORCA_SLICER` to the path of its program file.

```powershell
claude plugin marketplace add RotaMatei/3DPrintingMCP
```

```powershell
claude plugin install print-prep@print-prep
```

To try it from a clone, without installing. The first command fetches the Python packages, so that the server starts
fast enough:

```powershell
uv sync --no-dev
```

```powershell
claude --plugin-dir .
```

In OrcaSlicer, add your printer once in its setup wizard. Without it, the app still opens the 3MF but warns about a
"customized preset", because it does not know the printer the file names.

## Use

```
Get bracket.stl ready to print. The rubber feet should be TPU.
```

No file yet? Describe the part, correct it, then print it:

```
Design a wall hook for my headphones. The headband is 38 mm wide and it should be held by two 4 mm screws.
```

```
Make the hook part 10 mm wider.
```

```
Good. Get it ready to print, and give me a STEP file too.
```

Claude names every measurement, tells you which ones it assumed, and rebuilds the part when one changes. It can only use
shapes the server knows, never a script.

The first time, a form asks for your printer. `examples/bracket.stl` is the model of the example below.

Several files, or the pieces of a split model, can print together:

```
Optimize lid.step and box.step and put them on one plate, with two lids.
```

Small fixes with exact measurements need no CAD program:

```
Thicken the thin fin to 0.84 mm and make the two screw holes 6 mm.
```

Cuts and joints change your design, so you start them yourself:

```
/print-prep:split-and-join Cut the case so it fits my printer, and join it with screws.
```

### Real example

`examples/bracket.stl` on a Bambu Lab A1 with a 0.4 mm nozzle, PLA with four TPU feet, run in Claude Code:

| | Upright | On its side |
|---|---|---|
| Time | 1 h 13 min | 4 h 0 min |
| Filament | 22.6 g | 47.5 g |
| Supports | 3.6 g | 4.1 g |
| Filament-change waste | 1.1 g, 1 change | 25.3 g, 80 changes |
| 0.3 mm fin in the middle | too thin to print | passes the check |

Claude found the fin, matched "rubber feet" to four regions, warned that TPU may jam in a filament changer and may not
bond to PLA, and offered both files.

## Skills

Claude reads a skill only when it needs it, so each covers one job and stays short:

| Skill | When |
|---|---|
| `design-part` | You describe something that does not exist yet |
| `revise-part` | You correct a designed part |
| `prepare-print` | A model has to become a print |
| `multi-material` | Parts of it get their own filament or colour |
| `print-together` | Several parts go on one plate |
| `split-and-join` | Only when you type it: cuts and joints |

## Tools

| Tool | What it does |
|---|---|
| `design_part`, `revise_part`, `export_step` | Builds a part from named measurements, changes it, saves it for CAD programs |
| `set_printer` | Chooses the OrcaSlicer profile, with a form for what you did not say |
| `load_model`, `inspect_model`, `render_model` | Reads the file, measures it, draws it |
| `check_printability`, `repair_model` | Lists what would fail, with numbers and limits. Closes broken meshes |
| `assign_materials` | Gives bodies or regions their own filament and warns about bad pairs |
| `arrange_plate` | Puts several models on one plate, each with its own settings |
| `optimize_print`, `slice_and_estimate`, `export_print` | Slices alternatives, reports time and grams, writes the 3MF |
| `edit_model`, `smooth_model`, `split_model`, `add_connectors`, `make_fit_test` | Only on request, see below |

All limits stand in [limits.json](src/print_prep/limits.json) with their reason or source.

## Tools that change your design

The last five show a preview first and change nothing. They apply it only after you agree in a form, and they always make
a new version. Claude Code also asks before each of their calls. To make that rule explicit in your own settings, add this
to `~/.claude/settings.json` (a plugin cannot ship it):

```json
{
  "permissions": {
    "ask": [
      "mcp__plugin_print-prep_print-prep__edit_model",
      "mcp__plugin_print-prep_print-prep__smooth_model",
      "mcp__plugin_print-prep_print-prep__split_model",
      "mcp__plugin_print-prep_print-prep__add_connectors",
      "mcp__plugin_print-prep_print-prep__make_fit_test"
    ]
  }
}
```

In a client that cannot show forms they stay previews. If that client asks you before every tool call, you can set the
environment variable `PRINT_PREP_CONFIRM=permission` to let that question count. Do not set it otherwise: nothing would
ask you then.

## What only a real print can tell

Bed adhesion, how cleanly supports come off, how joints fit, how strong parts and clips are, and whether two materials
bond. Clearances use a default of 0.2 mm per side until you print `make_fit_test` and tell Claude which hole fits.

## Known limits

- Snap-fits are offered for PLA, PETG, ABS, ASA and PC-ABS only. No sourced strain limit was found for other filaments.
- With two filaments, the prime tower needs room next to the part. Parts within about 70 mm of the bed size are refused.
- `edit_model` makes four fixed changes: thicken an even wall, remove a feature, resize a hole between flat faces, scale.
  Models that `design_part` made can change in any way with `revise_part`.
- `design_part` knows boxes, cylinders, cones, outlines pulled or turned, holes, rounded and bevelled edges, and hollow
  parts. It has no text, threads, free curves or sweeps. A design can have several parts, each with its own filament and
  colour.
- The Python packages take about 670 MB, half of it for the CAD kernel.
- A plate holds what fits on one bed. More than that is refused.
- Self-intersections inside one shell are reported, not repaired.
- OrcaSlicer profiles are read from the format of version 2.5. A later version may change it, and is then refused with a
  message.

## Develop

```powershell
uv run pytest -n 6
```

The tests slice for real, so OrcaSlicer must be installed. [DECISIONS.md](DECISIONS.md) explains the choices,
[PROGRESS.md](PROGRESS.md) the state.
