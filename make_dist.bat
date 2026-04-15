pyinstaller --onefile simulator.py
REM Copy built executable to a per-user local bin directory if desired.
REM Uncomment or change DESTINATION for your own environment.
REM set "DESTINATION=%USERPROFILE%\local\bin\6502_simulator.exe"
REM copy dist\simulator.exe "%DESTINATION%"
