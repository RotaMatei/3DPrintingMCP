"""Measurements against known dimensions. Tolerance: 0.01 mm for lengths, 0.1 % for volume."""

import numpy as np
import pytest
import shapes
import trimesh

from print_prep import geometry
from print_prep.repair import repair_mesh, self_intersections

BLOCKS = {"cube": 8000, "t_shape": 5500, "pillar": 1600, "two_bodies": 3000, "footed_plate": 13024, "oversized": 400_000}


@pytest.mark.parametrize(("name", "volume"), BLOCKS.items())
def test_volume(stored, name, volume):
    assert geometry.inspect(stored(getattr(shapes, name)()))["volume_mm3"] == pytest.approx(volume, rel=1e-3)


def test_holes(stored):
    found = [r for r in geometry.regions(stored(shapes.plate_with_holes())) if r.kind == "hole"]
    assert sorted(r.info["diameter"] for r in found) == pytest.approx([5, 8], abs=0.01)
    assert all(r.info["depth"] == pytest.approx(6, abs=0.01) and abs(r.info["axis"][2]) == pytest.approx(1) for r in found)


@pytest.mark.parametrize("wall", [0.3, 1.2])
def test_wall_thickness(stored, wall):
    walls = geometry.inspect(stored(shapes.thin_box(wall)))["wall_thickness_mm"]
    assert walls["min"] == pytest.approx(wall, abs=0.01)


def test_wall_thickness_of_a_curved_wall():
    tube = trimesh.creation.annulus(9, 10, 20, sections=128)
    assert np.median(geometry.thickness(tube)["thickness"]) == pytest.approx(1, abs=0.01)


def test_feet_are_four_regions(stored):
    model = stored(shapes.footed_plate())
    feet = [r for r in geometry.regions(model) if r.kind == "protrusion"]
    assert [r.info["size"] for r in feet] == [[8, 8, 4]] * 4
    assert all(r.solid.volume() == pytest.approx(256, rel=1e-3) for r in feet)
    assert [r.id for r in geometry.regions(model)] == [r.id for r in geometry._regions(model.merged())]


def test_bodies_and_symmetry(stored):
    two = geometry.inspect(stored(shapes.two_bodies()))
    assert two["bodies"] == 2 and two["mirror_symmetric_across"] == ["Y"]
    assert geometry.inspect(stored(shapes.cube()))["mirror_symmetric_across"] == ["X", "Y", "Z"]


def test_repair_restores_the_cube():
    fixed, report = repair_mesh(shapes.broken_cube())
    assert geometry.is_solid(fixed) and fixed.volume == pytest.approx(8000)
    assert report["closed"] and report["holes_filled"] == 1 and report["duplicate_faces_removed"] == 1 and report["faces_flipped"] == 3


def test_repair_fills_a_round_hole():
    ball = trimesh.creation.icosphere(3, 10)
    ball.update_faces(ball.triangles_center[:, 2] < 7)
    fixed, report = repair_mesh(ball)
    assert report["closed"] and fixed.volume < 4000


def test_repair_merges_overlapping_shells_and_keeps_cavities():
    second = shapes.to_mesh(shapes.block(20, 20, 20, (10, 0, 5)))
    both = trimesh.util.concatenate([shapes.cube(), second])
    assert self_intersections(both) > 0
    fixed, report = repair_mesh(both)
    assert fixed.volume == pytest.approx(13000) and report["self_intersecting_edges_left"] == 0
    hollow = shapes.to_mesh(shapes.block(20, 20, 20) - shapes.block(10, 10, 10, (0, 0, 5)))
    assert repair_mesh(hollow)[0].volume == pytest.approx(7000)
