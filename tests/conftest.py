import pytest

from print_prep.orca import profiles_dir
from print_prep.profiles import Profiles

A1 = ("BBL", "Bambu Lab A1 0.4 nozzle")  # multi-filament
ENDER = ("Creality", "Creality Ender-3 V3 SE 0.4 nozzle")  # single-filament


@pytest.fixture(scope="session")
def profiles():
    return Profiles(profiles_dir())
