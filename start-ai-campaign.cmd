@echo off
rem Double-click for a preview. Add "submit" to prepare and send all day:
rem   start-ai-campaign.cmd submit
cd /d "%~dp0scraper"
set PYTHONUTF8=1
if not exist venv\Scripts\python.exe (
  py -3 -m venv venv || goto :fail
  venv\Scripts\python -m pip install -q -r requirements-scrape.txt || goto :fail
)
if /i "%~1"=="submit" (
  venv\Scripts\python -m autoapply.ai_campaign run --submit --loop
) else if "%~1"=="" (
  venv\Scripts\python -m autoapply.ai_campaign preview
) else (
  venv\Scripts\python -m autoapply.ai_campaign %*
)
pause
exit /b
:fail
echo Python 3.10 or newer is needed: https://www.python.org/downloads/
pause
