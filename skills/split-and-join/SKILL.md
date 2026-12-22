---
name: split-and-join
description: Cut a 3D model into pieces and add joints between them - alignment pins, dovetails, snap-fits, screws, heat-set inserts or magnets.
disable-model-invocation: true
---

# Split a model and join the pieces

The user started this, so split_model, add_connectors and make_fit_test may be used. Each runs in two calls: the first
returns a preview and changes nothing, the second takes its `preview_id` and asks the user in a form. Show the picture and
the numbers in chat before the second call, so the user knows what the form is about.

1. Know the goal: fit the printer, fewer supports, or a cut at a certain place. Ask if it is unclear.
2. `split_model` with `how` set to `fit_printer`, `fewer_supports`, `plane` or `region`. Tell the user where it cuts and how
   each piece will lie on the bed. If it crosses thin walls or details, offer another place.
3. Ask what the joint must do, before choosing one: permanent or removable, opened often or once, which way the load
   pulls, how much space there is. Leave `kind` empty to get a suggestion from the answers.
   [references/joints.md](references/joints.md) compares the joints.
4. `add_connectors` for each pair of neighbouring pieces. Do this before optimize_print, which turns the pieces so that
   they no longer face each other. Use the newest model_ids: a middle piece gets two joints, one after the other.
5. `optimize_print` for every piece and for loose pins. Then `arrange_plate` with all winners and one `export_print`. If they
   do not fit on one plate, make several.

## Clearance

The gap decides whether a joint fits, and it differs between printers. If `clearance_from` says default, recommend
`make_fit_test` before printing large pieces. When the user has tried the pin, save the value with
`make_fit_test(measured_clearance_mm=...)`.

## When a joint is refused

A refusal is a result, not an obstacle. Explain the reason and offer the named change or another joint. Do not go around
it by shrinking dimensions until the tool accepts them without telling the user what became weaker.

Say at the end that fit and strength need a real print to confirm.
