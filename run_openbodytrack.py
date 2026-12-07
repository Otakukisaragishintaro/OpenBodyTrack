"""Windows GUI entry point used by PyInstaller."""
import sys

if "--fbt" in sys.argv[1:]:
    sys.argv.remove("--fbt")
    from openbodytrack.fbt_app import main
else:
    from openbodytrack.gui import main

if __name__ == "__main__":
    main()
