import pytest

from openbodytrack.app import load_config


def test_load_config_accepts_multiple_camera_sources(tmp_path):
    config = tmp_path / "cameras.yaml"
    config.write_text(
        "cameras:\n"
        "  - id: front\n"
        "    source: 0\n"
        "  - id: side\n"
        "    source: 'http://127.0.0.1:8080/video'\n",
        encoding="utf-8",
    )
    cameras = load_config(config)
    assert [camera["id"] for camera in cameras] == ["front", "side"]


def test_load_config_rejects_duplicate_ids(tmp_path):
    config = tmp_path / "cameras.yaml"
    config.write_text(
        "cameras:\n"
        "  - id: same\n"
        "    source: 0\n"
        "  - id: same\n"
        "    source: 1\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unique"):
        load_config(config)


def test_load_config_rejects_missing_source(tmp_path):
    config = tmp_path / "cameras.yaml"
    config.write_text("cameras:\n  - id: front\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no source"):
        load_config(config)
