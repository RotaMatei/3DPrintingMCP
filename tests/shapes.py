"""Test models made in code, each with known dimensions."""

import manifold3d as m3
import numpy as np
import trimesh

from print_prep.geometry import to_mesh


def block(x, y, z, at=(0, 0, 0)):
    """A box centred in x and y on `at`, standing on at[2]."""
    return m3.Manifold.cube((x, y, z), True).translate((at[0], at[1], at[2] + z / 2))


def cube():
    return to_mesh(block(20, 20, 20))


def t_shape():
    """Stem 10x10x30 under a 50x10x5 bar: 20 mm of overhang on each side."""
    return to_mesh(block(10, 10, 30) + block(50, 10, 5, (0, 0, 30)))


def pillar():
    return to_mesh(block(4, 4, 100))


def bridge(span=30):
    """Two 10 mm legs, `span` apart, under a 4 mm deck."""
    x = span / 2 + 5
    return to_mesh(block(10, 10, 20, (-x, 0, 0)) + block(10, 10, 20, (x, 0, 0)) + block(span + 20, 10, 4, (0, 0, 20)))


def thin_box(wall=0.3):
    """Open box 30x30x15 with thin side walls and a 2 mm floor."""
    return to_mesh(block(30, 30, 15) - block(30 - 2 * wall, 30 - 2 * wall, 15, (0, 0, 2)))


def plate_with_holes():
    """40x30x6 plate with two vertical holes, 5 and 8 mm."""
    plate = block(40, 30, 6)
    for x, d in ((-10, 5), (10, 8)):
        plate -= m3.Manifold.cylinder(10, d / 2, d / 2, 64, True).translate((x, 0, 3))
    return to_mesh(plate)


def broken_cube():
    """The cube with one triangle missing, one doubled and some flipped."""
    c = cube()
    faces = np.vstack([c.faces[1:], c.faces[3:4]])
    faces[5:8] = faces[5:8, ::-1]
    return trimesh.Trimesh(c.vertices, faces, process=False)


def two_bodies():
    return to_mesh(block(10, 10, 10, (-15, 0, 0)) + block(10, 10, 20, (15, 0, 0)))


def oversized():
    return to_mesh(block(400, 50, 20))


def footed_plate():
    """60x40x5 plate standing on four 8x8x4 feet."""
    solid = block(60, 40, 5, (0, 0, 4))
    for x in (-24, 24):
        for y in (-14, 14):
            solid += block(8, 8, 4, (x, y, 0))
    return to_mesh(solid)


def floating_island():
    """An L arm whose tip starts in mid-air: a post, a bar at the top, and a block hanging from the bar."""
    return to_mesh(block(10, 10, 30) + block(40, 10, 5, (15, 0, 30)) + block(6, 6, 12, (30, 0, 18)))
