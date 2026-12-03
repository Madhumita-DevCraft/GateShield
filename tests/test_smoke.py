from gateshield import __version__


def test_package_version_is_defined() -> None:
    """Verify the gateshield package is importable and defines a version."""
    assert __version__ == "0.1.0"
