# G8R6 reset smoke image

Run in the development shell.

```sh
meson setup build/x035 --cross-file meson/cross/rv32imac.ini
ninja -C build/x035
cd build/x035/firmware/x035
cat x035-smoke-check.txt
riscv64-none-elf-objdump -d x035-smoke.elf
riscv64-none-elf-nm -nC x035-smoke.elf
```

Use the [G8R6 user boot map](../../datasheets/CH32X035/notes/startup.md#link-and-entry).
The ELF uses the zero alias. The first byte of `x035-smoke.bin`
corresponds to user flash at 0x08000000. Keep system flash intact.
The linker leaves 2048 bytes at the top of SRAM for the stack.
The [artifact check](check_image.py) reads the ELF attributes, entry,
load segments and symbols and compares the actual flash bytes. It
checks the initial jump, interrupt mask and fence, vector slots, data
seed and RAM boundaries. Reset masks global interrupts and executes
`fence.i` before touching the stack or mtvec (CH32X035 RM §7.5.2,
[WCH core header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Core/core_riscv.h)).
The entry at zero jumps to byte four. Execution starting directly at
byte four reaches the same mask.
The stack reservation is a budget. Peak use remains unmeasured.

The [reset path](reset.S) masks interrupts, sets the global and stack
pointers, installs a separate 55-word trap table, copies initialized
data and clears BSS. It branches directly into [freestanding C++](smoke.cpp).
Keep the reset clock and leave GPIO, SDI and option bytes untouched.
This small image omits the SDK performance and nesting setup. Every
defined exception or interrupt handler parks at `x035_trap`.

For the stock-board test, first verify the [reset and debug wiring](../../datasheets/CH32X035/notes/startup.md#reset-and-debug-access).
Observe the PC and the `x035_smoke::status` word with a two-wire probe
after a cold and a warm reset. Expect 0x600D0350 and a PC in the final
loop. A bad data seed or uncleared status gives 0xBAD00350. Each run
clears the seed and writes a nonzero status so a warm reset exercises
both initializations when SRAM survives. Check that execution actually
restarts before accepting a repeated marker. The build cannot establish
boot, flash programming, stack high water, watchdog restart or recovery.

## Probe snapshot

Halt in the final loop after observing a fresh success marker. Read
seven consecutive 32-bit words at the address of
`x035_smoke::snapshot` from the matching ELF symbol listing.
The firmware samples these registers before publishing status.
Compare each word against a direct probe read on the same boot.

| Word | Register      | Probe address                      | Interpretation                                                    |
| ---- | ------------- | ---------------------------------- | ----------------------------------------------------------------- |
| 0    | RCC_RSTSCKR   | 0x40021024                         | Accumulated reset flags, left uncleared (RM §3.4.8)               |
| 1    | FLASH_OBR     | 0x4002201C                         | Raw option state including error and protection bits (RM §20.3.7) |
| 2    | FLASH_WPR     | 0x40022020                         | Active-low write protection (RM §20.3.8)                          |
| 3    | ESIG_FLACAP   | 0x1FFFF7E0                         | Read 16 bits, zero-extended KiB (RM Table 19-1)                   |
| 4–6  | ESIG_UNIID1–3 | 0x1FFFF7E8, 0x1FFFF7EC, 0x1FFFF7F0 | 96-bit UID, low word first (RM Table 19-1)                        |

Compare the full UID across resets and with a second board. The
[device type](../../datasheets/CH32X035/notes/quirks.md) cannot
identify a particular unit. A repeated reset flag can predate this
boot. The success marker covers RAM startup and reaching the end
of the reads. Validate the register values separately.

## Compare probe dumps

Save three directories of **raw little-endian bytes**. Capture the
first board twice across an observed power cycle, then a different
board once. On each halt use the matching ELF for the first two
locations and independent probe reads for the remaining four.
Read only the widths listed. Do not derive direct reads from the
snapshot or read through the reserved gap after FLACAP.

| File         | Start                | Bytes |
| ------------ | -------------------- | ----- |
| status.bin   | x035_smoke::status   | 4     |
| snapshot.bin | x035_smoke::snapshot | 28    |
| reset.bin    | 0x40021024           | 4     |
| options.bin  | 0x4002201C           | 8     |
| capacity.bin | 0x1FFFF7E0           | 2     |
| uid.bin      | 0x1FFFF7E8           | 12    |

Run `uv run python -m oparroy.x035_readback first repeat other`
from the repository root. The [reader](../../src/oparroy/x035_readback.py)
requires matching words and a success marker. It rejects OBERR,
all-zero or all-one identity or capacity fields, a changing UID,
capacity or options on the same board, and a duplicate control UID.
Treat blank patterns as inconclusive reads. Reset flags may differ.
Verify capacity and protection against the intended part separately.

The output is a comparison of files. It cannot attest to probe
addresses, freshness, electrical conditions, reset order or the
identity of the flashed program. Record those with the capture.
