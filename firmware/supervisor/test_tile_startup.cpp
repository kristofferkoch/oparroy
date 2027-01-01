#include "../lib/array.hpp"
#include "../lib/span.hpp"
#include "../lib/test.hpp"
#include "tile_startup.hpp"
#include "usb.hpp"

#include <cstdint>

namespace {
using supervisor::StartupStatus;
struct ScanState {
    lib::Array<bool, 104> bits{};
    lib::Array<uint32_t, 11> edges{};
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
    bool draining{};
    unsigned powered{};
    unsigned cuts{};
    uint32_t clear_start{};
    bool storage_clear{};
    uint32_t release_time{};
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
    void drain_pots() {
        EXPECT(!gpio22 && powered != 0 && debug_safe());
        draining = true;
    }
    void disable_outputs() {
        clear_start = timer;
        gpio22 = true;
        powered = 0;
    }
    void enable_outputs() {
        EXPECT(gpio22 && debug_safe() && commit_level);
        EXPECT(shifts == 104 && commits == 0);
        for (const bool bit : bits) {
            EXPECT(!bit);
        }
        // Model clear asserting after 5 us and releasing 5 us after
        // GPIO22 falls. The gated rising edge sees storage under clear.
        storage_clear = timer - clear_start >= 5U;
        EXPECT(storage_clear);
        release_time = timer;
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
        EXPECT(timer - release_time >= 10U);
        edges[commits] = timer;
        EXPECT(!gpio22 && debug_safe() && commit_level);
        // Independently decode the protected board wire positions.
        constexpr lib::Array<unsigned, 8> expected{{79, 71, 61, 43, 39, 31, 23, 95}};
        if (!draining) {
            powered = commits;
        } else if (cuts++ != 0) {
            EXPECT(timer - edges[commits - 1] >= 6000U);
            powered = 0;
        }
        for (unsigned i = 0; i < bits.size(); ++i) {
            bool high = draining && i == 64;
            for (unsigned j = 0; j < powered; ++j) {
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
        EXPECT(startup.poll(bus) == StartupStatus::Starting);
        EXPECT(bus.commits == i + 1);
        EXPECT(bus.edges[i] - bus.edges[i - 1] >= 5000U);
    }
}
} // namespace

TEST_CASE(startup_rejects_every_extra_control_and_missing_enable) {
    constexpr lib::Array<unsigned, 8> positions{{79, 71, 61, 43, 39, 31, 23, 95}};
    supervisor::TileFrame frame{};
    for (unsigned count = 0; count <= positions.size(); ++count) {
        EXPECT(supervisor::valid_tile_frame(frame, count, false));
        for (unsigned bit = 0; bit < frame.size(); ++bit) {
            frame[bit] = !frame[bit];
            EXPECT(!supervisor::valid_tile_frame(frame, count, false));
            EXPECT(supervisor::valid_tile_frame(frame, count, true) == (bit == 64));
            frame[bit] = !frame[bit];
        }
        if (count < positions.size()) {
            frame[positions[count]] = true;
        }
    }
    EXPECT(!supervisor::valid_tile_frame(frame, 9, false));
}

TEST_CASE(startup_spaces_real_edges_across_wrap_and_missed_polls) {
    supervisor::TileStartup startup;
    Scan bus{};
    EXPECT(startup.poll(bus) == StartupStatus::Waiting);
    EXPECT(bus.gpio22 && bus.debug_safe() && bus.commits == 0);
    bus.timer = 0xfffff800U;
    start_first(startup, bus);
    check_intervals(startup, bus);
    bus.timer += 4999U;
    EXPECT(startup.poll(bus) == StartupStatus::Starting);
    ++bus.timer;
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

namespace {
// A power transaction must never dispatch the diagnostic scan.
struct PowerBus : Scan {
    PowerBus() {
        disable_outputs();
        disarm_debug();
    }
    static bool safe() {
        EXPECT(false);
        return false;
    }
    static void acquire() {}
    static void release() {}
    static void clock(bool /*level*/) {}
    static void data(bool /*level*/) {}
    static void wait_half_period() {}
    static bool sample() {
        return false;
    }
};

using supervisor::Action;
constexpr lib::Array<uint8_t, 3> start{{4, 0xf4, 1}};
constexpr lib::Array<uint8_t, 1> status_request{{5}};
constexpr lib::Array<uint8_t, 1> shutdown_request{{6}};
constexpr lib::Array<uint8_t, 16> diagnostic{{3, 0xf4, 1}};

struct FixtureState {
    PowerBus bus;
    supervisor::Exchange usb{};
};

struct Fixture : FixtureState {
    template <bool Powered = true>
    void request(lib::Span<const uint8_t> message, uint8_t expected) {
        EXPECT(usb.receive<Powered>(message, {"abc", 3}, bus) == Action::Reply);
        if (expected == 255) {
            EXPECT(usb.size() == 1 && usb.data()[0] == 255);
        } else {
            EXPECT(usb.size() == 2 && usb.data()[0] == message[0]);
            EXPECT(usb.data()[1] == expected);
        }
        EXPECT(usb.sent(usb.size()) == Action::Receive);
    }

    void advance(uint32_t elapsed) {
        bus.timer += elapsed;
        usb.service(bus);
    }

    void ramp(unsigned count) {
        bus.authorized = true;
        request(start, 1);
        advance(10);
        EXPECT(bus.storage_clear && bus.releases == 1);
        advance(10);
        EXPECT(bus.commits == 1 && bus.powered == 0);
        for (unsigned i = 0; i < count; ++i) {
            advance(5000);
            EXPECT(bus.powered == i + 1);
        }
    }

    void check_fault() {
        const unsigned before = bus.commits;
        bus.authorized = true;
        bus.corrupt = false;
        bus.reject = false;
        usb.reset();
        advance(10000);
        request(status_request, 3);
        request(start, 255);
        request(shutdown_request, 3);
        request(diagnostic, 255);
        EXPECT(bus.gpio22 && bus.debug_safe() && bus.powered == 0);
        EXPECT(bus.commits == before);
    }
};

TEST_CASE(usb_configuration_and_partial_permissions_cannot_start_tiles) {
    Fixture rig;
    EXPECT(supervisor::power_capabilities[8] == 0x7e);
    rig.request(start, 255);
    rig.bus.authorized = true;
    rig.advance(10000);
    rig.request(status_request, 0);
    rig.request<false>(start, 255);
    constexpr lib::Array<uint8_t, 3> low{{4, 0xf3, 1}};
    constexpr lib::Array<uint8_t, 3> high{{4, 0xf5, 1}};
    constexpr lib::Array<uint8_t, 2> malformed{{6, 0}};
    rig.request(low, 255);
    rig.request(high, 255);
    rig.request({start.data(), 1}, 255);
    rig.request(malformed, 255);
    rig.request(shutdown_request, 0);
    EXPECT(rig.bus.gpio22 && rig.bus.debug_safe() && rig.bus.shifts == 0 && rig.bus.releases == 0);
}

TEST_CASE(usb_blocks_scan_through_the_last_ramp_and_while_running) {
    Fixture rig;
    rig.ramp(8);
    rig.advance(4999);
    rig.request(status_request, 1);
    rig.request(diagnostic, 255);
    rig.advance(1);
    rig.request(status_request, 2);
    rig.request(diagnostic, 255);
    EXPECT(rig.bus.commits == 9);
    rig.request(shutdown_request, 4);
    rig.advance(6001);
    rig.request(status_request, 5);
}

TEST_CASE(planned_stop_disarms_each_partial_ramp_and_holds_drain_across_wrap) {
    for (unsigned count = 1; count <= 8; ++count) {
        Fixture rig;
        rig.ramp(count);
        rig.request(status_request, 1);
        rig.request(start, 255);
        rig.request(diagnostic, 255);
        rig.bus.timer = 0xfffffc00U;
        rig.request(shutdown_request, 4);
        EXPECT(rig.bus.draining && rig.bus.cuts == 1 && rig.bus.powered == count);
        rig.advance(6000);
        rig.request(shutdown_request, 4);
        EXPECT(!rig.bus.gpio22 && rig.bus.powered == count);
        rig.advance(1);
        rig.request(status_request, 5);
        EXPECT(rig.bus.cuts == 2 && rig.bus.commits == count + 3);
        EXPECT(rig.bus.gpio22 && rig.bus.debug_safe() && rig.bus.powered == 0);
        rig.request(start, 255);
        rig.request(shutdown_request, 5);
    }
}

TEST_CASE(stop_before_first_power_edge_never_enables_a_tile) {
    for (unsigned phase = 0; phase < 3; ++phase) {
        Fixture rig;
        rig.bus.authorized = true;
        rig.request(start, 1);
        for (unsigned i = 0; i < phase; ++i) {
            rig.advance(10);
        }
        rig.request(diagnostic, 255);
        rig.request(shutdown_request, 5);
        rig.request(diagnostic, 255);
        rig.advance(20000);
        EXPECT(rig.bus.gpio22 && !rig.bus.draining && rig.bus.powered == 0);
        EXPECT(rig.bus.commits <= 1);
    }
}

TEST_CASE(transient_usb_loss_survives_remount_and_exchange_reset) {
    for (unsigned phase = 0; phase < 13; ++phase) {
        Fixture rig;
        rig.bus.authorized = true;
        rig.request(start, 1);
        for (unsigned i = 0; i < phase && i < 10; ++i) {
            rig.advance(5000);
        }
        if (phase >= 11) {
            rig.advance(5000);
        }
        if (phase == 12) {
            rig.request(shutdown_request, 4);
        }
        rig.usb.revoke(rig.bus);
        rig.check_fault();
    }
}

TEST_CASE(shutdown_echo_permission_and_latch_faults_abort_without_retry) {
    for (unsigned fault = 0; fault < 6; ++fault) {
        Fixture rig;
        rig.ramp(3);
        if (fault >= 3) {
            rig.request(shutdown_request, 4);
        }
        const unsigned before = rig.bus.commits;
        rig.bus.corrupt = fault % 3 == 0;
        rig.bus.reject = fault % 3 == 1;
        rig.bus.unplug = fault % 3 == 2;
        if (fault < 3) {
            rig.request(shutdown_request, 3);
        } else {
            rig.advance(6001);
        }
        EXPECT(rig.bus.commits == before);
        rig.check_fault();
    }
}
} // namespace
