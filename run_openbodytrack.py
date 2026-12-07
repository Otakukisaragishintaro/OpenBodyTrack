"""Windows GUI entry point used by PyInstaller."""
import os
import sys
from pathlib import Path


def _project_root() -> Path:
    if not getattr(sys, "frozen", False):
        return Path.cwd()
    executable_dir = Path(sys.executable).resolve().parent
    return next(
        (parent for parent in (executable_dir, *executable_dir.parents)
         if (parent / "pyproject.toml").is_file() and (parent / "config").is_dir()),
        executable_dir,
    )


PROJECT_ROOT = _project_root()
os.chdir(PROJECT_ROOT)

if "--fbt" in sys.argv[1:]:
    sys.argv.remove("--fbt")
    if getattr(sys, "frozen", False):
        log_dir = PROJECT_ROOT / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_stream = (log_dir / "fbt-runtime.log").open("a", encoding="utf-8")
        sys.stdout = log_stream
        sys.stderr = log_stream
    from openbodytrack.fbt_app import main
else:
    from openbodytrack.gui import main

if __name__ == "__main__":
    main()
