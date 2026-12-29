import sys

"""Basic test to verify setup."""


def test_python_version():
    """Verify we're running a Python 3.x version."""
    major, minor = sys.version_info[:2]
    assert major >= 3, f"Expected Python 3+, got {major}.{minor}"
