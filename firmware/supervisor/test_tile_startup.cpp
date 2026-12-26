#include "../lib/array.hpp"
#include "../lib/test.hpp"
#include "tile_startup.hpp"

#include <cstdint>

namespace {
using supervisor::StartupStatus;
struct ScanState {
    lib::Array<bool, 104> bits{};
    lib::Array<uint32_t, 9> edges{};
    unsigned cursor{};
    unsigned commits{};
    uint32_t timer{};
    bool authorized{};
    bool enabled{};
    bool corrupt{};
    bool reject{};
    bool unplug{};
};

struct Scan : ScanState {
    [[nodiscard]] bool usb_authorized() const {
        return authorized;
    }
    [[nodiscard]] bool outputs_enabled() const {
        return enabled;
    }
    void disable_outputs() {
        enabled = false;
    }
    void enable_outputs() {
        enabled = true;
    }
    [[nodiscard]] uint32_t now_us() const {
        return timer;
    }
    bool shift(bool bit) {
        const bool sample = bits[cursor];
        bits[cursor] = bit;
        cursor = (cursor + 1U) % 104U;
        ++timer;
        if (unplug) {
            authorized = false;
        }
        return sample != corrupt;
    }
    bool commit() {
        if (reject || commits >= edges.size()) {
            return false;
        }
        edges[commits] = timer;
        EXPECT(enabled == (commits != 0));
        // Independently decode the protected board wire positions.
        constexpr lib::Array<unsigned, 8> expected{{79, 71, 61, 43, 39, 31, 23, 95}};
        for (unsigned i = 0; i < bits.size(); ++i) {
            bool high = false;
            for (unsigned j = 0; j < commits; ++j) {
                high = high || expected[j] == i;
            }
            EXPECT(bits[i] == high);
        }
        ++commits;
        return true;
    }
};

void check_intervals(supervisor::TileStartup& startup, Scan& bus) {
    for (unsigned i = 2; i <= 8; ++i) {
        bus.timer += 4999U;
        EXPECT(startup.poll(bus) == StartupStatus::Starting);
        EXPECT(bus.commits == i);
        bus.timer += (i == 4 ? 50000U : 1U);
        const auto expected = i == 8 ? StartupStatus::Running : StartupStatus::Starting;
        EXPECT(startup.poll(bus) == expected);
        EXPECT(bus.commits == i + 1);
        EXPECT(bus.edges[i] - bus.edges[i - 1] >= 5000U);
    }
}
} // namespace

TEST_CASE(startup_spaces_real_edges_across_wrap_and_missed_polls) {
    supervisor::TileStartup startup;
    Scan bus{};
    bus.enabled = true;
    EXPECT(startup.poll(bus) == StartupStatus::Waiting);
    EXPECT(!bus.enabled && bus.commits == 0);
    bus.authorized = true;
    bus.timer = 0xfffff800U;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    EXPECT(bus.commits == 2);
    check_intervals(startup, bus);
    EXPECT(startup.poll(bus) == StartupStatus::Running);
    EXPECT(bus.commits == 9);
    bus.authorized = false;
    EXPECT(startup.poll(bus) == StartupStatus::Fault);
    EXPECT(!bus.enabled);
}

TEST_CASE(startup_never_replays_after_scan_or_usb_fault) {
    for (unsigned fault = 0; fault < 4; ++fault) {
        supervisor::TileStartup startup;
        Scan bus{};
        bus.authorized = true;
        EXPECT(startup.poll(bus) == StartupStatus::Starting);
        bus.timer += 5000U;
        bus.enabled = fault != 0;
        bus.corrupt = fault == 1;
        bus.reject = fault == 2;
        bus.unplug = fault == 3;
        EXPECT(startup.poll(bus) == StartupStatus::Fault);
        EXPECT(!bus.enabled && bus.commits == 2);
        bus.authorized = true;
        EXPECT(startup.poll(bus) == StartupStatus::Fault);
        EXPECT(!bus.enabled && bus.commits == 2);
    }
}

TEST_CASE(startup_requires_verified_zero_before_enabling) {
    supervisor::TileStartup startup;
    Scan bus{};
    bus.enabled = true;
    bus.authorized = true;
    bus.corrupt = true;
    EXPECT(startup.poll(bus) == StartupStatus::Fault);
    EXPECT(!bus.enabled && bus.commits == 0);
}
