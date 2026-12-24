@echo off
REM =========================================================
REM  Build script - dhmiourgei autonomo .exe gia ton AS PDF Viewer
REM  Trexei MONO se Windows, mesa sto fakelo tou project.
REM =========================================================

echo [1/3] Dhmiourgia virtual environment...
python -m venv venv
if errorlevel 1 goto :error
call venv\Scripts\activate.bat

echo [2/3] Egkatastasi dependencies...
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 goto :error

echo [3/3] Build me PyInstaller...
python -m PyInstaller --noconfirm --onefile --windowed --name "AS PDF Viewer" --icon "icon.ico" --add-data "icon.ico;." --add-data "icons;icons" main.py
if errorlevel 1 goto :error

echo.
echo ==========================================================
echo  Etoimo! To .exe brisketai sto: dist\AS PDF Viewer.exe
echo ==========================================================
pause
exit /b 0

:error
echo.
echo ==========================================================
echo  SFALMA: to build apetyxe. Des ta mynhmata pio panw.
echo ==========================================================
pause
exit /b 1
