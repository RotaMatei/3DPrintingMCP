"""Pictures must show what a person would see."""

import io

import numpy as np
import trimesh
from PIL import Image

from print_prep.render import render


def outlined(stored, mesh, view):
    """Dark pixels well inside the part."""
    grey = np.array(Image.open(io.BytesIO(render(stored(mesh), [view]))).convert("L"))
    return (grey[150:410, 150:410] < 60).sum()


def test_steps_seen_straight_on_have_an_outline(stored):
    plate = trimesh.creation.box((40, 40, 4))
    disc = trimesh.creation.cylinder(8, 2, transform=trimesh.transformations.translation_matrix((0, 0, 2.5)))
    assert outlined(stored, plate, "top") == 0
    assert outlined(stored, trimesh.boolean.union([plate, disc]), "top") > 300
    assert outlined(stored, trimesh.boolean.difference([plate, disc]), "top") > 300


def test_curved_faces_stay_clean(stored):
    assert outlined(stored, trimesh.creation.icosphere(4, 20), "iso") == 0
    assert outlined(stored, trimesh.creation.cylinder(20, 40, sections=64), [20, 0]) == 0
