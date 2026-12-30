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

Keep the expected peer bytes separate from DMA storage. Poll
`transfer_complete()` for both DMA counts and wire completion.
Call `finish(expected)` once per side at an externally scheduled quiet
boundary or to abort at the deadline. It stops requests, checks
residual counts, flags and the final stop bit, then compares received
bytes. Scope exit also aborts an unfinished transfer. Use a fresh
`Trial` for each block and recover a faulted port before rearming it.

The duplex host suite steps byte arrivals, DMA grants and stop bits
independently. It runs two blocks on the same pair of USARTs, delays
left RX DMA to cause an overrun and checks that the right port still
receives both bytes. It holds the final right stop bit past DMA
completion. Hardware must establish timing, error retention through
DMA reads, shutdown latency, electrical margins and throughput.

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

## Scheduled AC link blocks

The [link scheduler](link_scheduler.hpp) uses normal-mode byte DMA and
keeps independent RX and TX state per port. The board supplies clocks,
pin mux, the captured 64-bit interval, and the qualified mark and quiet
boundaries. On the left, the scheduler disables the TIM2 CH4 DMA request
and clears its shared channel before applying the measured USART
divisor. On the right, it sends eight training characters and holds
sync until eight additional bit periods after observing the final stop.

Arm RX before the scheduled sync. After break or a failed receive,
arm only at a fresh mark. The scheduler discards pending UART data and
reprograms RX DMA so old buffer prefixes cannot enter the new frame.
An aligned block starts at sync. Account for inter-block filler before
arming it. Poll RX and TX independently, and finish RX at the quiet
boundary to deliver the decoded payload to its validator. A ready RX
block has completed DMA. The validator still checks integrity, identity
and freshness.

Run `meson test -C build/host x035-link-scheduler` for duplex frames,
left-side overrun and recovery, a late capture at the DMA handoff,
wire completion, mark timing and RX deadlines. Validate capture and
mark event generation, RX error retention through DMA reads, and the
quiet-boundary service budget on the kits before using this driver for
continuous forwarding.

Each port can use a [bounded transmit FIFO](link_tx_queue.hpp). Enqueue
copies the payload and reports a full FIFO to the caller. Call
`start_next(now)` at a permitted transmit boundary. The head stays
queued until the scheduler accepts it. Poll the scheduler through
the final stop bit and handle any fault before scheduling another
block. The active block lives in the scheduler buffer.

Run `meson test -C build/host x035-link-tx-queue` for staggered
transmits, full-queue rejection, FIFO wrap, and a partial left train
followed by a fresh mark while right RX and TX remain active.

## Stock-board reset test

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
first board after an observed power cycle and again after a warm
reset, then a different board once. On each halt use the matching ELF
for the first two locations and independent probe reads for the
remaining four.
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

For a tile with a recorded UID, add `--expected-uid` followed by all
24 hexadecimal digits in the printed `uid=` order, high word first.
Use the UID from the independent identification read before flashing.
The option checks that both target captures match that UID.

The output is a comparison of files. It cannot attest to probe
addresses, freshness, electrical conditions, reset order or the
identity of the flashed program. Record those with the capture.
