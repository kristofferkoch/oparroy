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
checks the initial jump, vector slots, data seed and RAM boundaries.
The stack reservation is a budget. Peak use remains unmeasured.

The [reset path](reset.S) masks interrupts, sets the global and stack
pointers, installs a separate 55-word trap table, copies initialized
data and clears BSS. It branches directly into [freestanding C++](smoke.cpp).
Keep the reset clock and leave GPIO, SDI and option bytes untouched.
This small image omits the SDK performance and nesting setup. Every
defined exception or interrupt handler parks at `x035_trap`.

For the stock-board test, first verify the [reset and debug wiring](../../datasheets/CH32X035/notes/startup.md#reset-and-debug-access).
Observe the PC and the `x035_smoke()::status` word with a two-wire probe
after a cold and a warm reset. Expect 0x600D0350 and a PC in the final
loop. A bad data seed or uncleared status gives 0xBAD00350. Each run
clears the seed and writes a nonzero status so a warm reset exercises
both initializations when SRAM survives. Check that execution actually
restarts before accepting a repeated marker. The build cannot establish
boot, flash programming, stack high water, watchdog restart or recovery.
