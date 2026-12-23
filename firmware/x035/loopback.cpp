#include "loopback.hpp"
#include "duplex.hpp"

#include <cstdint>

namespace {
// Physical registers only. Every address is fixed at compile time.
template <typename T, uintptr_t Address> T& mmio() {
    // NOLINTNEXTLINE(performance-no-int-to-ptr) — G8R6 MMIO boundary
    return *reinterpret_cast<T*>(Address);
}
} // namespace

extern "C" [[noreturn]] void x035_loopback() {
    [[maybe_unused]] static constinit volatile x035::Result result{};
    result = x035::Result::Start;
    x035::Board board{
        mmio<x035::Rcc, 0x40021000u>(),
        mmio<volatile uint32_t, 0x40010004u>(), // AFIO_PCFR1
        mmio<x035::Dma, 0x40020000u>(),
        mmio<x035::Usart, x035::Link<x035::Port::Left>::base>(),
        mmio<volatile uint32_t, 0x40010800u>(), // GPIOA_CFGLR
        mmio<x035::Usart, x035::Link<x035::Port::Right>::base>(),
        mmio<volatile uint32_t, 0x40010c00u>(), // GPIOB_CFGLR
    };
    auto hardware = [](x035::Storage&, x035::Storage&) {};
    result = board.run(hardware);
    for (;;) {
        asm volatile("nop");
    }
}
