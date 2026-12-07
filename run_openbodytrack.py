"""Windows GUI entry point used by PyInstaller."""
import os
import sys
from pathlib import Path

if "--fbt" in sys.argv[1:]:
    sys.argv.remove("--fbt")
    if getattr(sys, "frozen", False):
        log_dir = Path(sys.executable).resolve().parent / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_stream = (log_dir / "fbt-runtime.log").open("a", encoding="utf-8")
        sys.stdout = log_stream
        sys.stderr = log_stream
    from openbodytrack.fbt_app import main
else:
    from openbodytrack.gui import main

if __name__ == "__main__":
    main()
