from openbodytrack.diagnostics import FpsMeter


def test_fps_meter_starts_at_zero():
    assert FpsMeter().tick() == 0.0
