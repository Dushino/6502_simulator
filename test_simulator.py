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
    
    # Should set error flag
    import io
    from contextlib import redirect_stdout
    
    f = io.StringIO()
    with redirect_stdout(f):
        cpu.execute_instruction()
    output = f.getvalue()
    
    assert cpu.error, "Error flag should be set"
    assert not cpu.running, "CPU should stop running"
    assert "ERROR" in output, "Error message should be printed"
    assert "0x02" in output or "02" in output, "Opcode should be in error message"
    assert "0x1000" in output or "1000" in output, "Address should be in error message"
    print("  PASS")


def interrupt_cpu(program, irq_handler=(0x40,), nmi_handler=(0x40,), cpu_type="6502", irq=(), nmi=()):
    """CPU with a program at 0x1000, handlers at 0x2000 (IRQ) and 0x3000 (NMI) and their vectors"""
    cpu = CPU(Memory(), cpu_type)
    for start, code in ((0x1000, program), (0x2000, irq_handler), (0x3000, nmi_handler)):
        for i, value in enumerate(code):
            cpu.memory.write(start + i, value)
    cpu.memory.write_word(0xFFFE, 0x2000)
    cpu.memory.write_word(0xFFFA, 0x3000)
    cpu.reset(0x1000)
    cpu.schedule_interrupts(list(irq), list(nmi))
    return cpu


def run_quietly(cpu, max_cycles=10000):
    """Run the CPU and return what it prints"""
    import io
    from contextlib import redirect_stdout
    
    f = io.StringIO()
    with redirect_stdout(f):
        cpu.run(max_cycles)
    return f.getvalue()


def test_irq_stack_and_flags():
    """Test what an accepted IRQ does: stack, flags, cycles"""
    print("Test: IRQ - stack, flags and cycles...")
    for cpu_type, decimal in (("6502", True), ("65C02", False)):
        # SED, SEC, CLI, NOP, NOP, NOP, NOP
        cpu = interrupt_cpu([0xF8, 0x38, 0x58, 0xEA, 0xEA, 0xEA, 0xEA], cpu_type=cpu_type, irq=[7])
        for _ in range(4):
            cpu.execute_instruction()
        assert cpu.cycles == 8
        cpu.update_requests()
        cpu.accept_interrupt()
        assert cpu.pc == 0x2000, f"Expected the handler, PC=0x{cpu.pc:04X}"
        assert cpu.cycles == 15, f"Expected 7 cycles for the interrupt, got {cpu.cycles - 8}"
        assert cpu.sp == 0xFC, "Three bytes expected on the stack"
        assert cpu.memory.read_word(0x1FE) == 0x1004, "Wrong return address"
        saved = cpu.memory.read(0x1FD)
        assert saved == cpu.FLAG_U | cpu.FLAG_D | cpu.FLAG_C, f"Wrong flags on the stack: {saved:02X}"
        assert cpu.get_flag(cpu.FLAG_I), "I should be set in the handler"
        assert cpu.get_flag(cpu.FLAG_D) == decimal, f"D is wrong on the {cpu_type}"
        cpu.execute_instruction()  # RTI
        assert cpu.pc == 0x1004 and cpu.p == saved and cpu.sp == 0xFF, "RTI did not restore the state"
    print("  PASS")


def test_irq_waits_for_cli():
    """Test that an IRQ waits until it is enabled, and one instruction after CLI"""
    print("Test: IRQ waits for CLI...")
    # NOP, NOP, CLI, INX, INX, BRK; the handler stores X
    cpu = interrupt_cpu([0xEA, 0xEA, 0x58, 0xE8, 0xE8, 0x00], [0x86, 0x50, 0x40], irq=[1])
    cpu.memory.write(0x50, 0xFF)
    run_quietly(cpu)
    assert cpu.memory.read(0x50) == 1, f"Expected one INX before the IRQ, got {cpu.memory.read(0x50)}"
    assert cpu.x == 2 and not cpu.error and cpu.accepted["IRQ"] == 1
    # SEI does not stop an IRQ that came before it: CLI, NOP, SEI, INX, BRK
    cpu = interrupt_cpu([0x58, 0xEA, 0x78, 0xE8, 0x00], [0x86, 0x50, 0x40], irq=[5])
    cpu.memory.write(0x50, 0xFF)
    run_quietly(cpu)
    assert cpu.memory.read(0x50) == 0, "The IRQ should come right after SEI"
    assert cpu.get_flag(cpu.FLAG_I), "RTI should restore the flag I set by SEI"
    print("  PASS")


def test_nmi():
    """Test that an NMI ignores the flag I, has priority and interrupts an IRQ handler"""
    print("Test: NMI...")
    # (I = 1) NOP, NOP, BRK; the handler: INX, RTI
    cpu = interrupt_cpu([0xEA, 0xEA, 0x00], nmi_handler=[0xE8, 0x40], nmi=[2])
    run_quietly(cpu)
    assert cpu.x == 1 and not cpu.error and cpu.accepted == {"NMI": 1, "IRQ": 0}
    # both at once: the NMI handler runs first.  IRQ: STA $50 / RTI, NMI: LDA #7 / RTI
    cpu = interrupt_cpu([0x58, 0xEA, 0xEA, 0x00], [0x85, 0x50, 0x40], [0xA9, 0x07, 0x40], irq=[4], nmi=[4])
    run_quietly(cpu)
    assert cpu.memory.read(0x50) == 7, "The NMI should have priority"
    # an NMI during the IRQ handler (NOP, NOP, LDA $50, STA $51, RTI; NMI: INC $50, RTI)
    cpu = interrupt_cpu([0x58, 0xEA, 0xEA, 0x00], [0xEA, 0xEA, 0xA5, 0x50, 0x85, 0x51, 0x40],
                        [0xE6, 0x50, 0x40], irq=[4], nmi=[12])
    run_quietly(cpu)
    assert cpu.memory.read(0x51) == 1 and cpu.sp == 0xFF and not cpu.error
    print("  PASS")


def test_every_request_accepted_once():
    """Test several requests, also at the same time"""
    print("Test: several requests...")
    # CLI, JMP *; the handler: INC $50, RTI
    cpu = interrupt_cpu([0x58, 0x4C, 0x01, 0x10], [0xE6, 0x50, 0x40], irq=[900, 100, 100, 101, 5000])
    output = run_quietly(cpu)
    assert cpu.memory.read(0x50) == 5, f"Expected 5 interrupts, got {cpu.memory.read(0x50)}"
    assert cpu.cycles > 5000 and not cpu.error
    assert "5 IRQ, 0 NMI" in output and "JMP * detected" in output
    print("  PASS")


def test_waiting_program():
    """Test JMP * and WAI with and without interrupts"""
    print("Test: JMP * and WAI wait for interrupts...")
    # JMP * without interrupts ends the program at once
    cpu = interrupt_cpu([0x58, 0x4C, 0x01, 0x10])
    assert "JMP * detected" in run_quietly(cpu) and cpu.cycles == 5
    # ... an IRQ that can never be accepted does not prolong it
    cpu = interrupt_cpu([0x4C, 0x00, 0x10], irq=[100])
    assert "ERROR: 1 IRQ not accepted" in run_quietly(cpu) and cpu.error
    # ... but an NMI does: INX, RTI
    cpu = interrupt_cpu([0x4C, 0x00, 0x10], nmi_handler=[0xE8, 0x40], nmi=[100, 200])
    run_quietly(cpu)
    assert cpu.x == 2 and cpu.cycles >= 200 and not cpu.error
    # WAI: CLI, WAI, STX $50, BRK; the handler: INX, RTI
    cpu = interrupt_cpu([0x58, 0xCB, 0x86, 0x50, 0x00], [0xE8, 0x40], cpu_type="65C02", irq=[300])
    run_quietly(cpu)
    assert cpu.memory.read(0x50) == 1 and cpu.cycles > 300 and not cpu.error
    # WAI with I = 1: the program continues without the handler, the IRQ waits for CLI
    cpu = interrupt_cpu([0xCB, 0x86, 0x50, 0x58, 0xEA, 0x00], [0xE8, 0x40], cpu_type="65C02", irq=[300])
    cpu.memory.write(0x50, 0xFF)
    run_quietly(cpu)
    assert cpu.memory.read(0x50) == 0 and cpu.x == 1 and not cpu.error
    # WAI and nothing is coming: the end, as without interrupts
    cpu = interrupt_cpu([0xCB, 0xE8, 0x00], cpu_type="65C02")
    run_quietly(cpu)
    assert cpu.x == 0 and not cpu.error
    print("  PASS")


def test_interrupt_errors():
    """Test requests that are not accepted and a missing vector"""
    print("Test: interrupt errors...")
    # the program ends before the request
    cpu = interrupt_cpu([0x58, 0xEA, 0x00], irq=[1000])
    assert "ended before cycle 1000" in run_quietly(cpu) and cpu.error
    # interrupts are disabled all the time
    cpu = interrupt_cpu([0xEA, 0xEA, 0xEA, 0x00], irq=[2, 4])
    output = run_quietly(cpu)
    assert "ERROR: 2 IRQ not accepted: interrupts are disabled" in output and cpu.error
    # the program did not set the vector
    cpu = interrupt_cpu([0x58, 0xEA, 0xEA, 0x00], irq=[2])
    cpu.memory.write_word(0xFFFE, 0)
    assert "vector at 0xFFFE is not set" in run_quietly(cpu) and cpu.error
    # max_cycles still ends everything
    cpu = interrupt_cpu([0x58, 0x4C, 0x01, 0x10], irq=[100000])
    assert "Maximum cycles" in run_quietly(cpu, 500) and cpu.error
    print("  PASS")


def test_interrupt_options():
    """Test --irq, --nmi and the configuration file"""
    print("Test: interrupt options...")
    import json
    import subprocess
    simulator = os.path.join(os.path.dirname(os.path.abspath(__file__)), "simulator.py")
    # set both vectors to the handler, CLI, JMP *; the handler at 0x1018: INC $50, RTI
    code = [0xA9, 0x18, 0x8D, 0xFE, 0xFF, 0x8D, 0xFA, 0xFF, 0xA9, 0x10, 0x8D, 0xFF, 0xFF, 0x8D, 0xFB, 0xFF,
            0x58, 0x4C, 0x11, 0x10, 0x00, 0x00, 0x00, 0x00, 0xE6, 0x50, 0x40]
    with tempfile.TemporaryDirectory() as work:
        program, config = os.path.join(work, "t.com"), os.path.join(work, "t.json")
        create_test_binary(program, code)
        
        def simulate(settings, *options):
            """Exit code and output of the simulator"""
            with open(config, "w") as f:
                json.dump({"max_cycles": 10000, "dump_memory": ["0x50-0x50"], **settings}, f)
            result = subprocess.run([sys.executable, simulator, "--config", config, *options, program],
                                    capture_output=True, text=True)
            return result.returncode, result.stdout
        
        for settings, options, count in (
                ({}, [], 0), ({"irq": 200}, [], 1), ({"irq": [200, 300], "nmi": [250]}, [], 3),
                ({}, ["--irq", "200", "--nmi", "210", "--nmi", "400"], 3),
                ({"irq": [200, 300], "nmi": 250}, ["--irq", "500"], 2)):   # the command line replaces irq only
            code, output = simulate(settings, *options)
            assert code == 0 and output.rstrip().endswith(f"{count:02X}"), f"{settings} {options}: {output}"
        for value in (-1, "200", [1.5], True):
            code, output = simulate({"irq": value})
            assert code == 1 and "Invalid number of cycles for irq" in output, f"{value!r} accepted"
        code, output = simulate({}, "--nmi", "20000")
        assert code == 1 and "Maximum cycles" in output
    print("  PASS")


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
        test_irq_stack_and_flags,
        test_irq_waits_for_cli,
        test_nmi,
        test_every_request_accepted_once,
        test_waiting_program,
        test_interrupt_errors,
        test_interrupt_options,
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
