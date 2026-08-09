"""Convenient development launcher for the local source tree."""

import sys
from pathlib import Path


projectRoot = Path(__file__).resolve().parent
sourcePath = projectRoot / "src"
localPackagesPath = projectRoot / ".local_packages"

sys.path.insert(0, str(sourcePath))
if localPackagesPath.exists():
    sys.path.insert(0, str(localPackagesPath))

from homemadeOpenBciGui.__main__ import main


if __name__ == "__main__":
    raise SystemExit(main())
