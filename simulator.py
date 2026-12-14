#!/usr/bin/env python3
"""
6502/65C02 Command Line Simulator
Emulates minimal system with CPU 6502 or WDC 65C02
"""

import sys
import argparse
import json
from typing import Optional, Dict, Any, List


class Memory:
    """64KB address space"""
    def __init__(self):
        self.ram = bytearray(65536)
    
    def read(self, address: int) -> int:
        """Read byte from memory"""
        return self.ram[address & 0xFFFF]
    
    def write(self, address: int, value: int) -> None:
        """Write byte to memory"""
        self.ram[address & 0xFFFF] = value & 0xFF
    
    def read_word(self, address: int) -> int:
        """Read 16-bit word (little endian)"""
        low = self.read(address)
        high = self.read(address + 1)
        return (high << 8) | low
    
    def write_word(self, address: int, value: int) -> None:
        """Write 16-bit word (little endian)"""
        self.write(address, value & 0xFF)
        self.write(address + 1, (value >> 8) & 0xFF)


class CPU:
    """6502/65C02 CPU emulator"""
    
    # Status flag bits
    FLAG_C = 0x01  # Carry
    FLAG_Z = 0x02  # Zero
    FLAG_I = 0x04  # Interrupt Disable
    FLAG_D = 0x08  # Decimal Mode
    FLAG_B = 0x10  # Break Command
    FLAG_U = 0x20  # Unused (always 1)
    FLAG_V = 0x40  # Overflow
    FLAG_N = 0x80  # Negative
    
    # Addresses of the interrupt vectors
    VECTORS = {"NMI": 0xFFFA, "IRQ": 0xFFFE}
    
    # CLI, SEI and PLP: the changed flag I has an effect one instruction later
    DELAYED_I = (0x58, 0x78, 0x28)
    
    def __init__(self, memory: Memory, cpu_type: str = "6502"):
        self.memory = memory
        self.cpu_type = cpu_type  # "6502" or "65C02"
        
        # Registers
        self.a = 0    # Accumulator
        self.x = 0    # X index register
        self.y = 0    # Y index register
        self.pc = 0   # Program counter
        self.sp = 0xFF # Stack pointer
        self.p = self.FLAG_U | self.FLAG_I  # Processor status
        
        self.cycles = 0
        self.running = True
        self.error = False  # Track if execution failed
        self.halt_reason = ""  # Track why CPU halted

        # Interrupts: cycles at which they will be requested, number of requests that wait for
        # the CPU, number of accepted ones
        self.scheduled: Dict[str, List[int]] = {"NMI": [], "IRQ": []}
        self.pending = {"NMI": 0, "IRQ": 0}
        self.accepted = {"NMI": 0, "IRQ": 0}
        self.irq_masked = True  # Flag I as the CPU sees it when it decides about an IRQ

        # Tables of the instructions of this CPU; built once, because every instruction needs them
        self.instructions = self.get_instruction_map()
        self.opcode_cycles = self.get_cycles_map()

        # prepare for running with no program loaded
        self.memory.write_word(0xFFFC, 0x8000)
        self.memory.write(0x8000, 0x00)  # BRK instruction at reset vector

        
    def reset(self, start_address: Optional[int] = None):
        """Reset CPU"""
        self.a = 0
        self.x = 0
        self.y = 0
        self.sp = 0xFF
        self.p = self.FLAG_U | self.FLAG_I
        self.cycles = 0
        self.irq_masked = True
        
        if start_address is not None:
            self.pc = start_address
        else:
            # Read reset vector at 0xFFFC
            self.pc = self.memory.read_word(0xFFFC)
    
    def set_flag(self, flag: int, value: bool):
        """Set or clear a status flag"""
        if value:
            self.p |= flag
        else:
            self.p &= ~flag
    
    def get_flag(self, flag: int) -> bool:
        """Get status flag value"""
        return bool(self.p & flag)
    
    def update_nz(self, value: int):
        """Update N and Z flags based on value"""
        value &= 0xFF
        self.set_flag(self.FLAG_Z, value == 0)
        self.set_flag(self.FLAG_N, bool(value & 0x80))
    
    def push(self, value: int):
        """Push byte to stack"""
        self.memory.write(0x100 + self.sp, value & 0xFF)
        self.sp = (self.sp - 1) & 0xFF
    
    def push_word(self, value: int):
        """Push word to stack (high byte first)"""
        self.push((value >> 8) & 0xFF)
        self.push(value & 0xFF)
    
    def pop(self) -> int:
        """Pop byte from stack"""
        self.sp = (self.sp + 1) & 0xFF
        return self.memory.read(0x100 + self.sp)
    
    def pop_word(self) -> int:
        """Pop word from stack (low byte first)"""
        low = self.pop()
        high = self.pop()
        return (high << 8) | low
    
    def fetch_byte(self) -> int:
        """Fetch byte at PC and increment"""
        byte = self.memory.read(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        return byte
    
    def fetch_word(self) -> int:
        """Fetch word at PC and increment"""
        low = self.fetch_byte()
        high = self.fetch_byte()
        return (high << 8) | low
    
    def invalid_instruction(self, opcode: int, address: int):
        """Handle invalid instruction"""
        print(f"ERROR: Invalid instruction 0x{opcode:02X} at address 0x{address:04X}")
        self.running = False
        self.error = True
    
    def execute_instruction(self):
        """Fetch and execute one instruction"""
        instruction_pc = self.pc
        opcode = self.fetch_byte()
        masked = self.get_flag(self.FLAG_I)
        
        # Add base cycle count for this opcode
        self.cycles += self.opcode_cycles.get(opcode, 2)  # Default to 2 cycles
        
        if opcode in self.instructions:
            self.instructions[opcode]()
        else:
            self.invalid_instruction(opcode, instruction_pc)
        
        self.irq_masked = masked if opcode in self.DELAYED_I else self.get_flag(self.FLAG_I)
    
    def schedule_interrupts(self, irq: List[int], nmi: List[int]):
        """Request interrupts at the given numbers of cycles from the start.
        
        The CPU accepts every request once, as soon as it can: an NMI after the running
        instruction, an IRQ when the flag I is clear, too. Until then the request waits.
        """
        self.scheduled = {"NMI": sorted(nmi), "IRQ": sorted(irq)}
    
    def update_requests(self):
        """Request the interrupts whose time has come"""
        for kind, times in self.scheduled.items():
            while times and times[0] <= self.cycles:
                times.pop(0)
                self.pending[kind] += 1
    
    def accept_interrupt(self):
        """Start the handler of a waiting interrupt; an NMI has priority"""
        if self.pending["NMI"]:
            kind = "NMI"
        elif self.pending["IRQ"] and not self.irq_masked:
            kind = "IRQ"
        else:
            return
        vector = self.VECTORS[kind]
        handler = self.memory.read_word(vector)
        if handler == 0:
            print(f"ERROR: {kind} at cycle {self.cycles}, but the vector at 0x{vector:04X} is not set")
            self.running = False
            self.error = True
            return
        self.pending[kind] -= 1
        self.accepted[kind] += 1
        self.push_word(self.pc)
        self.push((self.p | self.FLAG_U) & ~self.FLAG_B)
        self.set_flag(self.FLAG_I, True)
        # The 6502 does not change the decimal mode
        if self.cpu_type == "65C02":
            self.set_flag(self.FLAG_D, False)
        self.irq_masked = True
        self.pc = handler
        self.cycles += 7
    
    def wait_for_interrupt(self, masked_irq: bool) -> bool:
        """The program waits (WAI, JMP *): let the time pass until the next interrupt.
        
        masked_irq: an IRQ ends the waiting even when the flag I is set.
        Returns False when no interrupt can end the waiting.
        """
        kinds = ["NMI"]
        if masked_irq or not self.get_flag(self.FLAG_I):
            kinds.append("IRQ")
        if any(self.pending[kind] for kind in kinds):
            return True
        times = [self.scheduled[kind][0] for kind in kinds if self.scheduled[kind]]
        if not times:
            return False
        self.cycles = max(self.cycles, min(times))
        return True
    
    def check_interrupts_accepted(self):
        """Every requested interrupt must have been accepted before the end of the program"""
        for kind in ("IRQ", "NMI"):
            missing = self.pending[kind] + len(self.scheduled[kind])
            if not missing:
                continue
            if self.pending[kind]:
                reason = "interrupts are disabled (flag I)" if self.irq_masked and kind == "IRQ" else "the program ended"
            else:
                reason = f"the program ended before cycle {self.scheduled[kind][0]}"
            print(f"ERROR: {missing} {kind} not accepted: {reason}")
            self.error = True
    
    def get_cycles_map(self) -> Dict[int, int]:
        """Get the table of base cycle counts of the opcodes.

        These counts are approximate for simulation. Extra cycles from
        conditional branch penalties and page boundary crossings are not
        modeled exactly, so the reported cycle total is primarily a stop
        condition/progress metric rather than exact 6502 timing.
        """
        # Basic cycle counts for common patterns
        # Most instructions: imm=2, zp=3, zp,x/y=4, abs=4, abs,x/y=4+, (ind,x)=6, (ind),y=5+
        
        cycles_map = {
            # ADC
            0x69: 2, 0x65: 3, 0x75: 4, 0x6D: 4, 0x7D: 4, 0x79: 4, 0x61: 6, 0x71: 5,
            # AND
            0x29: 2, 0x25: 3, 0x35: 4, 0x2D: 4, 0x3D: 4, 0x39: 4, 0x21: 6, 0x31: 5,
            # ASL
            0x0A: 2, 0x06: 5, 0x16: 6, 0x0E: 6, 0x1E: 7,
            # Branch instructions
            0x10: 2, 0x30: 2, 0x50: 2, 0x70: 2, 0x90: 2, 0xB0: 2, 0xD0: 2, 0xF0: 2,
            # BIT
            0x24: 3, 0x2C: 4,
            # BRK
            0x00: 7,
            # CLC, CLD, CLI, CLV, SEC, SED, SEI
            0x18: 2, 0xD8: 2, 0x58: 2, 0xB8: 2, 0x38: 2, 0xF8: 2, 0x78: 2,
            # CMP
            0xC9: 2, 0xC5: 3, 0xD5: 4, 0xCD: 4, 0xDD: 4, 0xD9: 4, 0xC1: 6, 0xD1: 5,
            # CPX
            0xE0: 2, 0xE4: 3, 0xEC: 4,
            # CPY
            0xC0: 2, 0xC4: 3, 0xCC: 4,
            # DEC
            0xC6: 5, 0xD6: 6, 0xCE: 6, 0xDE: 7,
            # DEX, DEY
            0xCA: 2, 0x88: 2,
            # EOR
            0x49: 2, 0x45: 3, 0x55: 4, 0x4D: 4, 0x5D: 4, 0x59: 4, 0x41: 6, 0x51: 5,
            # INC
            0xE6: 5, 0xF6: 6, 0xEE: 6, 0xFE: 7,
            # INX, INY
            0xE8: 2, 0xC8: 2,
            # JMP
            0x4C: 3, 0x6C: 5 if self.cpu_type == "6502" else 6,
            # JSR
            0x20: 6,
            # LDA
            0xA9: 2, 0xA5: 3, 0xB5: 4, 0xAD: 4, 0xBD: 4, 0xB9: 4, 0xA1: 6, 0xB1: 5,
            # LDX
            0xA2: 2, 0xA6: 3, 0xB6: 4, 0xAE: 4, 0xBE: 4,
            # LDY
            0xA0: 2, 0xA4: 3, 0xB4: 4, 0xAC: 4, 0xBC: 4,
            # LSR
            0x4A: 2, 0x46: 5, 0x56: 6, 0x4E: 6, 0x5E: 7,
            # NOP
            0xEA: 2,
            # ORA
            0x09: 2, 0x05: 3, 0x15: 4, 0x0D: 4, 0x1D: 4, 0x19: 4, 0x01: 6, 0x11: 5,
            # PHA, PHP
            0x48: 3, 0x08: 3,
            # PLA, PLP
            0x68: 4, 0x28: 4,
            # ROL
            0x2A: 2, 0x26: 5, 0x36: 6, 0x2E: 6, 0x3E: 7,
            # ROR
            0x6A: 2, 0x66: 5, 0x76: 6, 0x6E: 6, 0x7E: 7,
            # RTI, RTS
            0x40: 6, 0x60: 6,
            # SBC
            0xE9: 2, 0xE5: 3, 0xF5: 4, 0xED: 4, 0xFD: 4, 0xF9: 4, 0xE1: 6, 0xF1: 5,
            # STA
            0x85: 3, 0x95: 4, 0x8D: 4, 0x9D: 5, 0x99: 5, 0x81: 6, 0x91: 6,
            # STX
            0x86: 3, 0x96: 4, 0x8E: 4,
            # STY
            0x84: 3, 0x94: 4, 0x8C: 4,
            # TAX, TAY, TSX, TXA, TXS, TYA
            0xAA: 2, 0xA8: 2, 0xBA: 2, 0x8A: 2, 0x9A: 2, 0x98: 2,
        }
        
        # Add 65C02 specific cycles
        if self.cpu_type == "65C02":
            c02_cycles = {
                # BRA
                0x80: 3,
                # PHX, PHY, PLX, PLY
                0xDA: 3, 0x5A: 3, 0xFA: 4, 0x7A: 4,
                # STZ
                0x64: 3, 0x74: 4, 0x9C: 4, 0x9E: 5,
                # TRB, TSB
                0x14: 5, 0x1C: 6, 0x04: 5, 0x0C: 6,
                # BIT imm and indexed
                0x89: 2, 0x34: 4, 0x3C: 4,
                # JMP indexed indirect
                0x7C: 6,
                # INA, DEA
                0x1A: 2, 0x3A: 2,
                # Zero page indirect
                0x72: 5, 0x32: 5, 0xD2: 5, 0x52: 5, 0xB2: 5, 0x12: 5, 0xF2: 5, 0x92: 5,
                # BBR/BBS
                0x0F: 5, 0x1F: 5, 0x2F: 5, 0x3F: 5, 0x4F: 5, 0x5F: 5, 0x6F: 5, 0x7F: 5,
                0x8F: 5, 0x9F: 5, 0xAF: 5, 0xBF: 5, 0xCF: 5, 0xDF: 5, 0xEF: 5, 0xFF: 5,
                # RMB/SMB
                0x07: 5, 0x17: 5, 0x27: 5, 0x37: 5, 0x47: 5, 0x57: 5, 0x67: 5, 0x77: 5,
                0x87: 5, 0x97: 5, 0xA7: 5, 0xB7: 5, 0xC7: 5, 0xD7: 5, 0xE7: 5, 0xF7: 5,
                # STP, WAI
                0xDB: 3, 0xCB: 3,
            }
            cycles_map.update(c02_cycles)
        
        return cycles_map
    
    def get_instruction_map(self):
        """Get instruction dispatch table"""
        # This will be a large dictionary mapping opcodes to methods
        inst = {
            # ADC - Add with Carry
            0x69: lambda: self.adc(self.immediate()),
            0x65: lambda: self.adc(self.zeropage()),
            0x75: lambda: self.adc(self.zeropage_x()),
            0x6D: lambda: self.adc(self.absolute()),
            0x7D: lambda: self.adc(self.absolute_x()),
            0x79: lambda: self.adc(self.absolute_y()),
            0x61: lambda: self.adc(self.indexed_indirect()),
            0x71: lambda: self.adc(self.indirect_indexed()),
            
            # AND - Logical AND
            0x29: lambda: self.and_op(self.immediate()),
            0x25: lambda: self.and_op(self.zeropage()),
            0x35: lambda: self.and_op(self.zeropage_x()),
            0x2D: lambda: self.and_op(self.absolute()),
            0x3D: lambda: self.and_op(self.absolute_x()),
            0x39: lambda: self.and_op(self.absolute_y()),
            0x21: lambda: self.and_op(self.indexed_indirect()),
            0x31: lambda: self.and_op(self.indirect_indexed()),
            
            # ASL - Arithmetic Shift Left
            0x0A: lambda: self.asl_accumulator(),
            0x06: lambda: self.asl(self.zeropage_addr()),
            0x16: lambda: self.asl(self.zeropage_x_addr()),
            0x0E: lambda: self.asl(self.absolute_addr()),
            0x1E: lambda: self.asl(self.absolute_x_addr()),
            
            # BCC - Branch if Carry Clear
            0x90: lambda: self.branch(not self.get_flag(self.FLAG_C)),
            
            # BCS - Branch if Carry Set
            0xB0: lambda: self.branch(self.get_flag(self.FLAG_C)),
            
            # BEQ - Branch if Equal (Zero Set)
            0xF0: lambda: self.branch(self.get_flag(self.FLAG_Z)),
            
            # BIT - Bit Test
            0x24: lambda: self.bit(self.zeropage()),
            0x2C: lambda: self.bit(self.absolute()),
            
            # BMI - Branch if Minus (Negative Set)
            0x30: lambda: self.branch(self.get_flag(self.FLAG_N)),
            
            # BNE - Branch if Not Equal (Zero Clear)
            0xD0: lambda: self.branch(not self.get_flag(self.FLAG_Z)),
            
            # BPL - Branch if Plus (Negative Clear)
            0x10: lambda: self.branch(not self.get_flag(self.FLAG_N)),
            
            # BRK - Force Break
            0x00: lambda: self.brk(),
            
            # BVC - Branch if Overflow Clear
            0x50: lambda: self.branch(not self.get_flag(self.FLAG_V)),
            
            # BVS - Branch if Overflow Set
            0x70: lambda: self.branch(self.get_flag(self.FLAG_V)),
            
            # CLC - Clear Carry Flag
            0x18: lambda: self.set_flag(self.FLAG_C, False),
            
            # CLD - Clear Decimal Mode
            0xD8: lambda: self.set_flag(self.FLAG_D, False),
            
            # CLI - Clear Interrupt Disable
            0x58: lambda: self.set_flag(self.FLAG_I, False),
            
            # CLV - Clear Overflow Flag
            0xB8: lambda: self.set_flag(self.FLAG_V, False),
            
            # CMP - Compare Accumulator
            0xC9: lambda: self.cmp(self.a, self.immediate()),
            0xC5: lambda: self.cmp(self.a, self.zeropage()),
            0xD5: lambda: self.cmp(self.a, self.zeropage_x()),
            0xCD: lambda: self.cmp(self.a, self.absolute()),
            0xDD: lambda: self.cmp(self.a, self.absolute_x()),
            0xD9: lambda: self.cmp(self.a, self.absolute_y()),
            0xC1: lambda: self.cmp(self.a, self.indexed_indirect()),
            0xD1: lambda: self.cmp(self.a, self.indirect_indexed()),
            
            # CPX - Compare X Register
            0xE0: lambda: self.cmp(self.x, self.immediate()),
            0xE4: lambda: self.cmp(self.x, self.zeropage()),
            0xEC: lambda: self.cmp(self.x, self.absolute()),
            
            # CPY - Compare Y Register
            0xC0: lambda: self.cmp(self.y, self.immediate()),
            0xC4: lambda: self.cmp(self.y, self.zeropage()),
            0xCC: lambda: self.cmp(self.y, self.absolute()),
            
            # DEC - Decrement Memory
            0xC6: lambda: self.dec(self.zeropage_addr()),
            0xD6: lambda: self.dec(self.zeropage_x_addr()),
            0xCE: lambda: self.dec(self.absolute_addr()),
            0xDE: lambda: self.dec(self.absolute_x_addr()),
            
            # DEX - Decrement X Register
            0xCA: lambda: self.dex(),
            
            # DEY - Decrement Y Register
            0x88: lambda: self.dey(),
            
            # EOR - Exclusive OR
            0x49: lambda: self.eor(self.immediate()),
            0x45: lambda: self.eor(self.zeropage()),
            0x55: lambda: self.eor(self.zeropage_x()),
            0x4D: lambda: self.eor(self.absolute()),
            0x5D: lambda: self.eor(self.absolute_x()),
            0x59: lambda: self.eor(self.absolute_y()),
            0x41: lambda: self.eor(self.indexed_indirect()),
            0x51: lambda: self.eor(self.indirect_indexed()),
            
            # INC - Increment Memory
            0xE6: lambda: self.inc(self.zeropage_addr()),
            0xF6: lambda: self.inc(self.zeropage_x_addr()),
            0xEE: lambda: self.inc(self.absolute_addr()),
            0xFE: lambda: self.inc(self.absolute_x_addr()),
            
            # INX - Increment X Register
            0xE8: lambda: self.inx(),
            
            # INY - Increment Y Register
            0xC8: lambda: self.iny(),
            
            # JMP - Jump
            0x4C: lambda: self.jmp_absolute(),
            0x6C: lambda: self.jmp_indirect(),
            
            # JSR - Jump to Subroutine
            0x20: lambda: self.jsr(),
            
            # LDA - Load Accumulator
            0xA9: lambda: self.lda(self.immediate()),
            0xA5: lambda: self.lda(self.zeropage()),
            0xB5: lambda: self.lda(self.zeropage_x()),
            0xAD: lambda: self.lda(self.absolute()),
            0xBD: lambda: self.lda(self.absolute_x()),
            0xB9: lambda: self.lda(self.absolute_y()),
            0xA1: lambda: self.lda(self.indexed_indirect()),
            0xB1: lambda: self.lda(self.indirect_indexed()),
            
            # LDX - Load X Register
            0xA2: lambda: self.ldx(self.immediate()),
            0xA6: lambda: self.ldx(self.zeropage()),
            0xB6: lambda: self.ldx(self.zeropage_y()),
            0xAE: lambda: self.ldx(self.absolute()),
            0xBE: lambda: self.ldx(self.absolute_y()),
            
            # LDY - Load Y Register
            0xA0: lambda: self.ldy(self.immediate()),
            0xA4: lambda: self.ldy(self.zeropage()),
            0xB4: lambda: self.ldy(self.zeropage_x()),
            0xAC: lambda: self.ldy(self.absolute()),
            0xBC: lambda: self.ldy(self.absolute_x()),
            
            # LSR - Logical Shift Right
            0x4A: lambda: self.lsr_accumulator(),
            0x46: lambda: self.lsr(self.zeropage_addr()),
            0x56: lambda: self.lsr(self.zeropage_x_addr()),
            0x4E: lambda: self.lsr(self.absolute_addr()),
            0x5E: lambda: self.lsr(self.absolute_x_addr()),
            
            # NOP - No Operation
            0xEA: lambda: None,
            
            # ORA - Logical OR
            0x09: lambda: self.ora(self.immediate()),
            0x05: lambda: self.ora(self.zeropage()),
            0x15: lambda: self.ora(self.zeropage_x()),
            0x0D: lambda: self.ora(self.absolute()),
            0x1D: lambda: self.ora(self.absolute_x()),
            0x19: lambda: self.ora(self.absolute_y()),
            0x01: lambda: self.ora(self.indexed_indirect()),
            0x11: lambda: self.ora(self.indirect_indexed()),
            
            # PHA - Push Accumulator
            0x48: lambda: self.push(self.a),
            
            # PHP - Push Processor Status
            0x08: lambda: self.push(self.p | self.FLAG_B),
            
            # PLA - Pull Accumulator
            0x68: lambda: self.pla(),
            
            # PLP - Pull Processor Status
            0x28: lambda: self.plp(),
            
            # ROL - Rotate Left
            0x2A: lambda: self.rol_accumulator(),
            0x26: lambda: self.rol(self.zeropage_addr()),
            0x36: lambda: self.rol(self.zeropage_x_addr()),
            0x2E: lambda: self.rol(self.absolute_addr()),
            0x3E: lambda: self.rol(self.absolute_x_addr()),
            
            # ROR - Rotate Right
            0x6A: lambda: self.ror_accumulator(),
            0x66: lambda: self.ror(self.zeropage_addr()),
            0x76: lambda: self.ror(self.zeropage_x_addr()),
            0x6E: lambda: self.ror(self.absolute_addr()),
            0x7E: lambda: self.ror(self.absolute_x_addr()),
            
            # RTI - Return from Interrupt
            0x40: lambda: self.rti(),
            
            # RTS - Return from Subroutine
            0x60: lambda: self.rts(),
            
            # SBC - Subtract with Carry
            0xE9: lambda: self.sbc(self.immediate()),
            0xE5: lambda: self.sbc(self.zeropage()),
            0xF5: lambda: self.sbc(self.zeropage_x()),
            0xED: lambda: self.sbc(self.absolute()),
            0xFD: lambda: self.sbc(self.absolute_x()),
            0xF9: lambda: self.sbc(self.absolute_y()),
            0xE1: lambda: self.sbc(self.indexed_indirect()),
            0xF1: lambda: self.sbc(self.indirect_indexed()),
            
            # SEC - Set Carry Flag
            0x38: lambda: self.set_flag(self.FLAG_C, True),
            
            # SED - Set Decimal Mode
            0xF8: lambda: self.set_flag(self.FLAG_D, True),
            
            # SEI - Set Interrupt Disable
            0x78: lambda: self.set_flag(self.FLAG_I, True),
            
            # STA - Store Accumulator
            0x85: lambda: self.sta(self.zeropage_addr()),
            0x95: lambda: self.sta(self.zeropage_x_addr()),
            0x8D: lambda: self.sta(self.absolute_addr()),
            0x9D: lambda: self.sta(self.absolute_x_addr()),
            0x99: lambda: self.sta(self.absolute_y_addr()),
            0x81: lambda: self.sta(self.indexed_indirect_addr()),
            0x91: lambda: self.sta(self.indirect_indexed_addr()),
            
            # STX - Store X Register
            0x86: lambda: self.stx(self.zeropage_addr()),
            0x96: lambda: self.stx(self.zeropage_y_addr()),
            0x8E: lambda: self.stx(self.absolute_addr()),
            
            # STY - Store Y Register
            0x84: lambda: self.sty(self.zeropage_addr()),
            0x94: lambda: self.sty(self.zeropage_x_addr()),
            0x8C: lambda: self.sty(self.absolute_addr()),
            
            # TAX - Transfer Accumulator to X
            0xAA: lambda: self.tax(),
            
            # TAY - Transfer Accumulator to Y
            0xA8: lambda: self.tay(),
            
            # TSX - Transfer Stack Pointer to X
            0xBA: lambda: self.tsx(),
            
            # TXA - Transfer X to Accumulator
            0x8A: lambda: self.txa(),
            
            # TXS - Transfer X to Stack Pointer
            0x9A: lambda: self.txs(),
            
            # TYA - Transfer Y to Accumulator
            0x98: lambda: self.tya(),
        }
        
        # Add 65C02 specific instructions
        if self.cpu_type == "65C02":
            inst.update({
                # BRA - Branch Always
                0x80: lambda: self.branch(True),
                
                # PHX - Push X Register
                0xDA: lambda: self.push(self.x),
                
                # PHY - Push Y Register
                0x5A: lambda: self.push(self.y),
                
                # PLX - Pull X Register
                0xFA: lambda: self.plx(),
                
                # PLY - Pull Y Register
                0x7A: lambda: self.ply(),
                
                # STZ - Store Zero
                0x64: lambda: self.stz(self.zeropage_addr()),
                0x74: lambda: self.stz(self.zeropage_x_addr()),
                0x9C: lambda: self.stz(self.absolute_addr()),
                0x9E: lambda: self.stz(self.absolute_x_addr()),
                
                # TRB - Test and Reset Bits
                0x14: lambda: self.trb(self.zeropage_addr()),
                0x1C: lambda: self.trb(self.absolute_addr()),
                
                # TSB - Test and Set Bits
                0x04: lambda: self.tsb(self.zeropage_addr()),
                0x0C: lambda: self.tsb(self.absolute_addr()),
                
                # BIT immediate and additional addressing modes
                0x89: lambda: self.bit_imm(self.immediate()),
                0x34: lambda: self.bit(self.zeropage_x()),
                0x3C: lambda: self.bit(self.absolute_x()),
                
                # JMP indirect X-indexed
                0x7C: lambda: self.jmp_indexed_indirect(),
                
                # Additional addressing modes for existing instructions
                # INC/DEC A
                0x1A: lambda: self.ina(),
                0x3A: lambda: self.dea(),
                
                # Zero page indirect addressing mode
                0x72: lambda: self.adc(self.zeropage_indirect()),
                0x32: lambda: self.and_op(self.zeropage_indirect()),
                0xD2: lambda: self.cmp(self.a, self.zeropage_indirect()),
                0x52: lambda: self.eor(self.zeropage_indirect()),
                0xB2: lambda: self.lda(self.zeropage_indirect()),
                0x12: lambda: self.ora(self.zeropage_indirect()),
                0xF2: lambda: self.sbc(self.zeropage_indirect()),
                0x92: lambda: self.sta(self.zeropage_indirect_addr()),
                
                # BBR - Branch on Bit Reset
                0x0F: lambda: self.bbr(0),
                0x1F: lambda: self.bbr(1),
                0x2F: lambda: self.bbr(2),
                0x3F: lambda: self.bbr(3),
                0x4F: lambda: self.bbr(4),
                0x5F: lambda: self.bbr(5),
                0x6F: lambda: self.bbr(6),
                0x7F: lambda: self.bbr(7),
                
                # BBS - Branch on Bit Set
                0x8F: lambda: self.bbs(0),
                0x9F: lambda: self.bbs(1),
                0xAF: lambda: self.bbs(2),
                0xBF: lambda: self.bbs(3),
                0xCF: lambda: self.bbs(4),
                0xDF: lambda: self.bbs(5),
                0xEF: lambda: self.bbs(6),
                0xFF: lambda: self.bbs(7),
                
                # RMB - Reset Memory Bit
                0x07: lambda: self.rmb(0),
                0x17: lambda: self.rmb(1),
                0x27: lambda: self.rmb(2),
                0x37: lambda: self.rmb(3),
                0x47: lambda: self.rmb(4),
                0x57: lambda: self.rmb(5),
                0x67: lambda: self.rmb(6),
                0x77: lambda: self.rmb(7),
                
                # SMB - Set Memory Bit
                0x87: lambda: self.smb(0),
                0x97: lambda: self.smb(1),
                0xA7: lambda: self.smb(2),
                0xB7: lambda: self.smb(3),
                0xC7: lambda: self.smb(4),
                0xD7: lambda: self.smb(5),
                0xE7: lambda: self.smb(6),
                0xF7: lambda: self.smb(7),
                
                # STP - Stop Processor
                0xDB: lambda: self.stp(),
                
                # WAI - Wait for Interrupt
                0xCB: lambda: self.wai(),
            })
        
        return inst
    
    # Addressing modes (return value)
    def immediate(self) -> int:
        """Immediate addressing - value is next byte"""
        return self.fetch_byte()
    
    def zeropage(self) -> int:
        """Zero page addressing"""
        addr = self.fetch_byte()
        return self.memory.read(addr)
    
    def zeropage_x(self) -> int:
        """Zero page indexed with X"""
        addr = (self.fetch_byte() + self.x) & 0xFF
        return self.memory.read(addr)
    
    def zeropage_y(self) -> int:
        """Zero page indexed with Y"""
        addr = (self.fetch_byte() + self.y) & 0xFF
        return self.memory.read(addr)
    
    def absolute(self) -> int:
        """Absolute addressing"""
        addr = self.fetch_word()
        return self.memory.read(addr)
    
    def absolute_x(self) -> int:
        """Absolute indexed with X"""
        addr = (self.fetch_word() + self.x) & 0xFFFF
        return self.memory.read(addr)
    
    def absolute_y(self) -> int:
        """Absolute indexed with Y"""
        addr = (self.fetch_word() + self.y) & 0xFFFF
        return self.memory.read(addr)
    
    def indexed_indirect(self) -> int:
        """Indexed indirect (indirect,X)"""
        zp = (self.fetch_byte() + self.x) & 0xFF
        addr = self.memory.read(zp) | (self.memory.read((zp + 1) & 0xFF) << 8)
        return self.memory.read(addr)
    
    def indirect_indexed(self) -> int:
        """Indirect indexed (indirect),Y"""
        zp = self.fetch_byte()
        base = self.memory.read(zp) | (self.memory.read((zp + 1) & 0xFF) << 8)
        addr = (base + self.y) & 0xFFFF
        return self.memory.read(addr)
    
    def zeropage_indirect(self) -> int:
        """Zero page indirect (zp) - 65C02"""
        zp = self.fetch_byte()
        addr = self.memory.read(zp) | (self.memory.read((zp + 1) & 0xFF) << 8)
        return self.memory.read(addr)
    
    # Addressing modes (return address)
    def zeropage_addr(self) -> int:
        """Zero page addressing - returns address"""
        return self.fetch_byte()
    
    def zeropage_x_addr(self) -> int:
        """Zero page indexed with X - returns address"""
        return (self.fetch_byte() + self.x) & 0xFF
    
    def zeropage_y_addr(self) -> int:
        """Zero page indexed with Y - returns address"""
        return (self.fetch_byte() + self.y) & 0xFF
    
    def absolute_addr(self) -> int:
        """Absolute addressing - returns address"""
        return self.fetch_word()
    
    def absolute_x_addr(self) -> int:
        """Absolute indexed with X - returns address"""
        return (self.fetch_word() + self.x) & 0xFFFF
    
    def absolute_y_addr(self) -> int:
        """Absolute indexed with Y - returns address"""
        return (self.fetch_word() + self.y) & 0xFFFF
    
    def indexed_indirect_addr(self) -> int:
        """Indexed indirect (indirect,X) - returns address"""
        zp = (self.fetch_byte() + self.x) & 0xFF
        return self.memory.read(zp) | (self.memory.read((zp + 1) & 0xFF) << 8)
    
    def indirect_indexed_addr(self) -> int:
        """Indirect indexed (indirect),Y - returns address"""
        zp = self.fetch_byte()
        base = self.memory.read(zp) | (self.memory.read((zp + 1) & 0xFF) << 8)
        return (base + self.y) & 0xFFFF
    
    def zeropage_indirect_addr(self) -> int:
        """Zero page indirect (zp) - returns address - 65C02"""
        zp = self.fetch_byte()
        return self.memory.read(zp) | (self.memory.read((zp + 1) & 0xFF) << 8)
    
    # Instruction implementations
    def adc(self, value: int):
        """Add with Carry"""
        if self.get_flag(self.FLAG_D):
            # Decimal mode (BCD)
            result = (self.a & 0x0F) + (value & 0x0F) + (1 if self.get_flag(self.FLAG_C) else 0)
            if result > 9:
                result += 6
            result += (self.a & 0xF0) + (value & 0xF0)
            if result > 0x9F:
                result += 0x60
                self.set_flag(self.FLAG_C, True)
            else:
                self.set_flag(self.FLAG_C, False)
            self.a = result & 0xFF
            self.update_nz(self.a)
        else:
            # Binary mode
            result = self.a + value + (1 if self.get_flag(self.FLAG_C) else 0)
            self.set_flag(self.FLAG_C, result > 0xFF)
            # Overflow: (A^result) & (value^result) & 0x80
            self.set_flag(self.FLAG_V, bool((self.a ^ result) & (value ^ result) & 0x80))
            self.a = result & 0xFF
            self.update_nz(self.a)
    
    def and_op(self, value: int):
        """Logical AND"""
        self.a &= value
        self.update_nz(self.a)
    
    def asl_accumulator(self):
        """Arithmetic Shift Left (Accumulator)"""
        self.set_flag(self.FLAG_C, bool(self.a & 0x80))
        self.a = (self.a << 1) & 0xFF
        self.update_nz(self.a)
    
    def asl(self, addr: int):
        """Arithmetic Shift Left (Memory)"""
        value = self.memory.read(addr)
        self.set_flag(self.FLAG_C, bool(value & 0x80))
        value = (value << 1) & 0xFF
        self.memory.write(addr, value)
        self.update_nz(value)
    
    def branch(self, condition: bool):
        """Branch if condition is true"""
        offset = self.fetch_byte()
        if condition:
            # Sign extend offset
            if offset & 0x80:
                offset |= 0xFF00
            self.pc = (self.pc + offset) & 0xFFFF
    
    def bbr(self, bit: int):
        """Branch on Bit Reset (65C02)"""
        zp_addr = self.fetch_byte()
        value = self.memory.read(zp_addr)
        offset = self.fetch_byte()
        # Branch if bit is clear
        if not (value & (1 << bit)):
            # Sign extend offset
            if offset & 0x80:
                offset |= 0xFF00
            self.pc = (self.pc + offset) & 0xFFFF
    
    def bbs(self, bit: int):
        """Branch on Bit Set (65C02)"""
        zp_addr = self.fetch_byte()
        value = self.memory.read(zp_addr)
        offset = self.fetch_byte()
        # Branch if bit is set
        if value & (1 << bit):
            # Sign extend offset
            if offset & 0x80:
                offset |= 0xFF00
            self.pc = (self.pc + offset) & 0xFFFF
    
    def bit(self, value: int):
        """Bit Test"""
        result = self.a & value
        self.set_flag(self.FLAG_Z, result == 0)
        self.set_flag(self.FLAG_N, bool(value & 0x80))
        self.set_flag(self.FLAG_V, bool(value & 0x40))
    
    def bit_imm(self, value: int):
        """Bit Test Immediate (65C02)"""
        result = self.a & value
        self.set_flag(self.FLAG_Z, result == 0)
    
    def brk(self):
        """Force Break"""
        # Clear D flag on 65C02
        if self.cpu_type == "65C02":
            self.set_flag(self.FLAG_D, False)
        # For simulator purposes, BRK halts execution
        # In real hardware, it would jump to IRQ vector
        self.halt_reason = "BRK instruction executed"
        self.running = False
    
    def cmp(self, reg: int, value: int):
        """Compare (register - value)"""
        result = reg - value
        self.set_flag(self.FLAG_C, reg >= value)
        self.set_flag(self.FLAG_Z, (result & 0xFF) == 0)
        self.set_flag(self.FLAG_N, bool(result & 0x80))
    
    def dec(self, addr: int):
        """Decrement Memory"""
        value = (self.memory.read(addr) - 1) & 0xFF
        self.memory.write(addr, value)
        self.update_nz(value)
    
    def dex(self):
        """Decrement X Register"""
        self.x = (self.x - 1) & 0xFF
        self.update_nz(self.x)
    
    def dey(self):
        """Decrement Y Register"""
        self.y = (self.y - 1) & 0xFF
        self.update_nz(self.y)
    
    def dea(self):
        """Decrement Accumulator (65C02)"""
        self.a = (self.a - 1) & 0xFF
        self.update_nz(self.a)
    
    def eor(self, value: int):
        """Exclusive OR"""
        self.a ^= value
        self.update_nz(self.a)
    
    def inc(self, addr: int):
        """Increment Memory"""
        value = (self.memory.read(addr) + 1) & 0xFF
        self.memory.write(addr, value)
        self.update_nz(value)
    
    def inx(self):
        """Increment X Register"""
        self.x = (self.x + 1) & 0xFF
        self.update_nz(self.x)
    
    def iny(self):
        """Increment Y Register"""
        self.y = (self.y + 1) & 0xFF
        self.update_nz(self.y)
    
    def ina(self):
        """Increment Accumulator (65C02)"""
        self.a = (self.a + 1) & 0xFF
        self.update_nz(self.a)
    
    def jmp_absolute(self):
        """Jump Absolute"""
        target = self.fetch_word()
        # Detect JMP * (jump to self infinite loop), which only an interrupt can leave
        if target == (self.pc - 3) & 0xFFFF and not self.wait_for_interrupt(masked_irq=False):
            self.halt_reason = f"JMP * detected at ${target:04X}"
            self.running = False
            return
        self.pc = target
    
    def jmp_indirect(self):
        """Jump Indirect"""
        ptr = self.fetch_word()
        jmp_location = (self.pc - 3) & 0xFFFF
        if self.cpu_type == "6502":
            # 6502 bug: if pointer is at page boundary, wraps within page
            if (ptr & 0xFF) == 0xFF:
                low = self.memory.read(ptr)
                high = self.memory.read(ptr & 0xFF00)
                target = (high << 8) | low
            else:
                target = self.memory.read_word(ptr)
        else:
            # 65C02 fixes the bug
            target = self.memory.read_word(ptr)
        
        # Detect JMP * (jump to self infinite loop), which only an interrupt can leave
        if target == jmp_location and not self.wait_for_interrupt(masked_irq=False):
            self.halt_reason = f"JMP * detected at ${jmp_location:04X}"
            self.running = False
            return
        self.pc = target
    
    def jmp_indexed_indirect(self):
        """Jump Indexed Indirect (65C02)"""
        ptr = (self.fetch_word() + self.x) & 0xFFFF
        self.pc = self.memory.read_word(ptr)
    
    def jsr(self):
        """Jump to Subroutine"""
        addr = self.fetch_word()
        self.push_word((self.pc - 1) & 0xFFFF)
        self.pc = addr
    
    def lda(self, value: int):
        """Load Accumulator"""
        self.a = value & 0xFF
        self.update_nz(self.a)
    
    def ldx(self, value: int):
        """Load X Register"""
        self.x = value & 0xFF
        self.update_nz(self.x)
    
    def ldy(self, value: int):
        """Load Y Register"""
        self.y = value & 0xFF
        self.update_nz(self.y)
    
    def lsr_accumulator(self):
        """Logical Shift Right (Accumulator)"""
        self.set_flag(self.FLAG_C, bool(self.a & 0x01))
        self.a = self.a >> 1
        self.update_nz(self.a)
    
    def lsr(self, addr: int):
        """Logical Shift Right (Memory)"""
        value = self.memory.read(addr)
        self.set_flag(self.FLAG_C, bool(value & 0x01))
        value = value >> 1
        self.memory.write(addr, value)
        self.update_nz(value)
    
    def ora(self, value: int):
        """Logical OR"""
        self.a |= value
        self.update_nz(self.a)
    
    def rmb(self, bit: int):
        """Reset Memory Bit (65C02)"""
        zp_addr = self.fetch_byte()
        value = self.memory.read(zp_addr)
        value &= ~(1 << bit)
        self.memory.write(zp_addr, value)
    
    def smb(self, bit: int):
        """Set Memory Bit (65C02)"""
        zp_addr = self.fetch_byte()
        value = self.memory.read(zp_addr)
        value |= (1 << bit)
        self.memory.write(zp_addr, value)
    
    def pla(self):
        """Pull Accumulator"""
        self.a = self.pop()
        self.update_nz(self.a)
    
    def plp(self):
        """Pull Processor Status"""
        self.p = self.pop() | self.FLAG_U
        self.p &= ~self.FLAG_B
    
    def plx(self):
        """Pull X Register (65C02)"""
        self.x = self.pop()
        self.update_nz(self.x)
    
    def ply(self):
        """Pull Y Register (65C02)"""
        self.y = self.pop()
        self.update_nz(self.y)
    
    def rol_accumulator(self):
        """Rotate Left (Accumulator)"""
        carry = 1 if self.get_flag(self.FLAG_C) else 0
        self.set_flag(self.FLAG_C, bool(self.a & 0x80))
        self.a = ((self.a << 1) | carry) & 0xFF
        self.update_nz(self.a)
    
    def rol(self, addr: int):
        """Rotate Left (Memory)"""
        value = self.memory.read(addr)
        carry = 1 if self.get_flag(self.FLAG_C) else 0
        self.set_flag(self.FLAG_C, bool(value & 0x80))
        value = ((value << 1) | carry) & 0xFF
        self.memory.write(addr, value)
        self.update_nz(value)
    
    def ror_accumulator(self):
        """Rotate Right (Accumulator)"""
        carry = 0x80 if self.get_flag(self.FLAG_C) else 0
        self.set_flag(self.FLAG_C, bool(self.a & 0x01))
        self.a = (self.a >> 1) | carry
        self.update_nz(self.a)
    
    def ror(self, addr: int):
        """Rotate Right (Memory)"""
        value = self.memory.read(addr)
        carry = 0x80 if self.get_flag(self.FLAG_C) else 0
        self.set_flag(self.FLAG_C, bool(value & 0x01))
        value = (value >> 1) | carry
        self.memory.write(addr, value)
        self.update_nz(value)
    
    def rti(self):
        """Return from Interrupt"""
        self.p = self.pop() | self.FLAG_U
        self.p &= ~self.FLAG_B
        self.pc = self.pop_word()
    
    def rts(self):
        """Return from Subroutine"""
        self.pc = (self.pop_word() + 1) & 0xFFFF
    
    def sbc(self, value: int):
        """Subtract with Carry"""
        if self.get_flag(self.FLAG_D):
            # Decimal mode (BCD)
            result = (self.a & 0x0F) - (value & 0x0F) - (0 if self.get_flag(self.FLAG_C) else 1)
            if result < 0:
                result -= 6
            result += (self.a & 0xF0) - (value & 0xF0)
            if result < 0:
                result -= 0x60
                self.set_flag(self.FLAG_C, False)
            else:
                self.set_flag(self.FLAG_C, True)
            self.a = result & 0xFF
            self.update_nz(self.a)
        else:
            # Binary mode - SBC is equivalent to ADC with inverted value
            value = value ^ 0xFF
            result = self.a + value + (1 if self.get_flag(self.FLAG_C) else 0)
            self.set_flag(self.FLAG_C, result > 0xFF)
            self.set_flag(self.FLAG_V, bool((self.a ^ result) & (value ^ result) & 0x80))
            self.a = result & 0xFF
            self.update_nz(self.a)
    
    def sta(self, addr: int):
        """Store Accumulator"""
        self.memory.write(addr, self.a)
    
    def stx(self, addr: int):
        """Store X Register"""
        self.memory.write(addr, self.x)
    
    def sty(self, addr: int):
        """Store Y Register"""
        self.memory.write(addr, self.y)
    
    def stz(self, addr: int):
        """Store Zero (65C02)"""
        self.memory.write(addr, 0)
    
    def stp(self):
        """Stop Processor (65C02)"""
        # Halt execution
        self.running = False
    
    def wai(self):
        """Wait for Interrupt (65C02)"""
        # With the flag I set an IRQ only continues the program, without its handler
        if not self.wait_for_interrupt(masked_irq=True):
            self.halt_reason = "WAI, but no interrupt is coming"
            self.running = False
    
    def tax(self):
        """Transfer Accumulator to X"""
        self.x = self.a
        self.update_nz(self.x)
    
    def tay(self):
        """Transfer Accumulator to Y"""
        self.y = self.a
        self.update_nz(self.y)
    
    def trb(self, addr: int):
        """Test and Reset Bits (65C02)"""
        value = self.memory.read(addr)
        self.set_flag(self.FLAG_Z, (self.a & value) == 0)
        self.memory.write(addr, value & ~self.a)
    
    def tsb(self, addr: int):
        """Test and Set Bits (65C02)"""
        value = self.memory.read(addr)
        self.set_flag(self.FLAG_Z, (self.a & value) == 0)
        self.memory.write(addr, value | self.a)
    
    def tsx(self):
        """Transfer Stack Pointer to X"""
        self.x = self.sp
        self.update_nz(self.x)
    
    def txa(self):
        """Transfer X to Accumulator"""
        self.a = self.x
        self.update_nz(self.a)
    
    def txs(self):
        """Transfer X to Stack Pointer"""
        self.sp = self.x
    
    def tya(self):
        """Transfer Y to Accumulator"""
        self.a = self.y
        self.update_nz(self.a)
    
    def run(self, max_cycles: Optional[int] = None):
        """Run CPU until BRK or max_cycles reached"""
        while self.running:
            if max_cycles is not None and self.cycles >= max_cycles:
                print(f"\nERROR: Maximum cycles ({max_cycles}) reached")
                print(f"Total cycles executed: {self.cycles}")
                self.error = True
                break
            self.update_requests()
            self.accept_interrupt()
            if self.running:
                self.execute_instruction()
        
        if not self.error:
            self.check_interrupts_accepted()
        if any(self.accepted.values()):
            print(f"Interrupts accepted: {self.accepted['IRQ']} IRQ, {self.accepted['NMI']} NMI")
        
        if not self.running:
            # Stopped by BRK, JMP *, or error
            if not self.error and self.halt_reason:
                print(f"\nCPU halted: {self.halt_reason}")
            print(f"Total cycles executed: {self.cycles}")


def load_atari_executable(filename: str, memory: Memory) -> int:
    """
    Load Atari .com/.exe file format
    
    File format:
    Offset 0-1: 0xFF 0xFF (file header marker)
    Offset 2-3: Start address (little-endian)
    Offset 4-5: End address (little-endian)
    Offset 6+: Program data
    
    Example: FF FF 00 40 00 4C -> Load from 0x4000 to 0x4C00
    
    Returns the start address
    """
    with open(filename, 'rb') as f:
        data = f.read()
    
    if len(data) < 6:
        raise ValueError(f"File too short: expected at least 6 bytes, got {len(data)}")
    
    # Check for 0xFFFF header
    if data[0] != 0xFF or data[1] != 0xFF:
        raise ValueError(f"Invalid file header: expected 0xFF 0xFF, got {data[0]:02X} {data[1]:02X}")
    
    # Read start and end addresses (little-endian)
    start_addr = (data[3] << 8) | data[2]
    end_addr = (data[5] << 8) | data[4]   
    
    if end_addr < start_addr:
        raise ValueError(f"Invalid addresses: end address (0x{end_addr:04X}) < start address (0x{start_addr:04X})")
    
    segment_len = len(data) - 6                     # end_addr - start_addr + 1
    expected_data_len = end_addr - start_addr + 1
    print(f"Expected data length: {expected_data_len}, actual data length: {segment_len}")

    #if len(data) < expected_data_len:
    #    raise ValueError(f"File too short: expected {expected_data_len} bytes, got {len(data)}")
    
    print(f"Loading file '{filename}':")
    print(f"  Start address: 0x{start_addr:04X}, expected end address: 0x{end_addr:04X}, length: {segment_len} bytes")

    # Load data into memory
    for i in range(segment_len):
        memory.write(start_addr + i, data[6 + i])
    
    print(f"Loaded {segment_len} bytes into memory from 0x{start_addr:04X} to 0x{end_addr:04X}")
    return start_addr


def dump_memory(memory: Memory, start_addr: int, end_addr: int, file=None):
    """Dump memory contents in hex format
    
    Args:
        memory: Memory object to dump
        start_addr: Starting address
        end_addr: Ending address
        file: Optional file object to write to (if None, writes to stdout)
    """
    addr = start_addr & 0xFFF8  # Align to 8-byte boundary
    end = end_addr & 0xFFF8  # Align end to 8-byte boundary (round down)
    
    while addr <= end:
        # Build line
        line = f"{addr:04X}: "
        
        # Add 8 bytes
        for i in range(8):
            if start_addr <= addr + i <= end_addr:
                value = memory.read(addr + i)
                line += f"{value:02X} "
            else:
                line += "   "
        
        # Strip trailing whitespace and print
        print(line.rstrip(), file=file)
        addr += 8


def load_config_file(config_path: str) -> Dict[str, Any]:
    """Load configuration from JSON file
    
    Args:
        config_path: Path to configuration file
        
    Returns:
        Dictionary with configuration parameters
        
    Raises:
        FileNotFoundError: If config file not found
        json.JSONDecodeError: If config file is invalid JSON
    """
    try:
        with open(config_path, 'r') as f:
            config = json.load(f)
    except FileNotFoundError:
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in configuration file: {e}")
    
    return config


def interrupt_cycles(name: str, arguments: Optional[List[int]], config: Dict[str, Any]) -> List[int]:
    """Cycles at which an interrupt is requested (name: irq or nmi)
    
    The command line replaces the numbers of the configuration file, where one number or a
    list is possible.
    """
    cycles = arguments if arguments is not None else config.get(name, [])
    if not isinstance(cycles, list):
        cycles = [cycles]
    for value in cycles:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            print(f"ERROR: Invalid number of cycles for {name}: {value!r} (a whole number >= 0 is expected)")
            sys.exit(1)
    return cycles


def main():
    parser = argparse.ArgumentParser(
        description='6502/65C02 Command Line Simulator',
        epilog='Simulates minimal system with 6502 or WDC 65C02 CPU'
    )
    parser.add_argument('filename', nargs='?', default=None,
                        help='Atari .com/.exe file to execute')
    parser.add_argument('--config', type=str, default=None,
                        help='Configuration file (JSON format)')
    parser.add_argument('--cpu', type=str, default='6502',
                        help='CPU type to emulate: 6502 or 65C02 (default: 6502)')
    parser.add_argument('--max-cycles', type=int, default=None,
                        help='Maximum number of cycles to execute')
    parser.add_argument('--irq', action='append', type=int, metavar='CYCLE',
                        help='Request an IRQ after this number of CPU cycles. Can be specified multiple times.')
    parser.add_argument('--nmi', action='append', type=int, metavar='CYCLE',
                        help='Request an NMI after this number of CPU cycles. Can be specified multiple times.')
    parser.add_argument('--verbose', action='store_true',
                        help='Enable verbose output')
    parser.add_argument('--dump-memory', action='append', type=str, metavar='FROM-TO',
                        help='Dump memory range after execution (e.g., 0x8000-0x8010 for hex or 32768-32784 for decimal). Can be specified multiple times.')
    parser.add_argument('--dump-file', type=str,
                        help='File to export memory dump(s) to (without header)')
    
    if len(sys.argv) == 1:
        parser.print_help()
        sys.exit(0)

    args = parser.parse_args()

    # Load configuration file if specified
    config = {}
    if args.config:
        try:
            config = load_config_file(args.config)
        except FileNotFoundError as e:
            print(f"ERROR: {e}")
            sys.exit(1)
        except ValueError as e:
            print(f"ERROR: {e}")
            sys.exit(1)
    
    # Merge config file parameters with command-line arguments
    # Command-line arguments take precedence over config file
    
    # Get filename from command line or config file
    filename = args.filename
    if not filename:
        filename = config.get('filename')
    
    if not filename:
        print("ERROR: No input file specified (use positional argument or 'filename' in config)")
        sys.exit(1)
    
    # Get other parameters, preferring command-line args if explicitly provided
    # For optional parameters that weren't explicitly set on command line, use config values
    cpu_type = args.cpu if args.cpu != '6502' else config.get('cpu', args.cpu)
    max_cycles = args.max_cycles if args.max_cycles is not None else config.get('max_cycles', args.max_cycles)
    verbose = args.verbose or config.get('verbose', False)
    dump_file = args.dump_file if args.dump_file else config.get('dump_file')
    irq = interrupt_cycles('irq', args.irq, config)
    nmi = interrupt_cycles('nmi', args.nmi, config)
    
    # Merge dump_memory lists from config and command line
    dump_memory_list = []
    if 'dump_memory' in config:
        config_dump = config['dump_memory']
        if isinstance(config_dump, list):
            dump_memory_list.extend(config_dump)
        else:
            dump_memory_list.append(config_dump)
    
    if args.dump_memory:
        dump_memory_list.extend(args.dump_memory)
    
    # Normalize CPU type to uppercase for case-insensitive comparison
    cpu_type = cpu_type.upper()
    if cpu_type not in ['6502', '65C02']:
        print(f"ERROR: Invalid CPU type '{cpu_type}'. Must be 6502 or 65C02 (case-insensitive).")
        sys.exit(1)
    
    # Create memory and CPU
    memory = Memory()
    cpu = CPU(memory, cpu_type)
    
    # Load executable
    try:
        start_addr = load_atari_executable(filename, memory)
    except FileNotFoundError:
        print(f"ERROR: File not found: {filename}")
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: Failed to load file: {e}")
        sys.exit(1)
    
    if verbose:
        print(f"Loaded {filename}")
        print(f"Start address: 0x{start_addr:04X}")
        print(f"CPU type: {cpu_type}")
    
    # Reset CPU and set PC to start address
    cpu.reset(start_addr)
    cpu.schedule_interrupts(irq, nmi)
    
    # Run simulation
    try:
        cpu.run(max_cycles)
    except KeyboardInterrupt:
        print("\nSimulation interrupted by user")
        sys.exit(0)
    
    # Check if execution failed
    if cpu.error:
        sys.exit(1)
    
    if verbose:
        print(f"\nSimulation completed")
        print(f"Cycles executed: {cpu.cycles}")
        print(f"Final PC: 0x{cpu.pc:04X}")
        print(f"A=0x{cpu.a:02X} X=0x{cpu.x:02X} Y=0x{cpu.y:02X} SP=0x{cpu.sp:02X}")
        print(f"Status: NV-BDIZC = {cpu.p:08b}")
    
    # Dump memory if requested
    if dump_memory_list:
        # Open dump file once in write mode (overwrite) if specified
        dump_file_handle = None
        if dump_file:
            try:
                dump_file_handle = open(dump_file, 'w')
            except IOError as e:
                print(f"ERROR: Failed to open file {dump_file}: {e}")
                sys.exit(1)
        
        try:
            for dump_range in dump_memory_list:
                try:
                    # Parse FROM-TO format
                    parts = dump_range.split('-')
                    if len(parts) != 2:
                        print(f"ERROR: Invalid memory range format. Use FROM-TO (e.g., 0x8000-0x8010)")
                        sys.exit(1)
                    
                    # Parse addresses (support both hex with 0x prefix and decimal without prefix)
                    start_str = parts[0].strip()
                    end_str = parts[1].strip()
                    
                    if start_str.startswith('0x') or start_str.startswith('0X'):
                        start_addr = int(start_str, 16)
                    else:
                        start_addr = int(start_str, 10)
                    
                    if end_str.startswith('0x') or end_str.startswith('0X'):
                        end_addr = int(end_str, 16)
                    else:
                        end_addr = int(end_str, 10)
                    
                    if start_addr > end_addr:
                        print(f"ERROR: Start address must be <= end address")
                        sys.exit(1)
                    
                    if start_addr > 0xFFFF or end_addr > 0xFFFF:
                        print(f"ERROR: Addresses must be in range 0x0000-0xFFFF")
                        sys.exit(1)
                    
#                    if args.verbose:
#                        print(f"\nMemory dump (0x{start_addr:04X}-0x{end_addr:04X}):")
                    
                    # Write to file or stdout
                    dump_memory(memory, start_addr, end_addr, file=dump_file_handle)
                    
                except ValueError as e:
                    print(f"ERROR: Invalid memory range format: {e}")
                    sys.exit(1)
        finally:
            # Close dump file if it was opened
            if dump_file_handle:
                dump_file_handle.close()


if __name__ == '__main__':
    main()
