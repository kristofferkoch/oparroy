#include <cstddef>
#include <cstdint>

namespace {
// Read-only windows onto the X035 register map. Offset zero is the
// first register in each window. Keep the option and reset words raw.
struct ResetFlags {
    std::uint32_t rstsckr;
};
static_assert(offsetof(ResetFlags, rstsckr) == 0);

struct FlashOptions {
    std::uint32_t obr;
    std::uint32_t wpr;
};
static_assert(offsetof(FlashOptions, obr) == 0);
static_assert(offsetof(FlashOptions, wpr) == 4);

struct Signature {
    std::uint16_t flacap;
    std::uint16_t reserved02;
    std::uint32_t reserved04;
    std::uint32_t uniid1;
    std::uint32_t uniid2;
    std::uint32_t uniid3;
};
static_assert(offsetof(Signature, flacap) == 0);
static_assert(offsetof(Signature, uniid1) == 0x08);
static_assert(offsetof(Signature, uniid2) == 0x0C);
static_assert(offsetof(Signature, uniid3) == 0x10);

struct Snapshot {
    std::uint32_t reset_flags;
    std::uint32_t options;
    std::uint32_t write_protection;
    std::uint32_t capacity_kib;
    std::uint32_t uid_low;
    std::uint32_t uid_middle;
    std::uint32_t uid_high;
};
static_assert(sizeof(Snapshot) == 7 * sizeof(std::uint32_t));

void capture(volatile Snapshot& snapshot) {
    // RCC_RSTSCKR (RM §3.4.8). Leave the accumulated flags intact.
    // NOLINTNEXTLINE(performance-no-int-to-ptr) — MMIO boundary
    const auto& reset = *reinterpret_cast<const volatile ResetFlags*>(0x40021024U);
    // FLASH_OBR and FLASH_WPR (RM §20.3.7–8).
    // NOLINTNEXTLINE(performance-no-int-to-ptr) — MMIO boundary
    const auto& flash = *reinterpret_cast<const volatile FlashOptions*>(0x4002201CU);
    // ESIG (RM Table 19-1). Capacity uses a halfword read.
    // NOLINTNEXTLINE(performance-no-int-to-ptr) — MMIO boundary
    const auto& signature = *reinterpret_cast<const volatile Signature*>(0x1FFFF7E0U);

    snapshot.reset_flags = reset.rstsckr;
    snapshot.options = flash.obr;
    snapshot.write_protection = flash.wpr;
    snapshot.capacity_kib = signature.flacap;
    snapshot.uid_low = signature.uniid1;
    snapshot.uid_middle = signature.uniid2;
    snapshot.uid_high = signature.uniid3;
}
} // namespace

// A probe reads the status word after reset. Keep both RAM checks visible
// even when the compiler knows the C++ initializers.
extern "C" [[noreturn]] void x035_smoke() {
    static constinit volatile std::uint32_t seed = 0x13579BDFU;
    static constinit volatile std::uint32_t status = 0;
    static constinit volatile Snapshot snapshot{};
    const bool ready = (seed == 0x13579BDFU) && (status == 0);
    seed = 0; // A second reset must reload the seed from flash.
    capture(snapshot);
    status = ready ? 0x600D0350U : 0xBAD00350U;
    // Stay here until reset so the probe can inspect RAM.
    for (;;) {
        asm volatile("nop");
    }
}
