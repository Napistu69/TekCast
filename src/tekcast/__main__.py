"""python -m tekcast [file-or-folder] | --diagnose | --version"""
import sys

from .entry import main

if __name__ == "__main__":
    sys.exit(main())
