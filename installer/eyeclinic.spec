# PyInstaller recipe for EyeClinic. Build with installer\build_installer.bat
import os

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = [
    (os.path.join(ROOT, "frontend", "resources"), "frontend/resources"),
]

# packages that bring their own data files (fonts, tables)
for package in ("reportlab", "arabic_reshaper"):
    try:
        datas += collect_data_files(package)
    except Exception:
        pass

hiddenimports = (
    collect_submodules("backend")
    + collect_submodules("frontend")
    + [
        "psycopg2",
        "sqlalchemy.dialects.postgresql",
        "sqlalchemy.dialects.postgresql.psycopg2",
        "arabic_reshaper",
        "bidi",
        "openpyxl",
        "dotenv",
    ]
)

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "matplotlib", "IPython"],
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EyeClinic",
    console=False,
    icon=os.path.join(ROOT, "frontend", "resources", "app.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="EyeClinic",
)
