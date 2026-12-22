# Fits and sizes

Rules of thumb for printed parts. Only a real print confirms a fit.

- **Things that go into each other** need a gap. Add `2*clearance` to the diameter or width of the opening. `clearance` is
  per side: measured by `make_fit_test`, or else a default. Suggest the fit test when the fit matters.
- **An object the part must hold** (phone, pipe, battery): ask for its measured size, never look it up from memory.
- **Screw through a hole:** screw diameter plus `2*clearance`. Head sunk flat: `countersink`, twice the screw diameter for
  common 90 degree heads. Cap head: `counterbore`. Ask for the head size if it must be flush.
- **Heat-set inserts, screws into plastic, clips, dovetails:** do not model them. `add_connectors` has their sizes.
- **Walls:** at least two printed lines, about 0.9 mm with a 0.4 mm nozzle. Parts that carry load: 3 to 5 mm.
- **Inner corners under load:** add a rib or `round`, because they break first.
- **Overhangs:** a bevel of 45 degrees prints without support, a flat ledge does not. Prefer `chamfer` on undersides.
- **Load direction:** layers split apart most easily. Shape the part so that it can lie with the load along the layers.
- **Something that carries people, or protects them:** say that a printed part is not proven safe for it.
