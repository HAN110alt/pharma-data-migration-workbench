@echo off
cd /d "%~dp0"
if defined WORKBENCH_PYTHON (
  "%WORKBENCH_PYTHON%" run_all.py
) else (
  python run_all.py
)
pause
