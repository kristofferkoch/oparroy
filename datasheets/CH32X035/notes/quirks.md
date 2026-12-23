# Package constraints

- G8R6 internally joins PB1/PB5, PA12/PC14 and PA13/PC15. Never drive
  both members of a pair. Reserve each physical pin once in the allocator
  ([DS0](facts.md) pin table notes 5–6, pp. 18–19). The
  [SDK GPIO driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  programs each GPIO bank separately.
- PC17 high at power-up selects BOOT (DS0 Table 2-1 note 8). Avoid a
  live idle-high RX there. DS0 Table 2-3 remap 5 puts USART4 TX on
  PC17 and RX on PC16. The [SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  names partial remap 5 but the [header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)
  lists partial 1–4 and full 7. Full does not select 5.
- G8R6 also joins PC10/PC17 and PC11/PC16. In USB mode leave PC10
  and PC11 floating ([DS0](facts.md) Table 2-1 note 4). PC10 shares
  the BOOT pin even when firmware addresses GPIO bit 10.
- The [GPIO driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  uses a per-port shadow initialized to 0x44444444 for CFGHR (bits 8–15)
  when the word at 0x1FFFF704 masked by 0xF0 is zero. Otherwise it reads
  CFGHR directly. DS0 gives no reason. Check the part before relying on
  read-modify-write to retain PB9 PWM while configuring PB10 debug TX.
- Despite its name, [GPIO_IPD_Unused](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  enables **pull-ups**. Its G8R branch matches the word at 0x1FFFF704
  after clearing mask 0xF1 against 0x035B0600. It selects PA8–11,
  PA14–23, PB2, PB13–23, PC0–2, PC4–9, PC12–13 and PC20. These
  exclude both members of the five joined pairs.
- [DBGMCU_GetCHIPID](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_dbgmcu.c)
  reads 0x1FFFF704 and lists 0x035B06x1 for G8R. This identifies a
  device type. DS0 p. 1 advertises a unique ID but this SDK call
  does not establish a per-node identifier. Verify the UID source
  before using it for inventory.
- [FLASH_UserOptionByteConfig](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
  calls the void helper `FLASH_OptionBytePR`, which erases and
  reprograms the option area. The caller can return `FLASH_COMPLETE`
  without comparing the result to the request. Never treat that return
  value as evidence of the reset or watchdog setting.
- The [watchdog example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/IWDG/IWDG/User/main.c)
  reloads and enables immediately after programming. The
  [driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_iwdg.c) exposes PVU and RVU
  update flags. The example does not poll either. Check the first
  timeout separately from subsequent intervals.
