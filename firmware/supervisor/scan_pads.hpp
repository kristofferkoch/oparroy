#pragma once

#include "../lib/array.hpp"
#include "pins.hpp"

#include <cstddef>
#include <cstdint>

namespace supervisor {

// RP2040 DS 2.1.2 and 2.19.6.3. For SET and CLR write only the affected bits.
// Reserve normal access for reading or replacing a full pad configuration.
struct PadBank {
    uint32_t voltage_select;
    lib::Array<volatile uint32_t, 30> gpio;
};

inline constexpr uintptr_t pads_base = 0x4001c000u;
inline constexpr uintptr_t pads_clear_base = pads_base + 0x3000u;
static_assert(offsetof(PadBank, gpio) == 4);
static_assert(pins::srclk.bit == 18 && pins::commit.bit == 21);

static_assert(pins::dbg_rx.bit == 13 && pins::dbg_rx.package_pin == 16);
static_assert(offsetof(PadBank, gpio) + sizeof(uint32_t) * pins::dbg_rx.bit == 0x38);

// datasheets/RP2040/notes/pinout.md#uart-monitor-pad. A single normal write
// inhibits peripheral drive, enables the receiver and retains the reset pull-down.
inline void configure_debug_rx(PadBank& bank) {
    bank.gpio[pins::dbg_rx.bit] = 0xd6u;
}

[[nodiscard]] inline bool debug_rx_ready(const PadBank& bank) {
    constexpr uint32_t fields = 0xccu; // OD, IE, PUE and PDE
    return (bank.gpio[pins::dbg_rx.bit] & fields) == 0xc4u;
}

[[nodiscard]] inline bool configure_debug_rx() {
    // NOLINTNEXTLINE(performance-no-int-to-ptr) — RP2040 PADS_BANK0, normal access
    auto& bank = *reinterpret_cast<PadBank*>(pads_base);
    configure_debug_rx(bank);
    return debug_rx_ready(bank);
}

inline void select_slow_scan_edges(PadBank& clear) {
    constexpr uint32_t slewfast = 1u;
    clear.gpio[pins::srclk.bit] = slewfast;
    clear.gpio[pins::commit.bit] = slewfast;
}

// Call after pad reset and before the scan outputs take ownership.
inline void select_slow_scan_edges() {
    // NOLINTNEXTLINE(performance-no-int-to-ptr) — RP2040 pad clear alias
    select_slow_scan_edges(*reinterpret_cast<PadBank*>(pads_clear_base));
}

// Bench sweep only. Disable the three outputs before changing the two fields.
// RP2040 DS 2.1.2 and 2.19.6.3. Each alias write is atomic, the pair is not.
enum class ScanDrive : uint8_t { Ma2, Ma4, Ma8, Ma12 };
enum class ScanSlew : uint8_t { Slow, Fast };
inline constexpr uintptr_t pads_set_base = pads_base + 0x2000u;
static_assert(pins::sdo.bit == 19);

inline void set_scan_trial(PadBank& clear, PadBank& set, ScanDrive drive, ScanSlew slew) {
    constexpr uint32_t fields = 0x31u;
    const auto bits = ((static_cast<uint32_t>(drive) << 4u) | static_cast<uint32_t>(slew)) & fields;
    constexpr lib::Array<uint32_t, 3> outputs{{pins::srclk.bit, pins::sdo.bit, pins::commit.bit}};
    for (auto pin : outputs) {
        clear.gpio[pin] = fields;
        set.gpio[pin] = bits;
    }
}

inline void set_scan_trial(ScanDrive drive, ScanSlew slew) {
    // NOLINTBEGIN(performance-no-int-to-ptr) — fixed PADS_BANK0 alias addresses
    set_scan_trial(*reinterpret_cast<PadBank*>(pads_clear_base),
                   *reinterpret_cast<PadBank*>(pads_set_base), drive, slew);
    // NOLINTEND(performance-no-int-to-ptr)
}

} // namespace supervisor
