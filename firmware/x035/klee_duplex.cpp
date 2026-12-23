#include "../lib/klee.hpp"
#include "duplex.hpp"

#include <cstdint>

extern "C" void klee_duplex() {
    uint32_t dma = 0;
    uint16_t status = 0;
    klee_make_symbolic(&dma, sizeof(dma), "dma");
    klee_make_symbolic(&status, sizeof(status), "status");
    // Literal register bits from the channel table, independent of
    // slot arithmetic. Include all combinations of unrelated flags.
    const bool clean = (status & 0x40u) != 0 && (status & 0x20u) == 0 && (status & 15u) == 0;
    const bool left = (dma & 0x02200000u) == 0x02200000u && (dma & 0x08800000u) == 0;
    const bool right = (dma & 0x220u) == 0x220u && (dma & 0x880u) == 0;
    KLEE_PROVE(x035::Link<x035::Port::Left>::complete(dma, status) == (left && clean))
    KLEE_PROVE(x035::Link<x035::Port::Right>::complete(dma, status) == (right && clean))
}
