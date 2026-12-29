@echo off
rem Restarts the PS5 and runs the jailbreak. It refuses while a game is open.
setlocal
cd /d "%~dp0"
if not exist my-ps5.cmd (
  set /p PS5=Address of your PS5, for example 192.168.1.50: 
  call echo set PS5=%%PS5%%> my-ps5.cmd
)
call my-ps5.cmd
if not exist .venv\ready (
  echo First time only: getting ready...
  python -m venv .venv || goto end
  .venv\Scripts\python -m pip install -q --disable-pip-version-check --only-binary=:all: --no-deps -r requirements.txt || goto end
  echo ok> .venv\ready
)
.venv\Scripts\python -W ignore jailbreak.py %PS5% --restart %OPTIONS%
:end
if not "%~1"=="nopause" pause
