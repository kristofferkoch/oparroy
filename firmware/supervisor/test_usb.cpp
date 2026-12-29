#include "../lib/array.hpp"
#include "../lib/span.hpp"
#include "../lib/test.hpp"
#include "usb.hpp"

#include <cstdint>

namespace {
using supervisor::Action;
using supervisor::Exchange;
constexpr lib::Span<char> build{"abc", 3};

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
    lib::Array<uint8_t, 64> packet{};
    packet[0] = 2;
    for (unsigned length = 1; length <= 1025; ++length) {
        for (unsigned i = 0; i < length / 64; ++i) {
            EXPECT(exchange.receive(packet, build) == Action::Receive);
        }
        EXPECT(exchange.receive({packet.data(), length % 64}, build) == Action::Reply);
        check_reply(exchange, length, packet);
        check_completion(exchange, length);
        EXPECT(exchange.size() == 0);
    }
}

TEST_CASE(usb_reset_drops_a_partial_oversize_request) {
    Exchange exchange;
    lib::Array<uint8_t, 64> packet{};
    for (unsigned i = 0; i < 18; ++i) {
        EXPECT(exchange.receive(packet, build) == Action::Receive);
    }
    exchange.reset();
    packet[0] = 1;
    EXPECT(exchange.receive({packet.data(), 1}, build) == Action::Reply);
    EXPECT(exchange.size() == 4 && exchange.data()[0] == 1 && exchange.data()[3] == 'c');
    EXPECT(exchange.sent(4) == Action::Receive);
}

TEST_CASE(usb_invalid_requests) {
    Exchange exchange;
    lib::Array<uint8_t, 64> packet{};
    // A bare ZLP must never reuse the previous ECHO header.
    packet[0] = 2;
    EXPECT(exchange.receive({packet.data(), 1}, build) == Action::Reply);
    EXPECT(exchange.sent(1) == Action::Receive);
    for (unsigned i = 0; i < 3; ++i) {
        packet[0] = i == 1 ? 99 : 1;
        EXPECT(exchange.receive({packet.data(), i}, build) == Action::Reply);
        EXPECT(exchange.size() == 1 && exchange.data()[0] == 255);
        EXPECT(exchange.sent(1) == Action::Receive);
    }
}
TEST_CASE(usb_reset_only_accepts_known_device_requests) {
    using supervisor::valid_reset;
    EXPECT(valid_reset(0x40, 1, 0, 0, 0));
    EXPECT(valid_reset(0x40, 1, 1, 0, 0));
    EXPECT(!valid_reset(0xc0, 1, 0, 0, 0));
    EXPECT(!valid_reset(0x41, 1, 0, 0, 0));
    EXPECT(!valid_reset(0x40, 2, 0, 0, 0));
    EXPECT(!valid_reset(0x40, 1, 256, 0, 0));
    EXPECT(!valid_reset(0x40, 1, 0, 1, 0));
    EXPECT(!valid_reset(0x40, 1, 0, 0, 1));
}
} // namespace
