"""Allow `python -m reliability_lab` to run the CLI."""

import sys

from reliability_lab.cli import main

if __name__ == "__main__":
    sys.exit(main())
