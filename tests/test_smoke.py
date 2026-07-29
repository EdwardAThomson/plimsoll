import build_harness


def test_package_imports_and_has_version():
    assert build_harness.__version__ == "0.1.0"
