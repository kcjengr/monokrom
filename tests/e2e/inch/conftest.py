"""Fixtures for the inch-machine end-to-end filter tests."""

import pytest

from ..sim_harness import prepare_sim_dir, start_linuxcnc, start_vcp


@pytest.fixture(scope="session")
def sim_dir(tmp_path_factory):
    """Throwaway copy of the sim config configured for inches."""
    return prepare_sim_dir(tmp_path_factory.mktemp("sim-inch"), units="inch")


@pytest.fixture(scope="session")
def nc_files(sim_dir):
    """Temp NC files directory, wired to the inch sim via PROGRAM_PREFIX."""
    return sim_dir.parent / "nc_files"


@pytest.fixture(scope="session")
def linuxcnc_sim(sim_dir):
    """Run the inch LinuxCNC plasma sim headless and yield its INI path."""
    ini = sim_dir / "plasmac" / "plasmac_sim.ini"
    with start_linuxcnc(ini) as running_ini:
        yield running_ini


@pytest.fixture(scope="session")
def vcp(linuxcnc_sim, tmp_path_factory):
    """Launch the MonoKrom VCP in-process against the inch sim."""
    state = tmp_path_factory.mktemp("vcp-inch-state")
    with start_vcp(linuxcnc_sim, state) as window:
        yield window
