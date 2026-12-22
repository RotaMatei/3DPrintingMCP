import pytest

from print_prep.orca import profiles_dir
from print_prep.profiles import Profiles

A1 = ("BBL", "Bambu Lab A1 0.4 nozzle")  # multi-filament
ENDER = ("Creality", "Creality Ender-3 V3 SE 0.4 nozzle")  # single-filament


@pytest.fixture(scope="session")
def profiles():
    return Profiles(profiles_dir())


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Each test gets its own model store and printer choice."""
    monkeypatch.setenv("PRINT_PREP_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def stored():
    """Store a mesh as a model."""
    from print_prep.store import Model, Part, save

    return lambda mesh, name="part": save(Model([Part(name, mesh)]), name)


@pytest.fixture
def a1():
    from print_prep import printer

    return printer.choose("BBL", "Bambu Lab A1", "0.4", 4)


@pytest.fixture
def ender():
    from print_prep import printer

    return printer.choose("Creality", "Creality Ender-3 V3 SE", "0.4", 1)
