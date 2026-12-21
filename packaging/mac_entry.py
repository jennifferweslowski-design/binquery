"""Entry for the macOS app and its local trace subprocess."""
import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    os.environ["PATH"] = str(Path(sys._MEIPASS) / "tools") + os.pathsep + os.environ.get("PATH", "")

if sys.argv[1:2] == ["trace"]:
    from binquery.cli import main
else:
    from binquery.gui import main

sys.exit(main())
