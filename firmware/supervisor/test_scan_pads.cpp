#include "../lib/test.hpp"
#include "scan_pads.hpp"

#include <cstddef>
#include <cstdint>

TEST_CASE(scan_slew_clears_only_the_two_output_bits) {
    supervisor::PadClear clear{};
    clear.voltage_select = 1;
    supervisor::select_slow_scan_edges(clear);
    EXPECT(supervisor::pads_clear_base == 0x4001f000u);
    EXPECT(clear.voltage_select == 1);
    for (std::size_t i = 0; i < clear.gpio.size(); ++i) {
        const uint32_t mask = clear.gpio[i];
        // Decode the write at the hardware offset, independently of the pin map.
        const auto offset = offsetof(supervisor::PadClear, gpio) + (sizeof(uint32_t) * i);
        EXPECT(mask == ((offset == 0x4c || offset == 0x58) ? 1u : 0u));
    }
}
