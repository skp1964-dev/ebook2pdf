from inspect import signature
from pathlib import Path

from ebookfmt.gui import launch_gui


def test_gui_is_qt_only_and_has_no_backend_selector() -> None:
    assert not signature(launch_gui).parameters
    assert not (Path(__file__).resolve().parents[1] / "src/ebookfmt/tk_gui.py").exists()
