# Package constraints

- G8R6 internally joins PB1/PB5, PA12/PC14 and PA13/PC15. Never drive
  both members of a pair. Reserve each physical pin once in the allocator
  ([DS0](facts.md) pin table notes 5–6, pp. 18–19). The
  [SDK GPIO driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  programs each GPIO bank separately.
