"""GUI backend selection: PySide6 first, Tk fallback."""

from __future__ import annotations


def launch_gui(backend: str = "auto") -> str:
    """Launch the GUI and return the backend name that was used."""
    backend = (backend or "auto").lower()
    if backend not in {"auto", "qt", "tk"}:
        raise ValueError("GUI backend must be auto, qt or tk")
    if backend in {"auto", "qt"}:
        try:
            from .qt_gui import launch_qt_gui
        except ImportError as exc:
            if backend == "qt":
                raise RuntimeError(
                    "PySide6 is not installed. Install the GUI extra:\n"
                    "  uv sync --extra gui\n"
                    "or on Debian/Ubuntu:\n"
                    "  sudo apt install python3-pyside6.qtwidgets"
                ) from exc
        else:
            launch_qt_gui()
            return "qt"
    from .tk_gui import launch_tk_gui

    launch_tk_gui()
    return "tk"
