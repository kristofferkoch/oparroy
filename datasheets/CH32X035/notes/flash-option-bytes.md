# G8R6 flash, option bytes and identity

Use the [stock memory map](startup.md#link-and-entry) and [source index](facts.md).
The user area contains 248 pages of 256 bytes each. The first starts at
0x08000000 and the last at 0x0800F700. Keep the boot loader, configuration
and option regions outside the application image (RM §20.1 Table 20-1).
The [SDK flash driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
bounds its ROM helpers to the same 0xF800 bytes. The
[BootAsUser example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/FLASH/BootAsUser/User/main.c) repurposes
the separate 3328-byte loader region. That changes the recovery path.

## Factory identity

Read the factory fields via SDI or from firmware. RM §19.1 and
§19.2 Table 19-1 permit 8-, 16- and 32-bit reads.

| Register    | Address    | Field                                  |
| ----------- | ---------- | -------------------------------------- |
| ESIG_FLACAP | 0x1FFFF7E0 | Low 16 bits give flash capacity in KiB |
| ESIG_UNIID1 | 0x1FFFF7E8 | UID bits 31:0                          |
| ESIG_UNIID2 | 0x1FFFF7EC | UID bits 63:32                         |
| ESIG_UNIID3 | 0x1FFFF7F0 | UID bits 95:64                         |

Keep all 96 bits for inventory. For a hexadecimal integer display,
print UNIID3, UNIID2, UNIID1 as eight digits each, including leading
zeros. Compare all three words through both access paths, again after
a power cycle and against a second part. The
[SDK debug driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_dbgmcu.c)
reads the device type at 0x1FFFF704. The pinned SDK supplies no
matching ESIG read helper. Use RM §19.2.1–4 for the offsets and order.
The general restriction on vendor configuration writes in RM §20.1
still applies.

## Programming and verification

The [SDK device header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)
maps FLASH at 0x40022000 (RM §20.3 Table 20-2). Keep HSI running
through all erase and program operations (RM §20.2.2). The following
describes the controller inside the MCU. A probe may abstract these
operations.

1. Check STATR (+0x0C) BSY bit 0 and CTLR (+0x10) LOCK bit 7 and
   FLOCK bit 15. RM §20.4.2 and §20.3.9 require the ordered pair
   0x45670123 then 0xCDEF89AB at KEYR (+0x04), then the same pair at
   MODEKEYR (+0x24) for fast operations. The wrong first sequence
   can fault and lock the controller until reset. The SDK uses
   `FLASH_Unlock_Fast` for both stages.
1. For a fast page erase set CTLR.FTER (17), write the page base
   to ADDR (+0x14) and set STRT (6). Wait for completion, clear
   FTER and verify erased bytes read 0xFF (RM §20.4.6,
   `FLASH_ErasePage_Fast`).
1. For a fast page write set CTLR.FTPG (16), then BUFRST (19).
   When idle, store each of 64 consecutive aligned words to its
   flash address and set BUFLOAD (18) after each word. Wait for
   BSY to clear between loads. Write the page base to ADDR, set
   STRT, wait and clear FTPG (RM §20.4.5, `FLASH_ROM_WRITE`).
1. Bound each wait. Check STATR.WRPRTERR (4) and EOP (5),
   both write-one-to-clear (RM §20.3.4). Compare the full page
   to the intended contents and relock. Preserve unrelated bytes
   on partial pages. [SDK status alone](quirks.md#platform-and-recovery)
   cannot demonstrate success.

## Read option state before bring-up

RM §20.5 Tables 20-3 and 20-4 store a byte followed by its complement.
In increasing address order the four words at 0x1FFFF800 contain the
pairs RDPR/USER, DATA0/DATA1, WRPR0/WRPR1 and WRPR2/WRPR3. A reset
reloads the options. Read OBR before interpreting PC3 or watchdog
behavior (RM §20.3.7).

| Raw FLASH_OBR (+0x1C) | Meaning                                                                   |
| --------------------- | ------------------------------------------------------------------------- |
| 0                     | OBERR, complement mismatch                                                |
| 1                     | RDPRT, read protection active                                             |
| 2                     | IWDGSW, 1 selects software start                                          |
| 3, 4                  | STOP_RST, STANDY_RST. Zero requests reset on entering the respective mode |
| 6:5                   | RST_MODE. 00 enables RST and 11 selects GPIO                              |
| 17:10, 25:18          | DATA0, DATA1                                                              |

The [SDK option reader](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
shifts OBR right by two. It drops both error and protection status.
The [SDK reset delay names](startup.md#reset-and-debug-access)
include intermediate codes that the RM leaves unexplained.

WPR (+0x20) uses active-low protection in groups of eight pages
(2 KiB). Bits 0–30 cover user flash and bit 31 covers the loader
(RM §20.3.8 and Table 20-4). Read protection also protects pages
0–7 against writes. Releasing read protection erases user flash
and requires a power-on reset to reload options (RM §§20.2.2,
20.5.4). The [SDK status helper](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
only tests RDPRT. Check OBERR separately. Preserve the stock settings
during bring-up.
