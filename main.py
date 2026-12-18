"""Dev entry shim: `uv run python main.py [folder]`."""

import sys

from rawviewer.app import main

if __name__ == "__main__":
    sys.exit(main())
