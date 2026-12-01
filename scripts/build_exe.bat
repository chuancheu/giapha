@echo off
setlocal
rem ============================================================
rem  Dong goi "Phan mem tao lap gia pha" thanh giapha.exe (Windows)
rem  Can: Python 3.10+ da cai (tick "Add python to PATH").
rem  Ket qua: dist\giapha\giapha.exe  (gui ca thu muc dist\giapha)
rem ============================================================

rem Luon chay o thu muc goc cua du an (cha cua scripts), du bam dup hay chay tu noi khac
cd /d "%~dp0.."

where python >nul 2>nul
if errorlevel 1 (
  echo Khong tim thay Python. Hay cai Python 3.10+ tai python.org va tick "Add python to PATH".
  goto :fail
)

rem Dung moi truong ao rieng de ban exe gon, khong keo them thu vien khac trong may
if not exist .build-venv\Scripts\python.exe (
  echo [1/4] Tao moi truong ao...
  python -m venv .build-venv || goto :fail
)
set PY=.build-venv\Scripts\python.exe

echo [2/4] Cai thu vien...
"%PY%" -m pip install --upgrade pip || goto :fail
"%PY%" -m pip install cryptography "PySide6-Essentials>=6.6" pyinstaller || goto :fail

echo [3/4] Dong goi (mat vai phut)...
"%PY%" -m PyInstaller --noconfirm --clean --windowed --name giapha ^
  --paths src ^
  --icon "src\giapha\assets\app_icon.ico" ^
  --add-data "src\giapha\assets;giapha\assets" ^
  run.py || goto :fail

echo [4/4] Chep thong tin tac gia...
copy /y TAC_GIA.txt dist\giapha\TAC_GIA.txt >nul

echo.
echo XONG. Chay thu: dist\giapha\giapha.exe
echo De gui cho nguoi khac: nen thu muc dist\giapha thanh file .zip.
pause
exit /b 0

:fail
echo.
echo LOI: build that bai. Xem thong bao phia tren.
pause
exit /b 1
