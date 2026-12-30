@echo off
setlocal
cd /d "%~dp0"
echo AZBH: Validating the Python scripts...
py -m py_compile build_notion_import_pack.py prepare_azbh_inputs.py
if errorlevel 1 goto :failed

echo.
echo AZBH: Selecting the accepted local pipeline datasets (without changing originals)...
py prepare_azbh_inputs.py
if errorlevel 1 goto :failed

echo.
echo AZBH: Generating the complete offline Notion package...
cd /d "%~dp0notion_import_workspace\inputs"
py "%~dp0build_notion_import_pack.py"
if errorlevel 1 goto :failed

echo.
echo COMPLETE. Your import ZIP is at:
echo %~dp0notion_import_workspace\inputs\azbh_notion_complete_import_package.zip
echo.
pause
exit /b 0

:failed
echo.
echo The build stopped because validation failed. No Notion records were changed.
pause
exit /b 1
