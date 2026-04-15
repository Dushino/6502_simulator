@echo off
REM Test exit codes in DOS/batch

echo Testing successful execution...
python simulator.py --config config.example.json examples\add.com
if %ERRORLEVEL% EQU 0 (
    echo PASS: Exit code 0 for successful execution
) else (
    echo FAIL: Expected exit code 0, got %ERRORLEVEL%
)

echo.
echo Testing failed execution...
python simulator.py examples\invalid.com
if %ERRORLEVEL% EQU 1 (
    echo PASS: Exit code 1 for failed execution
) else (
    echo FAIL: Expected exit code 1, got %ERRORLEVEL%
)

echo.
echo All exit code tests completed!
