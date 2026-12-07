import logging

from openbodytrack.logging_utils import configure_logging


def test_logging_can_run_without_file_output(tmp_path):
    configure_logging("DEBUG", False, tmp_path)
    assert logging.getLogger("openbodytrack.test").isEnabledFor(logging.DEBUG)
    assert not list(tmp_path.glob("*.log"))


def test_logging_creates_optional_file(tmp_path):
    configure_logging("INFO", True, tmp_path)
    logging.getLogger("openbodytrack.test").debug("diagnostic detail")
    for handler in logging.getLogger().handlers:
        handler.flush()
    assert (tmp_path / "openbodytrack.log").exists()
