# 6502_cmd_line_simulator

Command line simulator for 6502 and WDC 65C02 CPUs.
This project has been created by AI with supervision of the author as supporting tool for regression testing of [ZAP! compiler](https://github.com/Dushino/ZAP-compiler)

## Description

This is a minimal system simulator featuring either the MOS 6502 or WDC 65C02 CPU. It properly emulates all official instructions of each CPU and is designed for testing code snippets. The simulator loads code in Atari .com/.exe file format and executes it in a 64KB address space.

## Features

- Full emulation of all official 6502 instructions
- Full emulation of all official 65C02 instructions (including BRA, STZ, PHX, PHY, PLX, PLY, TRB, TSB, and more)
- Support for Atari .com/.exe file format
- Invalid instruction detection with error reporting (shows instruction code and address)
- Command-line CPU selection (6502 or 65C02)
- Verbose mode for detailed execution information
- Cycle counting
- Maximum cycle limit option
- IRQ and NMI requested after a given number of cycles

## Requirements

- Python 3.6 or later
- No external dependencies required

## Installation

Install from the repository root:
```bash
python3 -m pip install .
```

Install directly from GitHub:
```bash
python3 -m pip install git+https://github.com/Dushino/6502_cmd_line_simulator.git
```

Once installed, use the command-line entry point:
```bash
6502-simulator examples/add.com --verbose
```

Or run the module directly:
```bash
python3 -m simulator examples/add.com --verbose
```

## Usage

Basic usage:
```bash
python3 simulator.py <filename> [options]
```

### Options

- `--config filename` - Load configuration from JSON file (optional)
- `--cpu {6502|65C02}` - Select CPU type (default: 6502)
- `--max-cycles N` - Set maximum number of cycles to execute
- `--irq CYCLE` - Request an IRQ after this number of CPU cycles. Can be specified multiple times.
- `--nmi CYCLE` - Request an NMI after this number of CPU cycles. Can be specified multiple times.
- `--verbose` - Enable verbose output showing execution details
- `--dump-memory FROM-TO` - Dump memory range after execution. Use 0x prefix for hex (e.g., 0x8000-0x8010) or no prefix for decimal (e.g., 32768-32784). Can be specified multiple times.
- `--dump-file filename` - Write dump memory into file.
- `-h, --help` - Show help message

### Configuration File

You can use a JSON configuration file to specify parameters instead of command-line arguments. The file should contain a JSON object with configuration parameters:

```json
{
    "filename": "examples/add.com",
    "cpu": "6502",
    "max_cycles": 10000,
    "verbose": true,
    "dump_memory": ["0x0000-0x0010", "0x8000-0x8020"],
    "dump_file": "output.txt"
}
```

[Interrupts](#interrupts) are requested by `"irq": 2000` or `"irq": [2000, 4000]`, and `"nmi"` in the
same way.

See `config.example.json` in the repository for a complete example configuration file.

Usage:
```bash
python3 simulator.py --config config.json
```

**Note:** Command-line arguments take precedence over configuration file settings. The filename can be specified either as a positional argument or in the configuration file. If both are provided, the command-line argument takes precedence.

### Interrupts

There are no peripheral circuits. Interrupts are requested at the given numbers of CPU cycles
from the start, and the CPU accepts them as soon as a real one would:

- An NMI is accepted after the running instruction.
- An IRQ is accepted when the flag `I` is clear, too. At the start it is set, so the program has to
  execute `CLI`. After `CLI`, `SEI` and `PLP` the change of `I` has an effect one instruction later.
- Every request waits until it is accepted, and it is accepted exactly once.
- Address and flags (`B` = 0) go to the stack, `I` is set, the 65C02 also clears `D`. It takes 7 cycles.
- The program has to store the addresses of its handlers in the vectors `$FFFE` (IRQ) and
  `$FFFA` (NMI). A vector that is zero is an error.
- `JMP *` and `WAI` end the simulation only when no interrupt can come any more. Otherwise the time
  passes until the next one.
- A request that was not accepted before the end of the program is an error (exit code 1), because
  the program ended too early or never enabled the interrupts.

```bash
python3 simulator.py program.com --irq 2000 --irq 4000 --nmi 3000
```

`--irq` and `--nmi` on the command line replace the numbers in the configuration file.

### Examples

Run a 6502 program:
```bash
python3 simulator.py examples/add.com --verbose
```

Run a 65C02 program:
```bash
python3 simulator.py examples/65c02.com --cpu 65C02 --verbose
```

Run with cycle limit:
```bash
python3 simulator.py examples/loop.com --max-cycles 1000 --verbose
```

Dump memory after execution:
```bash
python3 simulator.py examples/add.com --dump-memory 0x0000-0x0010
```

Use a configuration file:
```bash
python3 simulator.py --config config.json
```

Override config file settings from command line:
```bash
python3 simulator.py --config config.json --verbose --max-cycles 5000
```

Dump multiple memory ranges (mixing hex and decimal formats):
```bash
python3 simulator.py examples/loop.com --dump-memory 0x8000-0x8020 --dump-memory 4096-4116 --verbose
```

## Example Programs

The `examples/` directory contains several sample programs:

- `add.com` - Simple addition (16 + 32 = 48)
- `loop.com` - Loop that counts from 0 to 10
- `stack.com` - Stack push/pop operations
- `subroutine.com` - Subroutine call demonstration (JSR/RTS)
- `65c02.com` - 65C02-specific instructions (STZ, BRA)
- `invalid.com` - Contains invalid instruction for error testing

You can create your own examples using `create_examples.py` as a reference.

## Atari File Format

The simulator accepts files in Atari .com/.exe format:

```
Offset  Value       Description
0       0xFF        Header
1       0xff        Header
2       Start:L     Program's 1st byte and starting point address - low byte
3       Start:H     Program's 1st byte and starting point address - high byte
4       End:L       Program's last byte address - low byte
5       End:H       Program's last byte address - low byte
6+      (...)       Program's instructions and data
```
For details see [atarimax page](https://www.atarimax.com/jindroush.atari.org/afmtexe.html)

Multiple segments are supported.

## Supported Instructions

### 6502 Instructions

All official 6502 instructions are supported
If illegal instruction is detected, simulation terminates with error.

### Additional 65C02 Instructions
All WDC 65c02 instructions are supported with fixes of bugs in original 6502.


## Error Handling

When an invalid instruction is encountered, the simulator:
1. Prints an error message showing the invalid opcode and address
2. Terminates execution with exit code 1

Example:
```
ERROR: Invalid instruction 0x02 at address 0x1002
```

## Testing

Run the test suite:
```bash
python3 test_simulator.py
```

The test suite includes:
- Basic file loading
- Instruction execution tests
- Stack operations
- Branch and jump tests
- 65C02-specific instruction tests
- Invalid instruction detection
- Interrupts (stack, flags, `CLI`, priority, waiting programs, errors, options)

## Implementation Details

- **Memory:** 64KB address space (0x0000-0xFFFF)
- **Stack:** Located at 0x0100-0x01FF (standard 6502 stack page)
- **Registers:** A (accumulator), X, Y (index), PC (program counter), SP (stack pointer), P (status flags)
- **Status Flags:** N (negative), V (overflow), B (break), D (decimal), I (interrupt disable), Z (zero), C (carry)
- **Cycle counting:** Provided for simulation limits and progress reporting. Exact 6502 timing is not guaranteed because conditional branches and page boundary crossings are not modeled.
- **BRK Instruction:** Halts execution
- **JMP \*:** Halts execution 

## License

See LICENSE file for details.

## how to create binary
pip install pyinstaller
pyinstaller --onefile simulator.py
