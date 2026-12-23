#include "../lib/klee.hpp"
#include "../lib/range.hpp"
#include "duplex.hpp"
#include "loopback.hpp"
#include "register_model.hpp"

#include <cstdint>

// Any corruption of either received packet fails the trial, even if
// counts, DMA flags and wire status all report successful completion.
extern "C" void klee_loopback() {
    x035::Rcc rcc{};
    rcc.cfgr0 = 0x50;
    x035::Dma dma{};
    x035::Usart left{};
    x035::Usart right{};
    const uint32_t remap = 0;
    uint32_t gpio_a = 0x44444444;
    uint32_t gpio_b = 0x44444444;
    x035::Board board{rcc, remap, dma, left, gpio_a, right, gpio_b};
    uint64_t west = 0;
    uint64_t east = 0;
    klee_make_symbolic(&west, sizeof(west), "west");
    klee_make_symbolic(&east, sizeof(east), "east");
    auto transfer = [&](x035::Storage& first, x035::Storage& second) {
        for (auto i : lib::irange(8u)) {
            first.incoming[i] = static_cast<uint8_t>(second.outgoing[i] ^ (west >> (8u * i)));
            second.incoming[i] = static_cast<uint8_t>(first.outgoing[i] ^ (east >> (8u * i)));
        }
        for (auto& channel : dma.channels) {
            channel.cntr = 0;
        }
        dma.intfr = 0x02200220;
        x035::RegisterModel::inject(left, 0xc0);
        x035::RegisterModel::inject(right, 0xc0);
    };
    const auto result = board.run(transfer);
    KLEE_PROVE(result == ((west | east) == 0 ? x035::Result::Pass : x035::Result::Data))
}
