import pytest
import shapes

from print_prep.check import Rules, Setup, check

A1 = Rules(bed=[(0, 0), (256, 0), (256, 256), (0, 256)], height=256)


def codes(model, setup=None):
    return {f.code for f in check(model, A1, setup)}


def test_plain_cube_has_no_findings(stored):
    assert check(stored(shapes.cube()), A1) == []


@pytest.mark.parametrize(
    ("shape", "code", "measured"),
    [
        ("t_shape", "overhang", None),
        ("pillar", "tall_and_thin", 25),
        ("pillar", "small_bed_contact", 16),
        ("bridge", "long_bridge", 30),
        ("thin_box", "thin_wall", 0.3),
        ("broken_cube", "non_manifold", None),
        ("oversized", "exceeds_build_volume", 400),
        ("floating_island", "floating_island", 18),
        ("floating_island", "tips_over", None),
    ],
)
def test_each_fault_is_found(stored, shape, code, measured):
    found = [f for f in check(stored(getattr(shapes, shape)()), A1) if f.code == code]
    assert found, f"{shape} should trigger {code}"
    assert len(found[0].location) == 3
    if measured:
        assert found[0].measured == pytest.approx(measured, abs=0.05)


def test_short_bridges_and_sound_parts_pass(stored):
    assert codes(stored(shapes.to_mesh(shapes.block(10, 10, 20, (-9, 0, 0)) + shapes.block(10, 10, 20, (9, 0, 0)) + shapes.block(28, 10, 4, (0, 0, 20))))) == set()
    assert codes(stored(shapes.plate_with_holes())) == set()


def test_supports_and_brim_remove_their_findings(stored):
    assert codes(stored(shapes.t_shape()), Setup(supports=True)) == set()
    assert "small_bed_contact" not in codes(stored(shapes.pillar()), Setup(brim=8))


def test_worst_finding_comes_first(stored):
    found = check(stored(shapes.floating_island()), A1)
    assert [f.severity for f in found] == sorted((f.severity for f in found), key=["error", "warning"].index)
