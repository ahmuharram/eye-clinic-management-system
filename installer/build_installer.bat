@echo off
REM Builds dist\EyeClinic\ (the program) and dist_installer\EyeClinic-Setup-x.y.z.exe
REM Run it on the Windows computer where the project works.
REM Needs: Inno Setup 6 (https://jrsoftware.org/isinfo.php)

cd /d "%~dp0.."

if defined VIRTUAL_ENV (
    echo Using the active environment: %VIRTUAL_ENV%
) else if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
) else (
    echo No virtual environment is active. Activate it first.
    exit /b 1
)

if defined SKIP_TESTS (
    echo === Skipping the tests ===
) else (
    echo.
    echo === Running the tests ===
    python -m pytest -q || (echo Tests failed - fix them before building. & exit /b 1)
)

echo.
echo === Installing the build tool ===
python -m pip install --quiet pyinstaller || exit /b 1

echo.
echo === Building the program ===
python -m PyInstaller installer\eyeclinic.spec --noconfirm --clean || exit /b 1

echo.
echo === Making the installer ===
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% (
    echo Inno Setup 6 is not installed. Install it, then run this again.
    echo The program itself is ready in dist\EyeClinic\EyeClinic.exe
    exit /b 1
)

%ISCC% installer\eyeclinic.iss || exit /b 1

echo.
echo Done. The installer is in dist_installer\
