#include "../lib/array.hpp"
#include "../lib/test.hpp"
#include "scan_pads.hpp"

#include <cstddef>
#include <cstdint>

TEST_CASE(scan_slew_clears_only_the_two_output_bits) {
    supervisor::PadBank clear{};
    clear.voltage_select = 1;
    supervisor::select_slow_scan_edges(clear);
    EXPECT(supervisor::pads_clear_base == 0x4001f000u);
    EXPECT(clear.voltage_select == 1);
    for (std::size_t i = 0; i < clear.gpio.size(); ++i) {
        const uint32_t mask = clear.gpio[i];
        // Decode the write at the hardware offset, independently of the pin map.
        const auto offset = offsetof(supervisor::PadBank, gpio) + (sizeof(uint32_t) * i);
        EXPECT(mask == ((offset == 0x4c || offset == 0x58) ? 1u : 0u));
    }
}

TEST_CASE(scan_trials_select_all_eight_settings_on_outputs_only) {
    using supervisor::ScanDrive;
    using supervisor::ScanSlew;
    EXPECT(supervisor::pads_set_base == 0x4001e000u);
    constexpr lib::Array<ScanDrive, 4> drives{
        {ScanDrive::Ma2, ScanDrive::Ma4, ScanDrive::Ma8, ScanDrive::Ma12}};
    constexpr lib::Array<ScanSlew, 2> slews{{ScanSlew::Slow, ScanSlew::Fast}};
    constexpr lib::Array<uint32_t, 8> expected{{0, 1, 0x10, 0x11, 0x20, 0x21, 0x30, 0x31}};
    for (std::size_t index = 0; index < expected.size(); ++index) {
        const auto drive = drives[index / 2];
        const auto slew = slews[index % 2];
        supervisor::PadBank clear{};
        supervisor::PadBank set{};
        set.gpio[18] = 0xffu;
        set.gpio[19] = 0xffu;
        set.gpio[21] = 0xffu;
        supervisor::set_scan_trial(clear, set, drive, slew);
        for (std::size_t i = 0; i < clear.gpio.size(); ++i) {
            const bool output = i == 18 || i == 19 || i == 21;
            EXPECT(clear.gpio[i] == (output ? 0x31u : 0u));
            EXPECT(set.gpio[i] == (output ? expected[index] : 0u));
        }
    }
}

TEST_CASE(debug_rx_inhibits_output_and_retains_the_pull_down) {
    supervisor::PadBank bank{};
    EXPECT(supervisor::pads_base == 0x4001c000u);
    for (uint32_t prior = 0; prior < 256; ++prior) {
        bank.gpio[13] = prior;
        const bool output_disabled = (prior & 0x80u) != 0;
        const bool input_enabled = (prior & 0x40u) != 0;
        const bool pull_down_only = (prior & 0x0cu) == 4u;
        EXPECT(supervisor::debug_rx_ready(bank) ==
               (output_disabled && input_enabled && pull_down_only));
        supervisor::configure_debug_rx(bank);
        EXPECT(supervisor::debug_rx_ready(bank));
        EXPECT(bank.gpio[13] == 0xd6u);
    }
    EXPECT(bank.voltage_select == 0);
    for (std::size_t i = 0; i < bank.gpio.size(); ++i) {
        if (i != 13) {
            EXPECT(bank.gpio[i] == 0);
        }
    }
}
