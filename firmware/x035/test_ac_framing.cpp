#include "../lib/range.hpp"
#include "../lib/static_vector.hpp"
#include "../lib/test.hpp"
#include "ac_framing.hpp"

#include <bit>

namespace {

using oparroy::RxResult;
using x035::ac::Encoder;
using x035::ac::SyncBoundary;
using x035::ac::filler;
using x035::ac::sync;

using Receiver = x035::ac::Receiver<40, 100>;

template <std::size_t N>
auto encode(const lib::Array<uint8_t, N>& payload, Encoder& encoder) {
    lib::StaticVector<uint8_t, (8 * N + 5) / 6> result;
    const auto append = [&result](x035::ac::Symbols symbols) {
        for (auto i : lib::irange(symbols.count)) {
            result.push_back(symbols.bytes[i]);
        }
    };
    for (auto byte : payload) {
        append(encoder.push(byte));
    }
    append(encoder.finish());
    return result;
}

template <std::size_t N, std::size_t M>
void check_vector(const lib::Array<uint8_t, N>& payload, const lib::Array<uint8_t, M>& expected) {
    Encoder encoder;
    const auto wire = encode(payload, encoder);
    EXPECT(wire.size() == expected.size());
    Receiver receiver;
    receiver.arm({10, N}, SyncBoundary::AfterMark);
    receiver.receive({11, sync});
    for (auto i : lib::irange(wire.size())) {
        EXPECT(i < expected.size() && wire[i] == expected[i]);
        receiver.receive({12, wire[i]});
    }
    EXPECT(receiver.finish(20, [&payload](lib::Span<const uint8_t> decoded) {
        EXPECT(decoded.size() == N);
        for (auto i : lib::irange(decoded.size())) {
            EXPECT(i < N && decoded[i] == payload[i]);
        }
        return true;
    }) == RxResult::Accepted);
}

TEST_CASE(fixed_wire_vectors) {
    check_vector(lib::Array<uint8_t, 1>{{0xa5}}, lib::Array<uint8_t, 2>{{0x9c, 0x4e}});
    check_vector(lib::Array<uint8_t, 2>{{0x01, 0x23}}, lib::Array<uint8_t, 3>{{0x17, 0x56, 0x3c}});
    check_vector(lib::Array<uint8_t, 3>{{0x01, 0x23, 0x45}},
                 lib::Array<uint8_t, 4>{{0x17, 0x56, 0x47, 0x2b}});
}

TEST_CASE(data_alphabet_and_reserved_characters) {
    unsigned value = 0;
    for (unsigned byte : lib::irange(256u)) {
        const bool data = std::popcount(byte) == 4 && byte != 0x0fu && byte != 0xf0u &&
                          byte != 0x55u && byte != 0xe8u && byte != 0x33u && byte != 0xccu;
        const auto symbol = static_cast<uint8_t>(byte);
        if (data) {
            Encoder encoder;
            const auto first = encoder.push(static_cast<uint8_t>(value << 2u));
            EXPECT(first.count == 1 && first.bytes[0] == symbol);
            ++value;
        } else {
            Receiver receiver;
            receiver.arm({0, 1}, SyncBoundary::AfterMark);
            receiver.receive({1, sync});
            receiver.receive({2, 0x17});
            receiver.receive({3, symbol});
            EXPECT(receiver.finish(4, [](auto) { return true; }) == RxResult::Incomplete);
        }
    }
    EXPECT(value == 64);
}

TEST_CASE(consecutive_long_and_short_frames) {
    Encoder encoder;
    Receiver receiver;
    for (std::size_t length : lib::irange(1u, 41u)) {
        receiver.arm({10, length}, SyncBoundary::Aligned);
        receiver.receive({10, filler});
        receiver.receive({11, sync});
        std::size_t wire_bytes = 0;
        for (auto i : lib::irange(length)) {
            const auto byte = static_cast<uint8_t>((i * 73u + length) & 0xffu);
            const auto symbols = encoder.push(byte);
            for (auto j : lib::irange(symbols.count)) {
                receiver.receive({12, symbols.bytes[j]});
                ++wire_bytes;
            }
        }
        const auto tail = encoder.finish();
        for (auto j : lib::irange(tail.count)) {
            receiver.receive({13, tail.bytes[j]});
            ++wire_bytes;
        }
        EXPECT(wire_bytes == (8 * length + 5) / 6);
        EXPECT(encoder.finish().count == 0);
        receiver.receive({14, filler});
        EXPECT(receiver.finish(15, [length](lib::Span<const uint8_t> decoded) {
            EXPECT(decoded.size() == length);
            for (auto i : lib::irange(decoded.size())) {
                EXPECT(decoded[i] == ((i * 73u + length) & 0xffu));
            }
            return true;
        }) == RxResult::Accepted);
    }
}

TEST_CASE(reject_false_boundary_and_reacquire_after_break) {
    Receiver receiver;
    unsigned validated = 0;
    const auto validate = [&validated](lib::Span<const uint8_t> decoded) {
        ++validated;
        return decoded.size() == 1 && decoded[0] == 0xa5u;
    };
    receiver.arm({0, 1}, SyncBoundary::AfterMark);
    receiver.receive({1, sync});
    receiver.receive({2, 0x9c});
    receiver.fault(); // Break or a lost DMA span.
    receiver.receive({3, sync});
    receiver.receive({4, 0x9c});
    receiver.receive({5, 0x4e});
    EXPECT(receiver.finish(6, validate) == RxResult::Incomplete);
    receiver.arm({10, 1}, SyncBoundary::AfterMark);
    receiver.receive({11, filler});
    receiver.receive({12, sync});
    receiver.receive({13, 0x9c});
    receiver.receive({14, 0x4e});
    EXPECT(receiver.finish(15, validate) == RxResult::Incomplete);
    EXPECT(validated == 0);
    receiver.arm({20, 1}, SyncBoundary::AfterMark);
    receiver.receive({21, sync});
    receiver.receive({22, 0x9c});
    receiver.receive({23, 0x4e});
    EXPECT(receiver.finish(24, validate) == RxResult::Accepted);
    EXPECT(receiver.finish(25, validate) == RxResult::Incomplete);
    EXPECT(validated == 1);
}

TEST_CASE(reject_bad_padding_excess_truncation_and_timeout) {
    Receiver receiver;
    const auto validate = [](auto) {
        EXPECT(false);
        return true;
    };
    receiver.arm({0, 1}, SyncBoundary::Aligned);
    receiver.receive({1, sync});
    receiver.receive({2, 0x17});
    receiver.receive({3, 0x1b}); // A valid symbol with nonzero tail padding.
    EXPECT(receiver.finish(4, validate) == RxResult::Incomplete);
    receiver.arm({10, 1}, SyncBoundary::Aligned);
    receiver.receive({11, sync});
    receiver.receive({12, 0x17});
    receiver.receive({13, 0x17});
    receiver.receive({14, 0x17});
    EXPECT(receiver.finish(15, validate) == RxResult::Incomplete);
    receiver.arm({20, 1}, SyncBoundary::Aligned);
    receiver.receive({21, sync});
    receiver.receive({22, 0x17});
    EXPECT(receiver.finish(23, validate) == RxResult::Incomplete);
    receiver.arm({30, 1}, SyncBoundary::Aligned);
    receiver.receive({31, sync});
    receiver.receive({32, 0x17});
    receiver.receive({130, 0x17});
    EXPECT(receiver.finish(130, validate) == RxResult::Incomplete);
    receiver.arm({140, 41}, SyncBoundary::Aligned);
    receiver.receive({141, sync});
    EXPECT(receiver.finish(142, validate) == RxResult::Incomplete);
}

TEST_CASE(valid_symbol_substitution_still_requires_validation) {
    Receiver receiver;
    receiver.arm({0, 1}, SyncBoundary::AfterMark);
    receiver.receive({1, sync});
    receiver.receive({2, 0x9c});
    receiver.receive({3, 0x17}); // 0xa4 instead of 0xa5, both with legal padding.
    bool validated = false;
    EXPECT(receiver.finish(4, [&validated](lib::Span<const uint8_t> decoded) {
        validated = true;
        EXPECT(decoded.size() == 1 && decoded[0] == 0xa4);
        return decoded.size() == 1 && decoded[0] == 0xa5;
    }) == RxResult::Rejected);
    EXPECT(validated);
}

} // namespace
