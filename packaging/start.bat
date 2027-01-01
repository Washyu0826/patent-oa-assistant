@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" goto not_unpacked
if not exist "app\launcher.py" goto not_unpacked
rem A window of its own, so that Ctrl+C does not end in "Terminate batch job (Y/N)?".
start "PatentMind" "%~dp0runtime\python.exe" -I -X utf8 "%~dp0app\launcher.py" %*
exit /b 0

:not_unpacked
chcp 65001 >nul
echo.
echo 還沒有解壓縮。
echo.
echo 請先關掉這個視窗，在 zip 檔上按右鍵，選「解壓縮全部」，
echo 再到解壓縮出來的資料夾裡點「啟動 PatentMind」。
echo.
pause
