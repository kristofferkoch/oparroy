// Equal clocks, one capture and one DMA refill per cell. Each hop sees
// only the actual compare stream of its predecessor, including idle runs.
// Construct each expected wire independently from the slot layout.
#include "../lib/array.hpp"
#include "../lib/range.hpp"
#include "../lib/test.hpp"
#include "cell.hpp"
#include "enum.hpp"
#include "node.hpp"
#include "rx.hpp"
#include "tx.hpp"

#include <cstdint>

namespace {

constexpr uint32_t nodes = 8;
constexpr uint32_t slot = 105;
constexpr uint32_t payload = nodes * slot;
constexpr uint32_t gap = 48;
constexpr uint32_t stride = payload + 1 + gap;
constexpr uint32_t repeats = 3;
using Wire = lib::Array<uint16_t, (repeats * stride) + (nodes * gap)>;

constexpr uint16_t zero = 19;
constexpr uint16_t one = 38;
constexpr uint16_t idle = 1;

// UNIID words: ordinal, all ones, zero. Type 0xA5 ends in one,
// distinguishing the final payload bit from the zero trailer.
struct Position {
    uint32_t index;
    uint32_t hops;
};

uint16_t expected_cell(Position posn) {
    const auto [index, hops] = posn;
    const uint32_t stage = index / slot;
    if (stage >= hops) {
        return zero;
    }
    const uint32_t pos = index % slot;
    if (pos == 0) {
        return one;
    }
    if (pos <= 32) {
        return ((stage + 1) >> (32 - pos) & 1u) != 0 ? one : zero;
    }
    if (pos <= 96) {
        return pos <= 64 ? one : zero;
    }
    return (0xA5u >> (104 - pos) & 1u) != 0 ? one : zero;
}

Wire expected_wire(uint32_t hops) {
    Wire wire{};
    uint32_t time = 0;
    const uint32_t start = hops * gap;
    for (uint16_t& compare : wire) {
        compare = idle;
        if (time >= start && time < start + (repeats * stride)) {
            const uint32_t index = (time - start) % stride;
            if (index < payload) {
                compare = expected_cell({.index = index, .hops = hops});
            } else if (index == payload) {
                compare = zero;
            }
        }
        ++time;
    }
    return wire;
}

void forward(Wire& wire, uint32_t ordinal) {
    const auto stamp = oparroy::pack_stamp(ordinal, 0xFFFFFFFFu, 0, 0xA5);
    const auto face = oparroy::stamp_slice(stamp);
    oparroy::Node node{{.slot_bits = oparroy::enum_slot_bits}, {.front = face, .back = face}};
    oparroy::RxDecoder rx{node};
    oparroy::TxCutThrough<> tx;
    uint16_t period = oparroy::break_min_ticks;
    for (uint16_t& compare : wire) {
        if (compare != idle) {
            const auto action = rx.on_period(period);
            if (period >= oparroy::break_min_ticks) {
                EXPECT(tx.queued() == 0);
                tx.on_break();
            } else {
                tx.push_enum(action, node.bit_count());
            }
            (void)rx.on_high(compare);
            period = 0;
        }
        period += 60;
        compare = tx.pop();
    }
    EXPECT(tx.queued() == 0);
}

} // namespace

TEST_CASE(repeated_enum_wire) {
    Wire wire = expected_wire(0);
    for (const uint32_t ordinal : lib::irange<uint32_t>(1, nodes + 1)) {
        forward(wire, ordinal);
        const Wire expected = expected_wire(ordinal);
        for (const uint32_t time : lib::irange<uint32_t>(wire.size())) {
            EXPECT(wire[time] == expected[time]);
        }
    }
}
