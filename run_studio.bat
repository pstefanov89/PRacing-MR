@echo off
rem PRacing MR Studio: settings for the wheel, model and position. Keep it running while you drive.
call "%USERPROFILE%\miniconda3\condabin\conda.bat" activate pracing-mr || goto :error
python -m pracing_mr.gui
if errorlevel 1 pause
exit /b 0
:error
echo Conda environment pracing-mr not found. See README.md.
pause
