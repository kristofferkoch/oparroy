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
    bool gpio22{};
    bool prog_request{true};
    bool debug_driven{true};
    bool commit_level{};
    unsigned shifts{};
    uint32_t last_shift{};
    unsigned releases{};
    bool corrupt{};
    bool reject{};
    bool unplug{};
};

struct Scan : ScanState {
    [[nodiscard]] bool usb_authorized() const {
        return authorized;
    }
    [[nodiscard]] bool outputs_enabled() const {
        return !gpio22;
    }
    void disarm_debug() {
        prog_request = false;
        debug_driven = false;
    }
    [[nodiscard]] bool debug_safe() const {
        return !prog_request && !debug_driven;
    }
    void idle_commit() {
        EXPECT(gpio22 && debug_safe());
        commit_level = true;
    }
    [[nodiscard]] bool commit_high() const {
        return commit_level;
    }
    void disable_outputs() {
        gpio22 = true;
    }
    void enable_outputs() {
        EXPECT(gpio22 && debug_safe() && commit_level);
        EXPECT(shifts == 104 && commits == 0);
        for (const bool bit : bits) {
            EXPECT(!bit);
        }
        ++releases;
        gpio22 = false;
    }
    [[nodiscard]] uint32_t now_us() const {
        return timer;
    }
    void delay_us(uint32_t duration) {
        timer += duration;
    }
    bool shift(bool bit) {
        // Model an arbitrarily fast synchronous transport.
        EXPECT(shifts == 0 || timer - last_shift >= 1U);
        last_shift = timer;
        EXPECT(commit_level && debug_safe());
        EXPECT(gpio22 == (shifts < 104));
        if (commits == 0) {
            EXPECT(!bit);
        }
        ++shifts;
        const bool sample = bits[cursor];
        bits[cursor] = bit;
        cursor = (cursor + 1U) % 104U;
        if (unplug) {
            authorized = false;
        }
        // With the guarded COMMIT held low, both 165s continuously load.
        // Model a high last parallel input, independent of the shifted zeros.
        return gpio22 || (sample != corrupt);
    }
    bool commit() {
        if (reject || commits >= edges.size()) {
            return false;
        }
        edges[commits] = timer;
        EXPECT(!gpio22 && debug_safe() && commit_level);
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

void flush_under_clear(supervisor::TileStartup& startup, Scan& bus) {
    bus.authorized = true;
    bus.bits[7] = true;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    EXPECT(bus.gpio22 && bus.commit_level && bus.debug_safe());
    bus.timer += 9U;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    EXPECT(bus.gpio22 && bus.shifts == 0);
    ++bus.timer;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    EXPECT(!bus.gpio22 && bus.releases == 1 && bus.commits == 0);
}

void start_first(supervisor::TileStartup& startup, Scan& bus) {
    flush_under_clear(startup, bus);
    bus.timer += 9U;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    EXPECT(bus.commits == 0 && bus.shifts == 104);
    ++bus.timer;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    EXPECT(bus.commits == 1 && bus.shifts == 312);
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    EXPECT(bus.commits == 2);
}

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
    EXPECT(startup.poll(bus) == StartupStatus::Waiting);
    EXPECT(bus.gpio22 && bus.debug_safe() && bus.commits == 0);
    bus.timer = 0xfffff800U;
    start_first(startup, bus);
    check_intervals(startup, bus);
    EXPECT(startup.poll(bus) == StartupStatus::Running);
    EXPECT(bus.commits == 9);
    bus.authorized = false;
    EXPECT(startup.poll(bus) == StartupStatus::Fault);
    EXPECT(bus.gpio22);
}

TEST_CASE(startup_never_replays_after_scan_or_usb_fault) {
    for (unsigned fault = 0; fault < 4; ++fault) {
        supervisor::TileStartup startup;
        Scan bus{};
        start_first(startup, bus);
        bus.timer += 5000U;
        bus.gpio22 = fault == 0;
        bus.corrupt = fault == 1;
        bus.reject = fault == 2;
        bus.unplug = fault == 3;
        EXPECT(startup.poll(bus) == StartupStatus::Fault);
        EXPECT(bus.gpio22 && bus.commits == 2);
        bus.authorized = true;
        EXPECT(startup.poll(bus) == StartupStatus::Fault);
        EXPECT(bus.gpio22 && bus.commits == 2);
    }
}

TEST_CASE(startup_unplug_during_preflush_blocks_release) {
    supervisor::TileStartup startup;
    Scan bus{};
    bus.authorized = true;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    bus.timer += 10U;
    bus.unplug = true;
    EXPECT(startup.poll(bus) == StartupStatus::Fault);
    EXPECT(bus.gpio22 && bus.releases == 0 && bus.commits == 0);
}

TEST_CASE(startup_guards_span_timer_wrap) {
    for (const uint32_t start : lib::Array<uint32_t, 2>{{0xfffffffcU, 0xffffff8aU}}) {
        supervisor::TileStartup startup;
        Scan bus{};
        bus.timer = start;
        start_first(startup, bus);
    }
}

TEST_CASE(startup_blocks_an_unsafe_first_latch) {
    for (unsigned fault = 0; fault < 6; ++fault) {
        supervisor::TileStartup startup;
        Scan bus{};
        flush_under_clear(startup, bus);
        bus.timer += 10U;
        bus.gpio22 = fault == 0;
        bus.commit_level = fault != 1;
        bus.prog_request = fault == 2;
        bus.debug_driven = fault == 3;
        bus.reject = fault == 4;
        bus.authorized = fault != 5;
        EXPECT(startup.poll(bus) == StartupStatus::Fault);
        EXPECT(bus.gpio22 && bus.debug_safe() && bus.commits == 0);
        EXPECT(startup.poll(bus) == StartupStatus::Fault);
    }
}

TEST_CASE(startup_checks_disarmed_pins_before_shifting) {
    supervisor::TileStartup startup;
    Scan bus{};
    bus.authorized = true;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    bus.commit_level = false;
    bus.timer += 10U;
    EXPECT(startup.poll(bus) == StartupStatus::Fault);
    EXPECT(bus.gpio22 && bus.releases == 0 && bus.shifts == 0);
}

TEST_CASE(startup_rejects_bad_zero_echo_after_release) {
    supervisor::TileStartup startup;
    Scan bus{};
    flush_under_clear(startup, bus);
    bus.corrupt = true;
    bus.timer += 10U;
    EXPECT(startup.poll(bus) == StartupStatus::Fault);
    EXPECT(bus.shifts == 209 && bus.commits == 0);
    EXPECT(bus.gpio22 && bus.debug_safe());
    bus.corrupt = false;
    EXPECT(startup.poll(bus) == StartupStatus::Fault);
}
