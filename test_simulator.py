#!/usr/bin/env python3
"""
Simple tests for 6502/65C02 simulator
"""

import os
import sys
import tempfile

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from simulator import Memory, CPU, load_atari_executable


def create_test_binary(filename, code, start_addr=0x1000):
    """Create a simple Atari executable for testing"""
    with open(filename, 'wb') as f:
        # Write header
        f.write(bytes([0xFF, 0xFF]))
        # Write start address
        f.write(bytes([start_addr & 0xFF, (start_addr >> 8) & 0xFF]))
        # Write end address
        end_addr = start_addr + len(code) - 1
        f.write(bytes([end_addr & 0xFF, (end_addr >> 8) & 0xFF]))
        # Write code
        f.write(bytes(code))


def test_basic_load():
    """Test loading an Atari executable"""
    print("Test: Basic file loading...")
    memory = Memory()
    
    with tempfile.NamedTemporaryFile(suffix='.com', delete=False) as f:
        test_file = f.name
    
    try:
        # Create a simple program: LDA #$42, BRK
        code = [0xA9, 0x42, 0x00]
        create_test_binary(test_file, code, 0x1000)
        
        start_addr = load_atari_executable(test_file, memory)
        assert start_addr == 0x1000, f"Expected start address 0x1000, got 0x{start_addr:04X}"
        assert memory.read(0x1000) == 0xA9, "Memory not loaded correctly"
        assert memory.read(0x1001) == 0x42, "Memory not loaded correctly"
        assert memory.read(0x1002) == 0x00, "Memory not loaded correctly"
        print("  PASS")
    finally:
        os.unlink(test_file)


def test_lda_immediate():
    """Test LDA immediate"""
    print("Test: LDA immediate...")
    memory = Memory()
    cpu = CPU(memory, "6502")
    
    # LDA #$42
    memory.write(0x1000, 0xA9)
    memory.write(0x1001, 0x42)
    memory.write(0x1002, 0x00)  # BRK
    
    cpu.reset(0x1000)
    cpu.execute_instruction()
    
    assert cpu.a == 0x42, f"Expected A=0x42, got A=0x{cpu.a:02X}"
    assert not cpu.get_flag(cpu.FLAG_Z), "Zero flag should not be set"
    assert not cpu.get_flag(cpu.FLAG_N), "Negative flag should not be set"
    print("  PASS")


def test_adc():
    """Test ADC"""
    print("Test: ADC...")
    memory = Memory()
    cpu = CPU(memory, "6502")
    
    # LDA #$10, ADC #$20
    memory.write(0x1000, 0xA9)  # LDA #$10
    memory.write(0x1001, 0x10)
    memory.write(0x1002, 0x69)  # ADC #$20
    memory.write(0x1003, 0x20)
    memory.write(0x1004, 0x00)  # BRK
    
    cpu.reset(0x1000)
    cpu.execute_instruction()  # LDA
    cpu.execute_instruction()  # ADC
    
    assert cpu.a == 0x30, f"Expected A=0x30, got A=0x{cpu.a:02X}"
    print("  PASS")


def test_compare():
    """Test CMP"""
    print("Test: CMP...")
    memory = Memory()
    cpu = CPU(memory, "6502")
    
    # LDA #$42, CMP #$42
    memory.write(0x1000, 0xA9)  # LDA #$42
    memory.write(0x1001, 0x42)
    memory.write(0x1002, 0xC9)  # CMP #$42
    memory.write(0x1003, 0x42)
    memory.write(0x1004, 0x00)  # BRK
    
    cpu.reset(0x1000)
    cpu.execute_instruction()  # LDA
    cpu.execute_instruction()  # CMP
    
    assert cpu.get_flag(cpu.FLAG_Z), "Zero flag should be set (equal)"
    assert cpu.get_flag(cpu.FLAG_C), "Carry flag should be set (>=)"
    print("  PASS")


def test_branch():
    """Test BEQ branch"""
    print("Test: BEQ branch...")
    memory = Memory()
    cpu = CPU(memory, "6502")
    
    # LDA #$00, BEQ +2, LDA #$FF
    memory.write(0x1000, 0xA9)  # LDA #$00
    memory.write(0x1001, 0x00)
    memory.write(0x1002, 0xF0)  # BEQ +2
    memory.write(0x1003, 0x02)
    memory.write(0x1004, 0xA9)  # LDA #$FF (should be skipped)
    memory.write(0x1005, 0xFF)
    memory.write(0x1006, 0x00)  # BRK
    
    cpu.reset(0x1000)
    cpu.execute_instruction()  # LDA
    cpu.execute_instruction()  # BEQ
    
    assert cpu.pc == 0x1006, f"Expected PC=0x1006, got PC=0x{cpu.pc:04X}"
    assert cpu.a == 0x00, f"Expected A=0x00, got A=0x{cpu.a:02X}"
    print("  PASS")


def test_stack():
    """Test stack operations"""
    print("Test: Stack operations...")
    memory = Memory()
    cpu = CPU(memory, "6502")
    
    # LDA #$42, PHA, LDA #$00, PLA
    memory.write(0x1000, 0xA9)  # LDA #$42
    memory.write(0x1001, 0x42)
    memory.write(0x1002, 0x48)  # PHA
    memory.write(0x1003, 0xA9)  # LDA #$00
    memory.write(0x1004, 0x00)
    memory.write(0x1005, 0x68)  # PLA
    memory.write(0x1006, 0x00)  # BRK
    
    cpu.reset(0x1000)
    cpu.execute_instruction()  # LDA #$42
    initial_sp = cpu.sp
    cpu.execute_instruction()  # PHA
    assert cpu.sp == (initial_sp - 1) & 0xFF, "SP should decrease"
    cpu.execute_instruction()  # LDA #$00
    assert cpu.a == 0x00, "A should be 0"
    cpu.execute_instruction()  # PLA
    assert cpu.a == 0x42, "A should be restored to 0x42"
    assert cpu.sp == initial_sp, "SP should be restored"
    print("  PASS")


def test_65c02_bra():
    """Test 65C02 BRA instruction"""
    print("Test: 65C02 BRA instruction...")
    memory = Memory()
    cpu = CPU(memory, "65C02")
    
    # BRA +2, LDA #$FF
    memory.write(0x1000, 0x80)  # BRA +2
    memory.write(0x1001, 0x02)
    memory.write(0x1002, 0xA9)  # LDA #$FF (should be skipped)
    memory.write(0x1003, 0xFF)
    memory.write(0x1004, 0x00)  # BRK
    
    cpu.reset(0x1000)
    cpu.execute_instruction()  # BRA
    
    assert cpu.pc == 0x1004, f"Expected PC=0x1004, got PC=0x{cpu.pc:04X}"
    print("  PASS")


def test_65c02_stz():
    """Test 65C02 STZ instruction"""
    print("Test: 65C02 STZ instruction...")
    memory = Memory()
    cpu = CPU(memory, "65C02")
    
    # STZ $50
    memory.write(0x1000, 0x64)  # STZ $50
    memory.write(0x1001, 0x50)
    memory.write(0x1002, 0x00)  # BRK
    
    # Set some value first
    memory.write(0x50, 0xFF)
    
    cpu.reset(0x1000)
    cpu.execute_instruction()  # STZ
    
    assert memory.read(0x50) == 0x00, f"Expected memory[0x50]=0x00, got 0x{memory.read(0x50):02X}"
    print("  PASS")


def test_invalid_instruction():
    """Test invalid instruction detection"""
    print("Test: Invalid instruction detection...")
    memory = Memory()
    cpu = CPU(memory, "6502")
    
    # Use an invalid opcode (0x02 is not valid on 6502)
    memory.write(0x1000, 0x02)
    
    cpu.reset(0x1000)
    
    # Should exit with error
    import io
    from contextlib import redirect_stdout
    
    old_exit = sys.exit
    exit_called = False
    exit_code = None
    
    def mock_exit(code=0):
        nonlocal exit_called, exit_code
        exit_called = True
        exit_code = code
    
    sys.exit = mock_exit
    
    try:
        f = io.StringIO()
        with redirect_stdout(f):
            cpu.execute_instruction()
        output = f.getvalue()
        
        assert exit_called, "sys.exit should have been called"
        assert "ERROR" in output, "Error message should be printed"
        assert "0x02" in output or "02" in output, "Opcode should be in error message"
        assert "0x1000" in output or "1000" in output, "Address should be in error message"
        print("  PASS")
    finally:
        sys.exit = old_exit


def run_all_tests():
    """Run all tests"""
    print("Running simulator tests...\n")
    
    tests = [
        test_basic_load,
        test_lda_immediate,
        test_adc,
        test_compare,
        test_branch,
        test_stack,
        test_65c02_bra,
        test_65c02_stz,
        test_invalid_instruction,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            print(f"  FAIL: {e}")
            failed += 1
    
    print(f"\n{passed} tests passed, {failed} tests failed")
    return failed == 0


if __name__ == '__main__':
    success = run_all_tests()
    sys.exit(0 if success else 1)
