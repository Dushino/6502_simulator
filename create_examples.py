#!/usr/bin/env python3
"""
Create example Atari executables for testing the simulator
"""

def create_atari_executable(filename, code, start_addr=0x1000):
    """Create an Atari .com/.exe file"""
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


# Example 1: Simple addition
# Loads two values, adds them together, stores result, and breaks
code1 = [
    0xA9, 0x10,  # LDA #$10   ; Load 16 into accumulator
    0x69, 0x20,  # ADC #$20   ; Add 32 (result: 48 = 0x30)
    0x85, 0x80,  # STA $80    ; Store result at address $80
    0x00,        # BRK        ; Break/halt
]
create_atari_executable('examples/add.com', code1)
print("Created examples/add.com - Simple addition (16 + 32 = 48)")

# Example 2: Loop counter
# Counts from 0 to 10
code2 = [
    0xA9, 0x00,  # LDA #$00   ; Initialize counter to 0
    0x85, 0x80,  # STA $80    ; Store at $80
    # Loop (at $1004):
    0xA5, 0x80,  # LDA $80    ; Load counter (at $1004)
    0x69, 0x01,  # ADC #$01   ; Increment (at $1006)
    0x85, 0x80,  # STA $80    ; Store back (at $1008)
    0xC9, 0x0A,  # CMP #$0A   ; Compare with 10 (at $100A)
    0xD0, 0xF6,  # BNE Loop   ; Branch back if not equal (at $100C, offset -10 = 0xF6 to get to $1004)
    0x00,        # BRK        ; Done
]
create_atari_executable('examples/loop.com', code2, 0x1000)
print("Created examples/loop.com - Loop that counts from 0 to 10")

# Example 3: Subroutine call
# Demonstrates JSR/RTS
code3 = [
    0x20, 0x0C, 0x10,  # JSR $100C  ; Call subroutine
    0xA9, 0xFF,        # LDA #$FF   ; This runs after return
    0x00,              # BRK
    # Padding to reach $100C
    0xEA, 0xEA, 0xEA, 0xEA, 0xEA, 0xEA,
    # Subroutine at $100C:
    0xA9, 0x42,        # LDA #$42   ; Load value
    0x85, 0x80,        # STA $80    ; Store it
    0x60,              # RTS        ; Return
]
create_atari_executable('examples/subroutine.com', code3, 0x1000)
print("Created examples/subroutine.com - Subroutine call example")

# Example 4: 65C02 specific features
# Uses BRA and STZ which are only in 65C02
code4 = [
    0xA9, 0xFF,  # LDA #$FF   ; Load FF
    0x64, 0x80,  # STZ $80    ; Store zero (65C02 only)
    0x80, 0x02,  # BRA +2     ; Branch always (65C02 only)
    0xA9, 0xAA,  # LDA #$AA   ; This gets skipped
    0x00,        # BRK
]
create_atari_executable('examples/65c02.com', code4, 0x1000)
print("Created examples/65c02.com - 65C02 specific instructions (STZ, BRA)")

# Example 5: Stack operations
code5 = [
    0xA9, 0x42,  # LDA #$42   ; Load value
    0x48,        # PHA        ; Push to stack
    0xA9, 0x00,  # LDA #$00   ; Clear accumulator
    0x68,        # PLA        ; Pull from stack
    0x85, 0x80,  # STA $80    ; Store (should be $42 again)
    0x00,        # BRK
]
create_atari_executable('examples/stack.com', code5, 0x1000)
print("Created examples/stack.com - Stack push/pop operations")

# Example 6: Invalid instruction (for testing error handling)
code6 = [
    0xA9, 0x42,  # LDA #$42   ; Valid instruction
    0x02,        # Invalid opcode on 6502
    0x00,        # BRK
]
create_atari_executable('examples/invalid.com', code6, 0x1000)
print("Created examples/invalid.com - Contains invalid instruction (for error testing)")

print("\nAll example files created successfully!")
