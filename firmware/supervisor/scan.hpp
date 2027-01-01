#pragma once

#include "../lib/array.hpp"
#include "x035_scan.hpp"

#include <cstdint>

namespace supervisor {

static_assert(x035_scan::clocks == 104);
using ScanWord = lib::Array<uint8_t, x035_scan::clocks / 8>;
struct ScanCapture {
    ScanWord first{};
    ScanWord second{};
};

[[nodiscard]] constexpr bool valid_pattern(const ScanWord& pattern) {
    // The delay board reserves the first two bytes and clock 98.
    return pattern[0] == 0 && pattern[1] == 0 && (pattern[12] & 4U) == 0;
}

[[nodiscard]] constexpr bool echo_matches(const ScanWord& pattern, const ScanWord& samples) {
    for (unsigned i = 0; i < pattern.size(); ++i) {
        if (pattern[i] != samples[i]) {
            return false;
        }
    }
    return true;
}

// The caller owns the pins. Each half period waits at least 1 us, including
// setup on the first bit and hold on the last. Never pulse COMMIT here.
template <typename Bus>
[[nodiscard]] bool shift_word(Bus& bus, const ScanWord& pattern, ScanWord& samples) {
    samples = {};
    for (unsigned i = 0; i < x035_scan::clocks; ++i) {
        const auto mask = static_cast<uint8_t>(1U << (i % 8U));
        bus.data((pattern[i / 8U] & mask) != 0);
        bus.wait_half_period();
        if (!bus.usb_authorized() || !bus.safe()) {
            return false;
        }
        const bool sample = bus.sample();
        bus.clock(true);
        bus.wait_half_period();
        bus.clock(false);
        if (sample) {
            samples[i / 8U] |= mask;
        }
    }
    return bus.usb_authorized() && bus.safe();
}

template <typename Bus>
[[nodiscard]] bool scan_pair(Bus& bus, const ScanWord& pattern, ScanCapture& capture) {
    return shift_word(bus, pattern, capture.first) && shift_word(bus, pattern, capture.second);
}

// Only SDO and SRCLK may become outputs. Under storage clear the protected
// board holds both 165s in parallel load. Return the actual comparison even
// when there is no loopback. Flush the tag before releasing the pins.
template <typename Bus>
[[nodiscard]] bool disarmed_scan(Bus& bus, const ScanWord& pattern, ScanCapture& capture) {
    if (!valid_pattern(pattern) || !bus.usb_authorized() || !bus.safe()) {
        return false;
    }
    bus.acquire();
    ScanWord ignored{};
    const bool ok = scan_pair(bus, pattern, capture) && shift_word(bus, ScanWord{}, ignored);
    bus.release();
    return ok;
}

} // namespace supervisor
