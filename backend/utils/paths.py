"""Where the program's own files (logo, fonts, style sheet) are."""

import sys
from pathlib import Path


def project_root():

    # Built with PyInstaller: the files are unpacked next to the program
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))

    # backend/utils/paths.py -> the project folder
    return Path(__file__).resolve().parents[2]


def resource_path(relative):

    return project_root() / relative
