from openbodytrack.capture import BACKENDS


def test_common_windows_capture_backends_are_available():
    assert {"any", "msmf", "dshow"} <= set(BACKENDS)
    assert all(isinstance(value, int) for value in BACKENDS.values())
