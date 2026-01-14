#!/bin/bash
# Test exit codes in bash

echo "Testing successful execution..."
python simulator.py examples/add.com
if [ $? -eq 0 ]; then
    echo "PASS: Exit code 0 for successful execution"
else
    echo "FAIL: Expected exit code 0, got $?"
fi

echo ""
echo "Testing failed execution..."
python simulator.py examples/invalid.com
if [ $? -eq 1 ]; then
    echo "PASS: Exit code 1 for failed execution"
else
    echo "FAIL: Expected exit code 1, got $?"
fi

echo ""
echo "All exit code tests completed!"
