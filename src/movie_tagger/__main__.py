"""Allow `python -m movie_tagger`."""

from .cli import main
import sys

if __name__ == "__main__":
    sys.exit(main())
