import sys
from pathlib import Path

import pytest

# Add src to path so we can import monokrom modules
SRC_PATH = Path(__file__).parent.parent / "src"
sys.path.insert(0, str(SRC_PATH))


def pytest_addoption(parser):
    parser.addoption(
        "--run-e2e",
        action="store_true",
        default=False,
        help="run end-to-end UI tests that launch LinuxCNC and the VCP",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-e2e"):
        return
    skip = pytest.mark.skip(reason="needs --run-e2e (launches LinuxCNC and the VCP)")
    for item in items:
        if "e2e" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def lines_list():
    """Provide a fresh empty list for gcode line accumulation."""
    return []
