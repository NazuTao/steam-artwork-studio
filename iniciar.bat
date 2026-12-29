@echo off
chcp 65001 >nul
title Steam Artwork Studio
cd /d "%~dp0"

set "PY=python"
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"

%PY% -c "import flask, PIL" >nul 2>nul
if errorlevel 1 (
  echo Instalando dependencias de Python ^(solo la primera vez^)...
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo No se pudieron instalar las dependencias. Revisa tu conexion o instala Flask y Pillow manualmente.
    pause
    exit /b 1
  )
)

echo Iniciando Steam Artwork Studio...
%PY% app.py
if errorlevel 1 (
  echo.
  echo La app se cerro con un error. Revisa el mensaje de arriba.
  pause
)
