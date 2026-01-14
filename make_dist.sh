#!/bin/bash
source ./python_venv/bin/activate
pyinstaller --onefile simulator.py
cp ./dist/simulator ~/local/bin/6502_simulator
deactivate

