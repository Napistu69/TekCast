"""PyInstaller entry script (also: python app.py). Same as the tekcast command."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from tekcast.entry import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
