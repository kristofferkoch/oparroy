#pragma once

// Dedicated G8R6 board at reset. Short jumpers cross TX2 to RX3 and
// TX3 to RX2. See datasheets/CH32X035/notes/usart.md#reset-clock-crossed-loopback.
#include "../lib/array.hpp"
#include "../lib/range.hpp"
#include "duplex.hpp"

#include <cstddef>
#include <cstdint>

namespace x035 {

struct Rcc {
    uint32_t reserved0;
    volatile uint32_t cfgr0;
    uint32_t reserved1;
    uint32_t reserved2;
    volatile uint32_t apb1prstr;
    volatile uint32_t ahbpcenr;
    volatile uint32_t apb2pcenr;
    volatile uint32_t apb1pcenr;
};
static_assert(offsetof(Rcc, cfgr0) == 4 && offsetof(Rcc, apb1prstr) == 16);
static_assert(offsetof(Rcc, ahbpcenr) == 20 && offsetof(Rcc, apb2pcenr) == 24 &&
              offsetof(Rcc, apb1pcenr) == 28);

// Probe-visible results. A missing jumper must never hang a test.
enum class Result : uint8_t { Start = 1, Clock, Busy, Pads, Arm, Timeout, Data, Pass };

constexpr uint16_t trial_size = 8;
using Packet = lib::Array<uint8_t, trial_size>;
using Storage = Buffers<trial_size>;
constexpr unsigned poll_limit = 32768;

class Board {
public:
    Board(Rcc& clocks, volatile const uint32_t& remap, Dma& controller, Usart& usart2,
          volatile uint32_t& gpio_a, Usart& usart3, volatile uint32_t& gpio_b)
        : m_rcc(clocks), m_pcfr1(remap), m_pa(gpio_a), m_pb(gpio_b), m_dma(controller),
          m_left(usart2), m_right(usart3) {}
    Board(const Board&) = delete;
    Board(Board&&) = delete;
    Board& operator=(const Board&) = delete;
    Board& operator=(Board&&) = delete;
    ~Board() = default;

    // Requires exclusive ownership from reset, interrupts masked. Restore
    // gates only after the trials have stopped and the pads float again.
    template <typename Poll> [[nodiscard]] Result run(Poll& poll) {
        if ((m_rcc.cfgr0 & 0xf0u) != 0x50u) {
            return Result::Clock;
        }
        const uint32_t ahb = m_rcc.ahbpcenr;
        const uint32_t apb2 = m_rcc.apb2pcenr;
        const uint32_t apb1 = m_rcc.apb1pcenr;
        if ((ahb & 1u) != 0 || ((apb1 | m_rcc.apb1prstr) & pair_mask) != 0) {
            return Result::Busy;
        }
        m_rcc.ahbpcenr = ahb | 1u;
        m_rcc.apb2pcenr = apb2 | 0xdu;
        m_rcc.apb1pcenr = apb1 | pair_mask;
        const auto result = configure(poll);
        m_rcc.apb1pcenr = apb1;
        m_rcc.apb2pcenr = apb2;
        m_rcc.ahbpcenr = ahb;
        return result;
    }

private:
    static constexpr Packet left_bytes{{0x00, 0xff, 0x55, 0xaa, 0x81, 0x7e, 0x42, 0x0d}};
    static constexpr Packet right_bytes{{0xff, 0x00, 0xaa, 0x55, 0x7e, 0x81, 0xbd, 0xf2}};

    template <typename Poll> [[nodiscard]] Result transfer(Poll& poll) {
        Storage first{};
        Storage second{};
        for (auto i : lib::irange(left_bytes.size())) {
            first.outgoing[i] = left_bytes[i];
            second.outgoing[i] = right_bytes[i];
        }
        Trial<Port::Left, trial_size> left{m_dma, m_left, first};
        Trial<Port::Right, trial_size> right{m_dma, m_right, second};
        if (!left.arm(80) || !right.arm(80) || !left.launch() || !right.launch()) {
            return Result::Arm;
        }
        // 8 x 10 x 80 = 6400 nominal HCLK ticks on each wire. Bound
        // polls, not wall time. finish rechecks status after DMA stops.
        for (unsigned attempt = 0; attempt < poll_limit; ++attempt) {
            poll(first, second);
            const uint32_t flags = m_dma.intfr;
            if ((flags & 0x02200220u) == 0x02200220u && (m_left.statr.read() & 0x40u) != 0 &&
                (m_right.statr.read() & 0x40u) != 0) {
                const bool left_ok = left.finish(right_bytes);
                const bool right_ok = right.finish(left_bytes);
                return left_ok && right_ok ? Result::Pass : Result::Data;
            }
        }
        return Result::Timeout;
    }

    static constexpr uint32_t pair_mask = 0x60000u;

    template <typename Poll> [[nodiscard]] Result configure(Poll& poll) {
        const uint32_t pa = m_pa;
        const uint32_t pb = m_pb;
        if ((m_pcfr1 & 0xf80u) != 0 || (pa & 0xff00u) != 0x4400u || (pb & 0xff000u) != 0x44000u) {
            return Result::Pads;
        }
        const uint32_t reset = m_rcc.apb1prstr;
        m_rcc.apb1prstr = reset | pair_mask;
        m_rcc.apb1prstr = reset;
        // TX alternate push-pull, RX floating. Preserve every other nibble.
        m_pa = (pa & ~0xff00u) | 0x4900u;
        m_pb = (pb & ~0xff000u) | 0x49000u;
        const auto result = transfer(poll);
        m_pa = pa;
        m_pb = pb;
        return result;
    }
    Rcc& m_rcc;
    volatile const uint32_t& m_pcfr1;
    volatile uint32_t& m_pa;
    volatile uint32_t& m_pb;
    Dma& m_dma;
    Usart& m_left;
    Usart& m_right;
};
} // namespace x035
