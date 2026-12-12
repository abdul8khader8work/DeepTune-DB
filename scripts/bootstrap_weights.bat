@echo off
rem DeepTune bootstrap: fetch the pre-trained GATv2 weights for the demo (Windows).
rem
rem The checkpoint and its ONNX export are build artifacts, so they are published
rem as release assets instead of being committed (see .gitignore).
rem
rem Usage:
rem   scripts\bootstrap_weights.bat
rem
rem Environment overrides:
rem   WEIGHTS_DIR    destination directory (default: packages\ml-engine\weights)
rem   RELEASE_BASE   release download base URL
rem   FORCE=1        re-download even when both files are present
rem
rem Exits 0 when both artifacts are present and intact. Exits 1 when the download
rem fails, leaving no partial file behind; the API then serves the heuristic
rem fallback, which is the documented degradation path.

setlocal EnableExtensions

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "ROOT=%%~fI"

if not defined WEIGHTS_DIR set "WEIGHTS_DIR=%ROOT%\packages\ml-engine\weights"
if not defined RELEASE_BASE set "RELEASE_BASE=https://github.com/abdul8khader8work/DeepTune-DB/releases/download/v1.0"
if not defined FORCE set "FORCE=0"

set "PT_NAME=demo-final.pt"
set "ONNX_NAME=demo-final.onnx"
set "PT_SHA256=073e58597a4b330dc684636717c3bd1a00c3dd2e7f9805459389ee3f41ef331c"
set "ONNX_SHA256=56185541860ec096df12b3b5782a2c75fa4530a479b704e0c35347698fcc1865"

where curl.exe >nul 2>&1
if errorlevel 1 (
    echo ERROR: curl.exe not found. Windows 10 1803+ ships it as C:\Windows\System32\curl.exe.
    echo        Without it, train the checkpoint locally:
    echo          cd packages\ml-engine ^&^& make ml-train-full ^&^& make ml-export
    exit /b 1
)

set "NEED=0"
if /i "%FORCE%"=="1" (
    set "NEED=1"
) else (
    if not exist "%WEIGHTS_DIR%\%PT_NAME%" set "NEED=1"
    if not exist "%WEIGHTS_DIR%\%ONNX_NAME%" set "NEED=1"
)

if "%NEED%"=="0" (
    echo GNN weights found in "%WEIGHTS_DIR%" - skipping download.
    for %%F in ("%WEIGHTS_DIR%\%PT_NAME%" "%WEIGHTS_DIR%\%ONNX_NAME%") do echo   %%~nxF %%~zF bytes
    exit /b 0
)

if not exist "%WEIGHTS_DIR%" mkdir "%WEIGHTS_DIR%"

set "FAILED=0"
call :download "%PT_NAME%" "%PT_SHA256%"
if errorlevel 1 set "FAILED=1"
if "%FAILED%"=="0" (
    call :download "%ONNX_NAME%" "%ONNX_SHA256%"
    if errorlevel 1 set "FAILED=1"
)

if not "%FAILED%"=="0" goto :failed
if not exist "%WEIGHTS_DIR%\%PT_NAME%" goto :failed
if not exist "%WEIGHTS_DIR%\%ONNX_NAME%" goto :failed

echo.
echo GNN weights ready in "%WEIGHTS_DIR%".
echo Restart the API container if it was already running: docker compose restart api
exit /b 0

:failed
echo.
echo GNN weights are unavailable. The API will run in heuristic mode.
echo Train the checkpoint locally instead:
echo   cd packages\ml-engine ^&^& make ml-train-full ^&^& make ml-export
exit /b 1

:download
rem %1 = file name, %2 = expected sha256
setlocal EnableDelayedExpansion
set "NAME=%~1"
set "EXPECTED=%~2"
set "DEST=%WEIGHTS_DIR%\%NAME%"
if /i not "%FORCE%"=="1" (
    if exist "!DEST!" (
        echo   !NAME! already present
        endlocal & exit /b 0
    )
)
echo Downloading !NAME! ...
curl.exe -fL --retry 3 --retry-delay 2 -o "!DEST!.part" "%RELEASE_BASE%/!NAME!"
if errorlevel 1 (
    echo ERROR: could not download !NAME! from %RELEASE_BASE%
    del /q "!DEST!" "!DEST!.part" 2>nul
    endlocal & exit /b 1
)
move /y "!DEST!.part" "!DEST!" >nul
call :sha256 "!DEST!" ACTUAL
if /i not "!ACTUAL!"=="!EXPECTED!" (
    echo ERROR: checksum mismatch for !NAME!
    echo   expected !EXPECTED!
    echo   actual   !ACTUAL!
    del /q "!DEST!" 2>nul
    endlocal & exit /b 1
)
for %%S in ("!DEST!") do echo   !NAME! ok ^(%%~zS bytes^)
endlocal & exit /b 0

:sha256
rem %1 = file, %2 = variable that receives the lowercase digest
setlocal EnableDelayedExpansion
set "H="
for /f "delims=" %%H in ('certutil -hashfile "%~1" SHA256 ^| findstr /i /r /c:"^[0-9a-f][0-9a-f]*$"') do (
    if not defined H set "H=%%H"
)
set "H=!H: =!"
endlocal & set "%~2=%H%"
exit /b 0
