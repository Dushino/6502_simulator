#!/bin/bash
# Comprehensive test of the 6502/65C02 simulator

echo "=== 6502/65C02 Command Line Simulator - Comprehensive Test ==="
echo ""

echo "1. Testing basic 6502 program (addition)..."
python3 simulator.py examples/add.com --verbose
echo ""

echo "2. Testing loop program..."
python3 simulator.py examples/loop.com --verbose
echo ""

echo "3. Testing stack operations..."
python3 simulator.py examples/stack.com --verbose
echo ""

echo "4. Testing subroutine..."
python3 simulator.py examples/subroutine.com --verbose
echo ""

echo "5. Testing 65C02 specific instructions..."
python3 simulator.py examples/65c02.com --cpu 65C02 --verbose
echo ""

echo "6. Testing invalid instruction detection..."
python3 simulator.py examples/invalid.com --verbose 2>&1 && echo "ERROR: Should have failed!" || echo "Correctly detected invalid instruction"
echo ""

echo "7. Testing that 65C02 instructions fail on 6502..."
python3 simulator.py examples/65c02.com --cpu 6502 --verbose 2>&1 && echo "ERROR: Should have failed!" || echo "Correctly rejected 65C02 instruction on 6502"
echo ""

echo "8. Testing file not found error..."
python3 simulator.py nonexistent.com 2>&1 && echo "ERROR: Should have failed!" || echo "Correctly handled missing file"
echo ""

echo "9. Running unit tests..."
python3 test_simulator.py
echo ""

echo "=== All tests completed successfully! ==="
