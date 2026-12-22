import pytest
from conftest import A1, ENDER

from print_prep.profiles import ProfileError, Profiles, read_opc


def test_every_bundled_vendor_parses(profiles):
    vendors = profiles.vendors()
    assert len(vendors) > 50
    assert all(profiles.vendor(v)["machine"] for v in vendors)


@pytest.mark.parametrize(("vendor", "machine", "bed"), [(*A1, "256x256"), (*ENDER, "220x220")])
def test_machine_settings_are_resolved(profiles, vendor, machine, bed):
    cfg = profiles.resolve(vendor, "machine", machine)
    assert bed in cfg["printable_area"]
    assert cfg["nozzle_diameter"] == ["0.4"]
    process = profiles.resolve(vendor, "process", cfg["default_print_profile"])
    assert process["layer_height"] == "0.2"
    assert cfg["default_print_profile"] in profiles.compatible(vendor, "process", machine)


def test_damaged_and_unknown_files_are_refused(profiles, tmp_path):
    data = bytearray((profiles.folder / "BBL.opc").read_bytes())
    data[5000] ^= 0xFF
    (tmp_path / "BBL.opc").write_bytes(data)
    with pytest.raises(ProfileError, match="damaged"):
        read_opc(tmp_path / "BBL.opc")
    with pytest.raises(ProfileError, match="no OrcaSlicer profiles"):
        Profiles(tmp_path).vendor("../BBL")
