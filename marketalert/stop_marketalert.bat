@echo off
rem Pause the watchdog first, or it relaunches us within five minutes.
rem start_marketalert.vbs (also run at login) switches it back on.
schtasks /Change /TN "MarketAlert Watchdog" /DISABLE >nul 2>&1
set "PIDFILE=%~dp0marketalert.pid"
if not exist "%PIDFILE%" (
    echo MarketAlert is not running. Its watchdog is paused.
    pause
    exit /b
)
set /p PID=<"%PIDFILE%"
rem The image filter keeps a stale pid, reused by Windows, from killing another program.
taskkill /PID %PID% /FI "IMAGENAME eq pythonw.exe" /F >nul 2>&1
del "%PIDFILE%" >nul 2>&1
echo MarketAlert stopped. Its watchdog is paused until start_marketalert.vbs runs or you log in again.
pause
