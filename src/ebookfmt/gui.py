"""Qt desktop GUI launcher."""

from __future__ import annotations


def launch_gui() -> str:
    """Launch the Qt GUI and return its backend name."""
    try:
        from .qt_gui import launch_qt_gui
    except ImportError as exc:
        raise RuntimeError(
            "PySide6 is not installed. Install the GUI extra:\n"
            "  uv sync --extra gui\n"
            "or on Debian/Ubuntu:\n"
            "  sudo apt install python3-pyside6.qtwidgets"
        ) from exc
    launch_qt_gui()
    return "qt"
