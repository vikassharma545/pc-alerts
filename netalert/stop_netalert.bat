@echo off
rem Pause the watchdog first, or it relaunches us within five minutes.
rem start_netalert.vbs (also run at login) switches it back on.
schtasks /Change /TN "NetAlert Watchdog" /DISABLE >nul 2>&1
set "PIDFILE=%~dp0netalert.pid"
if not exist "%PIDFILE%" (
    echo NetAlert is not running. Its watchdog is paused.
    pause
    exit /b
)
set /p PID=<"%PIDFILE%"
rem The image filter keeps a stale pid, reused by Windows, from killing another program.
taskkill /PID %PID% /FI "IMAGENAME eq pythonw.exe" /F >nul 2>&1
del "%PIDFILE%" >nul 2>&1
echo NetAlert stopped. Its watchdog is paused until start_netalert.vbs runs or you log in again.
pause
