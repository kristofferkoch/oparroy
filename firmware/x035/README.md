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

## Dual USART DMA trial

The [one-shot driver](duplex.hpp) builds as a separate library. The
smoke image leaves both USARTs untouched. Run the register tests and
symbolic completion check in a configured host build.

```sh
meson test -C build/host x035-duplex --print-errorlogs
ninja -C build/host klee-duplex
```

For the board integration, enable [clocks and pins](../../datasheets/CH32X035/notes/usart.md),
reset the USARTs and release [shared requests](../../datasheets/CH32X035/notes/dma.md).
Reserve dedicated SRAM buffers for each side. Keep each alive until
its trial destructs. Load different outgoing sequences, bind each
with `on_chip<Port::Left>` or `on_chip<Port::Right>`, then arm both
with their respective ticks per bit before launching either. Each
side uses the same fixed byte count in both directions.

Keep the expected peer bytes separate from DMA storage. Call
`finish(expected)` once per side at an externally scheduled quiet
boundary. It stops requests, checks residual counts, flags and the
final stop bit, then compares received bytes. Scope exit also aborts
an unfinished transfer. Reset before another trial. The host models
register values only. Hardware must establish timing, error retention
through DMA reads, shutdown latency, electrical margins and throughput.

## Crossed loopback on an isolated G8R6

`x035-loopback.elf` and `x035-loopback.bin` are separate bench
artifacts. Only this image drives PA2 and PB3. Use a stock G8R6
with both TX pads free of other drivers. With power off connect PA2
to PB4 and PB3 to PA3 with short jumpers. Leave live cables and
neighbour supplies disconnected. Check the board schematic for
conflicts first. See [reset clock and pins](../../datasheets/CH32X035/notes/usart.md#reset-clock-crossed-loopback).

The [bench entry](loopback.cpp) keeps reset HCLK, pulses both USART
resets and uses 100 kbit/s nominal. Each transmitter sends eight
distinct bytes. The [trial](loopback.hpp) waits at most 32768 polls
for all four DMA completions and both final stop bits. It stops
each pair, checks its payload, releases the pins and restores
the gates before parking for the probe. Check `x035_loopback::result`
after observing a fresh start. Values 1–8 mean running, wrong clock
divider, busy gates or reset, occupied pads or remap, arm failure,
timeout, bad transfer and pass respectively.

Run `meson test -C build/host x035-loopback` for the register model.
It crosses the buffers in software and checks missing completions,
corrupted bytes and cleanup. Run `ninja -C build/host klee-loopback`
to check arbitrary corruption masks over both eight-byte packets
under clean completion flags. Verify pin waveforms, the negative
control with one jumper absent and the probe result on hardware.
This shared clock cannot qualify a cable or independent peers.

## Stock-board reset test

For the stock-board test, first verify the [reset and debug wiring](../../datasheets/CH32X035/notes/startup.md#reset-and-debug-access).
Observe the PC and the `x035_smoke()::status` word with a two-wire probe
after a cold and a warm reset. Expect 0x600D0350 and a PC in the final
loop. A bad data seed or uncleared status gives 0xBAD00350. Each run
clears the seed and writes a nonzero status so a warm reset exercises
both initializations when SRAM survives. Check that execution actually
restarts before accepting a repeated marker. The build cannot establish
boot, flash programming, stack high water, watchdog restart or recovery.
