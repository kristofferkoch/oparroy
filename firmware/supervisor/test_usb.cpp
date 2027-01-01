#include "../lib/array.hpp"
#include "../lib/span.hpp"
#include "../lib/test.hpp"
#include "scan.hpp"
#include "tile_startup.hpp"
#include "usb.hpp"
#include "x035_scan.hpp"

#include <cstdint>

namespace {
using supervisor::Action;
using supervisor::Exchange;
constexpr lib::Span<char> build{"abc", 3};

// Physical stage order, independent of the packet packing. A rig can
// loop back under clear. On the board SH/LD stays low until permission.
enum class Mode : uint8_t { Protected, Fixture, Enabled };

struct ChainState {
    lib::Array<bool, 104> stages{};
    Mode mode{Mode::Protected};
    unsigned edges{};
    unsigned samples{};
    unsigned ticks{};
    unsigned last_edge{};
    unsigned acquisitions{};
    unsigned revoke_at{10000};
    unsigned fault_at{10000};
    unsigned invert_at{10000};
    bool driving{};
    bool high{};
    bool input{};
    bool observed{};
    bool latched{};
    unsigned settles_at{};
};

struct Chain : ChainState {
    [[nodiscard]] bool usb_authorized() const {
        return edges < revoke_at;
    }
    // An authorized diagnostic must never enter the tile control path.
    static void disarm_debug() {
        EXPECT(false);
    }
    static void disable_outputs() {
        EXPECT(false);
    }
    static void enable_outputs() {
        EXPECT(false);
    }
    static void idle_commit() {
        EXPECT(false);
    }
    static void drain_pots() {
        EXPECT(false);
    }
    static void delay_us(uint32_t /*duration*/) {
        EXPECT(false);
    }
    static bool shift(bool /*bit*/) {
        EXPECT(false);
        return false;
    }
    static bool outputs_enabled() {
        return false;
    }
    static bool debug_safe() {
        return true;
    }
    static bool commit_high() {
        return true;
    }
    static uint32_t now_us() {
        return 0;
    }

    [[nodiscard]] bool safe() const {
        return edges < fault_at;
    }
    void acquire() {
        EXPECT(!driving && !high);
        ++acquisitions;
        driving = true;
    }
    void release() {
        EXPECT(driving && !high);
        driving = false;
    }
    void data(bool bit) {
        EXPECT(driving && !high);
        input = bit;
    }
    void wait_half_period() {
        ++ticks;
        if (settles_at != 0 && ticks >= settles_at) {
            observed = latched;
        }
    }
    bool sample() {
        EXPECT(!high && samples == edges);
        ++samples;
        const bool output = mode == Mode::Protected ? observed : stages[0];
        return output != (edges == invert_at);
    }
    void clock(bool level) {
        EXPECT(level != high);
        high = level;
        if (!level) {
            return;
        }
        EXPECT(samples == edges + 1);
        EXPECT(edges == 0 || ticks - last_edge >= 2);
        last_edge = ticks;
        ++edges;
        for (unsigned i = 1; i < stages.size(); ++i) {
            stages[i - 1] = stages[i];
        }
        stages[103] = input;
    }
    bool commit() {
        EXPECT(mode == Mode::Enabled && !high);
        // Capture the old response, then apply T0 power. Model active-low
        // rail feedback with a settling time longer than one transaction.
        stages[7] = !observed;
        if (latched != stages[79]) {
            latched = stages[79];
            settles_at = ticks + 500;
        }
        return true;
    }
};

void check_reply(Exchange& exchange, unsigned length, lib::Span<uint8_t> packet) {
    if (length > 1024) {
        EXPECT(exchange.size() == 1 && exchange.data()[0] == 255);
    } else {
        EXPECT(exchange.size() == length);
        for (unsigned i = 0; i < length; ++i) {
            EXPECT(exchange.data()[i] == packet[i % 64]);
        }
    }
}

void check_completion(Exchange& exchange, unsigned length) {
    if (length % 64 == 0) {
        EXPECT(exchange.sent(length) == Action::Terminate);
        EXPECT(exchange.sent(0) == Action::Receive);
    } else {
        EXPECT(exchange.sent(exchange.size()) == Action::Receive);
    }
}

TEST_CASE(usb_short_and_aligned_transfers) {
    Exchange exchange;
    Chain bus;
    lib::Array<uint8_t, 64> packet{};
    packet[0] = 2;
    for (unsigned length = 1; length <= 1025; ++length) {
        for (unsigned i = 0; i < length / 64; ++i) {
            EXPECT(exchange.receive(packet, build, bus) == Action::Receive);
        }
        EXPECT(exchange.receive({packet.data(), length % 64}, build, bus) == Action::Reply);
        check_reply(exchange, length, packet);
        check_completion(exchange, length);
        EXPECT(exchange.size() == 0);
    }
}

TEST_CASE(usb_reset_drops_a_partial_oversize_request) {
    Exchange exchange;
    Chain bus;
    lib::Array<uint8_t, 64> packet{};
    for (unsigned i = 0; i < 18; ++i) {
        EXPECT(exchange.receive(packet, build, bus) == Action::Receive);
    }
    exchange.reset();
    packet[0] = 1;
    EXPECT(exchange.receive({packet.data(), 1}, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 4 && exchange.data()[0] == 1 && exchange.data()[3] == 'c');
    EXPECT(exchange.sent(4) == Action::Receive);
}

TEST_CASE(usb_invalid_requests) {
    Exchange exchange;
    Chain bus;
    lib::Array<uint8_t, 64> packet{};
    // A bare ZLP must never reuse the previous ECHO header.
    packet[0] = 2;
    EXPECT(exchange.receive({packet.data(), 1}, build, bus) == Action::Reply);
    EXPECT(exchange.sent(1) == Action::Receive);
    for (unsigned i = 0; i < 3; ++i) {
        packet[0] = i == 1 ? 99 : 1;
        EXPECT(exchange.receive({packet.data(), i}, build, bus) == Action::Reply);
        EXPECT(exchange.size() == 1 && exchange.data()[0] == 255);
        EXPECT(exchange.sent(1) == Action::Receive);
    }
}

using Request = lib::Array<uint8_t, 16>;
constexpr Request tagged{
    {3, 0xf4, 1, 0, 0, 0xa5, 0x5a, 1, 0x80, 0x33, 0xcc, 0x11, 0x22, 0x44, 0x88, 0x81}};

TEST_CASE(scan_needs_the_powered_image_and_an_exact_fresh_grant) {
    Exchange exchange;
    Chain bus;
    EXPECT(exchange.receive(tagged, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 1 && exchange.data()[0] == 255);
    EXPECT(exchange.sent(1) == Action::Receive);
    for (const unsigned ma : lib::Array<unsigned, 4>{{100, 499, 501, 756}}) {
        auto bad = tagged;
        bad[1] = static_cast<uint8_t>(ma & 255U);
        bad[2] = static_cast<uint8_t>(ma >> 8U);
        EXPECT(exchange.receive<true>(bad, build, bus) == Action::Reply);
        EXPECT(exchange.size() == 1 && exchange.data()[0] == 255);
        EXPECT(exchange.sent(1) == Action::Receive);
    }
    EXPECT(bus.acquisitions == 0 && bus.edges == 0);
}

TEST_CASE(scan_does_not_reuse_a_previous_grant) {
    Exchange exchange;
    Chain bus;
    EXPECT(exchange.receive<true>(tagged, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 28 && exchange.state() == supervisor::StartupStatus::Waiting);
    EXPECT(exchange.sent(28) == Action::Receive);
    constexpr lib::Array<uint8_t, 14> legacy{{3}};
    EXPECT(exchange.receive<true>(legacy, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 1 && exchange.data()[0] == 255);
    EXPECT(bus.acquisitions == 1 && bus.edges == 312);
}

TEST_CASE(scan_revocation_stops_before_the_next_clock_even_during_flush) {
    for (unsigned edge = 0; edge <= 312; ++edge) {
        Exchange exchange;
        Chain bus;
        bus.revoke_at = edge;
        EXPECT(exchange.receive<true>(tagged, build, bus) == Action::Reply);
        EXPECT(exchange.size() == 1 && exchange.data()[0] == 255);
        EXPECT(bus.edges == edge && !bus.high && !bus.driving);
        EXPECT(bus.acquisitions == (edge == 0 ? 0U : 1U));
    }
}

TEST_CASE(scan_fixture_echo_and_zero_flush) {
    Exchange exchange;
    Chain bus;
    bus.mode = Mode::Fixture;
    bus.stages[0] = true;
    EXPECT(exchange.receive<true>(tagged, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 28 && exchange.data()[0] == 3);
    EXPECT(exchange.data()[1] == 1 && exchange.data()[27] == 1);
    for (unsigned i = 0; i < supervisor::ScanWord{}.size(); ++i) {
        EXPECT(exchange.data()[14 + i] == tagged[3 + i]);
    }
    EXPECT(bus.edges == 312 && bus.samples == 312 && !bus.driving);
    for (const bool bit : bus.stages) {
        EXPECT(!bit);
    }
}

TEST_CASE(scan_detects_every_single_bit_error_in_the_second_pass) {
    for (unsigned bit = 0; bit < 104; ++bit) {
        Exchange exchange;
        Chain bus;
        bus.mode = Mode::Fixture;
        bus.invert_at = 104 + bit;
        EXPECT(exchange.receive<true>(tagged, build, bus) == Action::Reply);
        EXPECT(exchange.size() == 28 && exchange.data()[27] == 0);
        EXPECT(bus.edges == 312 && !bus.driving);
    }
}

TEST_CASE(protected_scan_reports_parallel_load) {
    Exchange exchange;
    Chain bus;
    bus.observed = true;
    EXPECT(exchange.receive<true>(tagged, build, bus) == Action::Reply);
    for (unsigned i = 1; i < 27; ++i) {
        EXPECT(exchange.data()[i] == 0xff);
    }
    EXPECT(exchange.data()[27] == 0);
    EXPECT(bus.edges == 312 && !bus.driving && !bus.latched);
}

void reject_scan(lib::Span<const uint8_t> request, unsigned fault_at) {
    Chain bus;
    bus.fault_at = fault_at;
    Exchange exchange;
    EXPECT(exchange.receive<true>(request, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 1 && exchange.data()[0] == 255);
    EXPECT(!bus.driving && !bus.high && bus.edges == fault_at);
}

TEST_CASE(scan_refuses_invalid_requests_before_driving_and_releases_on_fault) {
    Chain bus;
    Exchange exchange;
    auto bad = tagged;
    bad[3] = 1;
    EXPECT(exchange.receive<true>(bad, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 1 && bus.edges == 0);
    EXPECT(exchange.sent(1) == Action::Receive);
    bad = tagged;
    bad[15] |= 4U;
    EXPECT(exchange.receive<true>(bad, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 1 && bus.edges == 0);
    EXPECT(exchange.sent(1) == Action::Receive);
    EXPECT(exchange.receive<true>({tagged.data(), 15}, build, bus) == Action::Reply);
    EXPECT(exchange.size() == 1 && bus.edges == 0);
    reject_scan(tagged, 0);
    reject_scan(tagged, 53);
    reject_scan(tagged, 207);
    reject_scan(tagged, 250);
}

bool read_rail(Chain& bus) {
    supervisor::ScanWord word{};
    constexpr auto power = x035_scan::tx::t0_power_on;
    word[power / 8] = 1U << (power % 8);
    supervisor::ScanCapture capture{};
    EXPECT(supervisor::scan_pair(bus, word, capture));
    EXPECT(supervisor::echo_matches(word, capture.second));
    EXPECT(bus.commit());
    constexpr auto sense = x035_scan::rx::t0_3v3n;
    return (capture.first[sense / 8] & (1U << (sense % 8))) == 0;
}

TEST_CASE(only_a_settled_capture_can_report_power_in_frame_n_plus_two) {
    Chain bus;
    bus.mode = Mode::Enabled;
    bus.stages[7] = true;
    bus.acquire();
    EXPECT(!read_rail(bus)); // N applies power after capture.
    EXPECT(bus.latched && !bus.observed);
    for (unsigned i = 0; i < 500; ++i) {
        bus.wait_half_period();
    }
    EXPECT(!read_rail(bus)); // N+1 shifts old feedback, then captures the settled rail.
    EXPECT(read_rail(bus));  // N+2 shifts the response.
    bus.release();
}

TEST_CASE(early_recapture_delays_the_response_another_frame) {
    Chain bus;
    bus.mode = Mode::Enabled;
    bus.stages[7] = true;
    bus.acquire();
    EXPECT(!read_rail(bus));
    EXPECT(!read_rail(bus));
    EXPECT(!bus.observed);
    EXPECT(!read_rail(bus));
    EXPECT(bus.observed);
    EXPECT(read_rail(bus));
    bus.release();
}

TEST_CASE(usb_discovery_and_reset_share_the_capability_reply) {
    using supervisor::Control;
    using supervisor::control;
    EXPECT(control({0xc0, 0, 0, 0, 64}) == Control::Discover);
    EXPECT(control({0xc0, 1, 0, 0, 64}) == Control::Restart);
    EXPECT(control({0xc0, 1, 1, 0, 64}) == Control::Bootsel);
    constexpr lib::Array<uint8_t, 9> expected{'O', 'P', 'A', 'R', 'R', 'O', 'Y', 2, 0x06};
    static_assert(expected.size() == supervisor::capabilities.size());
    for (unsigned i = 0; i < expected.size(); ++i) {
        EXPECT(supervisor::capabilities[i] == expected[i]);
    }
}

TEST_CASE(usb_bitmap_spans_sparse_and_high_request_types) {
    constexpr auto reply = supervisor::capability_reply<254, 7, 8, 0>();
    static_assert(reply.size() == 40);
    EXPECT(reply[8] == 0x81);
    EXPECT(reply[9] == 0x01);
    for (unsigned i = 10; i < 39; ++i) {
        EXPECT(reply[i] == 0);
    }
    EXPECT(reply[39] == 0x40);
}

TEST_CASE(usb_malformed_control_requests_stall) {
    using supervisor::Control;
    using supervisor::control;
    EXPECT(control({0x40, 1, 0, 0, 0}) == Control::Stall);
    EXPECT(control({0x40, 1, 0, 0, 64}) == Control::Stall);
    EXPECT(control({0xc1, 1, 0, 0, 64}) == Control::Stall);
    EXPECT(control({0xc0, 0, 1, 0, 64}) == Control::Stall);
    EXPECT(control({0xc0, 2, 0, 0, 64}) == Control::Stall);
    EXPECT(control({0xc0, 1, 256, 0, 64}) == Control::Stall);
    EXPECT(control({0xc0, 1, 0, 1, 64}) == Control::Stall);
    EXPECT(control({0xc0, 1, 0, 0, 9}) == Control::Stall);
}
} // namespace
