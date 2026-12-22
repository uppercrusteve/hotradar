@echo off
schtasks /Create /TN "HotRadar Daily" /TR "\"%~dp0win_run.bat\"" /SC DAILY /ST 08:30 /F
schtasks /Create /TN "HotRadar API" /TR "\"%~dp0win_serve.bat\"" /SC ONLOGON /F
echo.
echo registered: daily 08:30 + API on logon
