@echo off
REM Ejecuta ruff, mypy y pytest sobre la base eje_turismo_test.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0pruebas.ps1" %*
