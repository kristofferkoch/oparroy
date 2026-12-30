#pragma once

#include "../lib/range.hpp"
#include "../lib/span.hpp"
#include "../protocol/dual_rx.hpp"
#include "ac_framing.hpp"
#include "duplex.hpp"

#include <cstddef>
#include <cstdint>

namespace x035 {

struct TrainingCapture {
    // Extended timer ticks for like edges 64 bit periods apart.
    uint32_t first;
    uint32_t last;
    bool overcapture;
};

struct TrainingMark {
    TrainingCapture falling; // Bits 14 and 78, in extended timer ticks.
    uint32_t rising;         // Start of the last stop bit (79).
    bool uninterrupted_high; // Board latches any subsequent low until launch.
};

enum class RxProgress : uint8_t { Idle, Receiving, Ready, Fault };
enum class TxProgress : uint8_t { Idle, Sending, Complete, Fault };

// Normal-mode DMA, one scheduled wire block per direction. The board
// owns pin mux, capture timestamps, mark qualification and the quiet
// boundary between blocks. The two directions can run independently.
template <Port Side, uint16_t PayloadCapacity, uint32_t TimeoutTicks,
          typename Access = RegisterAccess>
class LinkScheduler {
    static_assert(PayloadCapacity > 0 && PayloadCapacity <= 49150);
    using Map = Link<Side>;
    static constexpr uint32_t rx_group = 1u << (4u * Map::rx);
    static constexpr uint32_t tx_group = 1u << (4u * Map::tx);
    static constexpr uint16_t uart_errors = 0x0fu;
    static constexpr uint16_t rx_pending = 0x20u;
    static constexpr uint16_t wire_complete = 0x40u;
    static constexpr uint16_t receiver_enable = 0x04u;
    static constexpr uint16_t rx_request = 0x40u;
    static constexpr uint16_t tx_request = 0x80u;
    enum class TxPhase : uint8_t { Idle, Frame, Training, Mark };

    static constexpr uint16_t wire_count(std::size_t payload_bytes) {
        return static_cast<uint16_t>(1u + ((8u * payload_bytes + 5u) / 6u));
    }

public:
    static constexpr uint16_t buffer_size = wire_count(PayloadCapacity) < ac::training_characters
                                                ? static_cast<uint16_t>(ac::training_characters)
                                                : wire_count(PayloadCapacity);

    LinkScheduler(Dma& dma, Usart& usart, Buffers<buffer_size>& buffers)
        : m_dma(dma), m_usart(usart), m_buffers(buffers) {}
    LinkScheduler(const LinkScheduler&) = delete;
    LinkScheduler& operator=(const LinkScheduler&) = delete;
    LinkScheduler(LinkScheduler&&) = delete;
    LinkScheduler& operator=(LinkScheduler&&) = delete;
    ~LinkScheduler() {
        if (m_clock_ready) {
            abort_receive();
            stop_transmit();
            m_usart.ctlr1 = 0;
        }
    }

    [[nodiscard]] bool set_nominal_clock(uint16_t ticks_per_bit)
        requires(Side == Port::Right)
    {
        if (!can_configure_clock() || ticks_per_bit < 16) {
            return false;
        }
        configure_clock(ticks_per_bit);
        return true;
    }

    // The caller owns TIM2 capture until this handoff. Disable CC4DE
    // before reusing its shared DMA channel. GPIO and CC4E stay board-owned.
    [[nodiscard]] bool complete_training(volatile uint16_t& timer_dma_enable,
                                         TrainingCapture capture)
        requires(Side == Port::Left)
    {
        if (!can_configure_clock()) {
            return false;
        }
        timer_dma_enable = static_cast<uint16_t>(timer_dma_enable & ~0x1000u);
        m_dma.channels[Map::tx].cfgr = 0;
        Access::template clear_channel<Map::tx>(m_dma);
        const uint32_t interval = capture.last - capture.first;
        const uint32_t divisor = (interval / 64u) + ((interval % 64u) >= 32u ? 1u : 0u);
        if (capture.overcapture || interval >= 65536u || divisor < 16u) {
            m_clock_ready = false;
            m_usart.ctlr1 = 0;
            return false;
        }
        configure_clock(static_cast<uint16_t>(divisor));
        return true;
    }

    // Call abort_receive on break. At window.launch, hand off the
    // timer and sample the latched mark before enabling DMA. Use the
    // unrounded 64-bit interval to avoid accumulating BRR rounding.
    [[nodiscard]] bool reacquire(volatile uint16_t& timer_dma_enable, TrainingMark mark,
                                 oparroy::RxWindow window)
        requires(Side == Port::Left)
    {
        if (!complete_training(timer_dma_enable, mark.falling)) {
            return false;
        }
        const uint32_t interval = mark.falling.last - mark.falling.first;
        const uint32_t low = mark.rising - mark.falling.last;
        const uint32_t elapsed = window.launch - mark.falling.last;
        // Expect the stop edge within half a bit of bit 79. Sample
        // in [83, 87), leaving at least one bit before sync at 88.
        if (!mark.uninterrupted_high || low < (interval + 127u) / 128u ||
            low > (3u * interval) / 128u || elapsed < (5u * interval + 63u) / 64u ||
            elapsed >= (9u * interval + 63u) / 64u) {
            return false;
        }
        return arm_receive(window, ac::SyncBoundary::AfterMark);
    }

    // Arm before sync. Aligned blocks also start at sync, after the
    // caller has accounted for any inter-block filler.
    [[nodiscard]] bool arm_receive(oparroy::RxWindow window, ac::SyncBoundary boundary) {
        if (!m_clock_ready || m_rx_size != 0 || window.bytes == 0 ||
            window.bytes > PayloadCapacity ||
            (m_require_mark && boundary != ac::SyncBoundary::AfterMark)) {
            return false;
        }
        if (boundary == ac::SyncBoundary::AfterMark) {
            Access::discard_rx(m_usart);
        }
        if ((m_usart.statr.read() & (uart_errors | rx_pending)) != 0) {
            m_require_mark = true;
            return false;
        }
        Access::template clear_channel<Map::rx>(m_dma);
        m_rx_size = wire_count(window.bytes);
        m_rx_launch = window.launch;
        m_consumed = 0;
        m_receiver.arm(window, boundary);
        auto& rx = m_dma.channels[Map::rx];
        configure_byte_dma<Side, buffer_size>(rx, m_buffers.incoming, m_rx_size);
        rx.cfgr = 0x2081u; // High priority, MINC, byte P->M, EN.
        m_usart.ctlr3 = static_cast<uint16_t>(m_usart.ctlr3 | rx_request);
        m_usart.ctlr1 = static_cast<uint16_t>(m_usart.ctlr1 | receiver_enable);
        return true;
    }

    // Ready means the DMA block has arrived. Only finish_receive
    // can pass the decoded payload to the command validator.
    [[nodiscard]] RxProgress poll_receive(uint32_t now) {
        if (m_rx_size == 0) {
            return RxProgress::Idle;
        }
        const uint32_t remaining = m_dma.channels[Map::rx].cntr;
        const uint32_t flags = m_dma.intfr;
        const uint16_t status = m_usart.statr.read();
        const auto unconsumed = static_cast<uint32_t>(m_rx_size - m_consumed);
        if (now - m_rx_launch >= TimeoutTicks || remaining > unconsumed ||
            (flags & (8u * rx_group)) != 0 || (status & uart_errors) != 0 ||
            (remaining == 0 && (status & rx_pending) != 0)) {
            abort_receive();
            return RxProgress::Fault;
        }
        const auto available = static_cast<uint16_t>(m_rx_size - remaining);
        for (auto i : lib::irange(m_consumed, available)) {
            m_receiver.receive({now, m_buffers.incoming[i]});
        }
        m_consumed = available;
        return remaining == 0 && (flags & (2u * rx_group)) != 0 ? RxProgress::Ready
                                                                : RxProgress::Receiving;
    }

    // Call at the scheduled quiet boundary, after the last expected
    // character. A late-arriving unread byte invalidates the block.
    template <typename Validate>
    [[nodiscard]] oparroy::RxResult finish_receive(uint32_t now, Validate validate) {
        if (m_rx_size == 0) {
            return oparroy::RxResult::Incomplete;
        }
        stop_receive_dma();
        const auto progress = poll_receive(now);
        disable_receiver();
        m_rx_size = 0;
        if (progress != RxProgress::Ready) {
            m_receiver.fault();
        }
        const auto result = m_receiver.finish(now, validate);
        m_require_mark = result == oparroy::RxResult::Incomplete;
        return result;
    }

    // Used by the board for break, lost capture, or an untrusted window.
    void abort_receive() {
        stop_receive_dma();
        disable_receiver();
        m_rx_size = 0;
        m_receiver.fault();
        m_require_mark = true;
    }

    [[nodiscard]] bool send_frame(lib::Span<const uint8_t> payload, uint32_t now) {
        if (!can_transmit(now) || payload.size() == 0 || payload.size() > PayloadCapacity) {
            return false;
        }
        ac::Encoder encoder;
        uint16_t count = 1;
        m_buffers.outgoing[0] = ac::sync;
        for (auto byte : payload) {
            append_symbols(encoder.push(byte), count);
        }
        append_symbols(encoder.finish(), count);
        start_transmit(TxPhase::Frame, {.count = count, .tick = now});
        return true;
    }

    // Poll through the last stop. The next send is held for at least
    // ac::mark_bits additional bit periods after TC is observed.
    [[nodiscard]] bool send_training(uint32_t now)
        requires(Side == Port::Right)
    {
        if (!can_transmit(now)) {
            return false;
        }
        for (auto i : lib::irange(ac::training_characters)) {
            m_buffers.outgoing[i] = ac::filler;
        }
        start_transmit(TxPhase::Training,
                       {.count = static_cast<uint16_t>(ac::training_characters), .tick = now});
        return true;
    }

    [[nodiscard]] TxProgress poll_transmit(uint32_t now) {
        if (!transmitting()) {
            return TxProgress::Idle;
        }
        const uint32_t flags = m_dma.intfr;
        if (now - m_tx_launch >= TimeoutTicks || (flags & (8u * tx_group)) != 0) {
            stop_transmit();
            return TxProgress::Fault;
        }
        if (m_dma.channels[Map::tx].cntr != 0 || (flags & (2u * tx_group)) == 0 ||
            (m_usart.statr.read() & wire_complete) == 0) {
            return TxProgress::Sending;
        }
        const bool training = m_tx_phase == TxPhase::Training;
        stop_transmit();
        if (training) {
            m_tx_phase = TxPhase::Mark;
            m_tx_launch = now;
        }
        return TxProgress::Complete;
    }

private:
    [[nodiscard]] bool can_configure_clock() const {
        return m_rx_size == 0 && m_tx_phase == TxPhase::Idle &&
               (m_usart.statr.read() & wire_complete) != 0;
    }

    void configure_clock(uint16_t divisor) {
        m_usart.ctlr1 = 0;
        m_usart.brr = divisor;
        m_usart.ctlr2 = 0;
        m_usart.ctlr1 = 0x2008u; // UE, TE, 8N1. Arm RX separately.
        m_clock_ready = true;
        m_require_mark = true;
    }

    void stop_receive_dma() {
        m_usart.ctlr3 = static_cast<uint16_t>(m_usart.ctlr3 & ~rx_request);
        m_dma.channels[Map::rx].cfgr = 0;
    }

    void disable_receiver() {
        m_usart.ctlr1 = static_cast<uint16_t>(m_usart.ctlr1 & ~receiver_enable);
    }

    [[nodiscard]] bool transmitting() const {
        return m_tx_phase == TxPhase::Frame || m_tx_phase == TxPhase::Training;
    }

    [[nodiscard]] bool can_transmit(uint32_t now) const {
        return m_clock_ready && !transmitting() && (m_usart.statr.read() & wire_complete) != 0 &&
               (m_tx_phase != TxPhase::Mark ||
                now - m_tx_launch >= ac::mark_bits * static_cast<uint32_t>(m_usart.brr));
    }

    void append_symbols(ac::Symbols symbols, uint16_t& count) {
        for (auto i : lib::irange(symbols.count)) {
            m_buffers.outgoing[count] = symbols.bytes[i];
            ++count;
        }
    }

    struct TxBlock {
        uint16_t count;
        uint32_t tick;
    };

    void start_transmit(TxPhase phase, TxBlock block) {
        Access::template clear_channel<Map::tx>(m_dma);
        auto& tx = m_dma.channels[Map::tx];
        configure_byte_dma<Side, buffer_size>(tx, m_buffers.outgoing, block.count);
        tx.cfgr = 0x91u; // Low priority, MINC, byte M->P, EN.
        Access::clear_tc(m_usart);
        m_tx_launch = block.tick;
        m_tx_phase = phase;
        m_usart.ctlr3 = static_cast<uint16_t>(m_usart.ctlr3 | tx_request);
    }

    void stop_transmit() {
        m_usart.ctlr3 = static_cast<uint16_t>(m_usart.ctlr3 & ~tx_request);
        m_dma.channels[Map::tx].cfgr = 0;
        m_tx_phase = TxPhase::Idle;
    }

    Dma& m_dma;
    Usart& m_usart;
    Buffers<buffer_size>& m_buffers;
    ac::Receiver<PayloadCapacity, TimeoutTicks> m_receiver;
    uint32_t m_rx_launch = 0;
    uint32_t m_tx_launch = 0;
    uint16_t m_rx_size = 0;
    uint16_t m_consumed = 0;
    bool m_clock_ready = false;
    bool m_require_mark = true;
    TxPhase m_tx_phase = TxPhase::Idle;
};

} // namespace x035
