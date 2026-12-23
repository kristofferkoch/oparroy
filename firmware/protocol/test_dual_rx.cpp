// Provisional sizes and timeout from tests/test_two_ports.py. Match the
// expected train byte-for-byte so this harness requires no wire codec.
#include "../lib/range.hpp"
#include "../lib/span.hpp"
#include "../lib/test.hpp"
#include "dual_rx.hpp"

#include <cstdint>

namespace {

using oparroy::RxResult;
using Bytes = lib::Span<const uint8_t>;
constexpr uint32_t capacity = 40;
constexpr uint32_t deadline = 1250;
using Ports = oparroy::DualRx<capacity, deadline>;

bool unexpected([[maybe_unused]] Bytes bytes) {
    EXPECT(false);
    return false;
}

bool is_pair(Bytes train) {
    return train.size() == 2 && train[0] == 1 && train[1] == 2;
}

bool intact(Bytes train, uint32_t size) {
    if (train.size() != size) {
        return false;
    }
    // Freestanding builds have no std::ranges::all_of.
    // NOLINTNEXTLINE(readability-use-anyofallof)
    for (const uint32_t i : lib::irange(size)) {
        if (train[i] != i) {
            return false;
        }
    }
    return true;
}

} // namespace

TEST_CASE(interleaved_trains) {
    Ports ports;
    ports.left.start({.launch = 10, .bytes = 2});
    ports.right.start({.launch = 20, .bytes = 3});
    ports.left.receive({.tick = 21, .value = 1});
    ports.right.receive({.tick = 22, .value = 10});
    ports.right.receive({.tick = 23, .value = 11});
    ports.left.receive({.tick = 24, .value = 2});
    EXPECT(ports.left.finish(25, is_pair) == RxResult::Accepted);
    EXPECT(ports.left.finish(26, unexpected) == RxResult::Incomplete);
    ports.right.receive({.tick = 27, .value = 12});
    const auto right = [](Bytes train) {
        return train.size() == 3 && train[0] == 10 && train[1] == 11 && train[2] == 12;
    };
    EXPECT(ports.right.finish(28, right) == RxResult::Accepted);
}

TEST_CASE(drop_every_byte_and_recover) {
    Ports ports;
    for (const uint32_t depth : lib::irange<uint32_t>(1, 9)) {
        const uint32_t size = 8 + (4 * depth);
        for (const uint32_t lost : lib::irange(size)) {
            ports.left.start({.launch = 0, .bytes = size});
            ports.right.start({.launch = 0, .bytes = size});
            for (const uint32_t index : lib::irange(size)) {
                const auto byte = static_cast<uint8_t>(index);
                if (index != lost) {
                    ports.left.receive({.tick = index, .value = byte});
                }
                ports.right.receive({.tick = index, .value = byte});
            }
            EXPECT(ports.left.finish(size, unexpected) == RxResult::Incomplete);
            EXPECT(ports.right.finish(size, [size](Bytes bytes) { return intact(bytes, size); }) ==
                   RxResult::Accepted);
        }
    }
}

TEST_CASE(quarantine_and_rearm) {
    Ports ports;
    auto& rx = ports.left;
    rx.receive({.tick = 0, .value = 1});
    EXPECT(rx.finish(0, unexpected) == RxResult::Incomplete);
    rx.start({.launch = 1, .bytes = 2});
    rx.receive({.tick = 2, .value = 1});
    rx.fault();
    rx.receive({.tick = 3, .value = 2});
    EXPECT(rx.finish(4, unexpected) == RxResult::Incomplete);
    rx.start({.launch = 5, .bytes = 2});
    for (const uint32_t i : lib::irange(capacity * 2)) {
        rx.receive({.tick = 5 + i, .value = 1});
    }
    EXPECT(rx.finish(100, unexpected) == RxResult::Incomplete);
    rx.start({.launch = 110, .bytes = 2});
    rx.receive({.tick = 111, .value = 1});
    rx.receive({.tick = 112, .value = 3});
    EXPECT(rx.finish(113, is_pair) == RxResult::Rejected);
    EXPECT(rx.finish(114, unexpected) == RxResult::Incomplete);
    rx.start({.launch = 120, .bytes = 2});
    rx.receive({.tick = 121, .value = 1});
    rx.receive({.tick = 122, .value = 2});
    EXPECT(rx.finish(123, is_pair) == RxResult::Accepted);
}

TEST_CASE(wrapped_deadline) {
    Ports ports;
    constexpr uint32_t start = 0xFFFFFFF0;
    constexpr uint32_t end = start + deadline;
    ports.left.start({.launch = start, .bytes = 2});
    ports.left.receive({.tick = start, .value = 1});
    ports.right.start({.launch = start + 1, .bytes = 2});
    ports.right.receive({.tick = start + 1, .value = 1});
    ports.left.receive({.tick = end, .value = 2});
    ports.right.receive({.tick = end, .value = 2});
    EXPECT(ports.left.finish(end, unexpected) == RxResult::Incomplete);
    EXPECT(ports.right.finish(end, is_pair) == RxResult::Accepted);
    ports.left.start({.launch = 2000, .bytes = 1});
    ports.left.receive({.tick = 2000, .value = 1});
    EXPECT(ports.left.finish(2000 + deadline, unexpected) == RxResult::Incomplete);
    ports.right.start({.launch = 3000, .bytes = 1});
    ports.right.receive({.tick = 3000 + deadline, .value = 1});
    EXPECT(ports.right.finish(3001, unexpected) == RxResult::Incomplete);
    ports.left.start({.launch = 4000, .bytes = 1});
    ports.left.expire(4000 + deadline);
    // No revival even if the tick count subsequently wraps.
    ports.left.receive({.tick = 4001, .value = 1});
    EXPECT(ports.left.finish(4002, unexpected) == RxResult::Incomplete);
}

TEST_CASE(new_window_invalidates_pending_work) {
    Ports ports;
    auto& rx = ports.right;
    rx.start({.launch = 0, .bytes = 2});
    rx.receive({.tick = 0, .value = 1});
    rx.start({.launch = 1, .bytes = 2});
    rx.receive({.tick = 2, .value = 2});
    EXPECT(rx.finish(2, unexpected) == RxResult::Incomplete);
    rx.start({.launch = 3, .bytes = 0});
    EXPECT(rx.finish(4, unexpected) == RxResult::Incomplete);
    rx.start({.launch = 5, .bytes = capacity + 1});
    for (const uint32_t i : lib::irange(capacity)) {
        rx.receive({.tick = 5 + i, .value = 1});
    }
    EXPECT(rx.finish(100, unexpected) == RxResult::Incomplete);
}
