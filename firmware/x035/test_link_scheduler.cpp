#include "../lib/array.hpp"
#include "../lib/range.hpp"
#include "../lib/span.hpp"
#include "../lib/test.hpp"
#include "../protocol/dual_rx.hpp"
#include "ac_framing.hpp"
#include "duplex.hpp"
#include "link_scheduler.hpp"
#include "usart_dma_model.hpp"

#include <cstddef>
#include <cstdint>

namespace {
using oparroy::RxResult;
using x035::Port;
using x035::RxProgress;
using x035::TxProgress;
using x035::ac::SyncBoundary;

template <Port Side>
using Scheduler = x035::LinkScheduler<Side, 40, 20000, x035::ModelRegisterAccess>;

enum class Fault : uint8_t { None, LeftOverrun };

class Board {
    static constexpr uint16_t capacity = Scheduler<Port::Left>::buffer_size;
    x035::Dma dma{};
    x035::Usart left{};
    x035::Usart right{};
    x035::Buffers<capacity> left_data{};
    x035::Buffers<capacity> right_data{};
    x035::UsartDmaModel<Port::Left, capacity> left_model{dma, left, left_data};
    x035::UsartDmaModel<Port::Right, capacity> right_model{dma, right, right_data};
    Scheduler<Port::Left> west{dma, left, left_data};
    Scheduler<Port::Right> east{dma, right, right_data};
    volatile uint16_t timer_dma = 0x1001u;

    void timer_edge() {
        // TIM2 CH4 has no identity once its request reaches channel 7.
        auto& channel = dma.channels[6];
        if ((timer_dma & 0x1000u) != 0 && (channel.cfgr & 1u) != 0 && channel.cntr != 0) {
            channel.cntr = channel.cntr - 1u;
            dma.intfr = dma.intfr | 0x03000000u;
        }
    }

    template <std::size_t N> struct Exchange {
        lib::Array<uint8_t, N> west_bytes;
        lib::Array<uint8_t, N> east_bytes;
        SyncBoundary boundary;
        Fault fault;
        uint32_t tick;
    };

    template <std::size_t N> void schedule(const Exchange<N>& exchange) {
        EXPECT(west.arm_receive({.launch = exchange.tick, .bytes = N}, exchange.boundary));
        EXPECT(east.arm_receive({.launch = exchange.tick, .bytes = N}, exchange.boundary));
        left_model.observe_rx_arm();
        right_model.observe_rx_arm();
        EXPECT(west.send_frame(exchange.west_bytes, exchange.tick));
        EXPECT(east.send_frame(exchange.east_bytes, exchange.tick));
        left_model.observe_tx_arm();
        right_model.observe_tx_arm();
    }

    void start_characters(uint32_t now, bool last) {
        EXPECT(left_model.service_tx());
        EXPECT(right_model.service_tx());
        EXPECT(left_model.start_character());
        EXPECT(right_model.start_character());
        if (last) {
            EXPECT(dma.channels[1].cntr == 0);
            EXPECT(east.poll_transmit(now) == TxProgress::Sending);
        }
    }

    void receive_right(uint32_t now, RxProgress expected_progress) {
        uint8_t wire = 0;
        EXPECT(left_model.finish_stop_bit(wire));
        right_model.receive(wire);
        EXPECT(right_model.service_rx());
        EXPECT(east.poll_receive(now) == expected_progress);
    }

    void receive_left(uint32_t now, RxProgress expected_progress, Fault fault, bool second) {
        uint8_t wire = 0;
        EXPECT(right_model.finish_stop_bit(wire));
        left_model.receive(wire);
        if (fault == Fault::None) {
            EXPECT(left_model.service_rx());
            EXPECT(west.poll_receive(now) == expected_progress);
        } else if (second) {
            EXPECT((left.statr.read() & 0x08u) != 0);
            EXPECT(west.poll_receive(now) == RxProgress::Fault);
            EXPECT(!left_model.service_rx());
        }
    }

    template <std::size_t N> void finish_exchange(uint32_t now, const Exchange<N>& exchange) {
        EXPECT(west.poll_transmit(now) == TxProgress::Complete);
        EXPECT(east.poll_transmit(now) == TxProgress::Complete);
        EXPECT(east.finish_receive(now, [&exchange](lib::Span<const uint8_t> bytes) {
            return matches(bytes, exchange.west_bytes);
        }) == RxResult::Accepted);
        EXPECT(west.finish_receive(now, [&exchange](lib::Span<const uint8_t> bytes) {
            EXPECT(exchange.fault == Fault::None);
            return matches(bytes, exchange.east_bytes);
        }) == (exchange.fault == Fault::None ? RxResult::Accepted : RxResult::Incomplete));
    }

    template <std::size_t N> void exchange(const Exchange<N>& request) {
        schedule(request);
        uint32_t now = request.tick;
        constexpr std::size_t count = 1u + ((8u * N + 5u) / 6u);
        for (auto i : lib::irange(count)) {
            ++now;
            const bool last = i + 1 == count;
            const auto expected_progress = last ? RxProgress::Ready : RxProgress::Receiving;
            start_characters(now, last);
            receive_right(now, expected_progress);
            receive_left(now, expected_progress, request.fault, i == 1);
        }
        finish_exchange(now, request);
    }

    template <std::size_t N>
    static bool matches(lib::Span<const uint8_t> bytes, const lib::Array<uint8_t, N>& expected) {
        if (bytes.size() != expected.size()) {
            return false;
        }
        bool equal = true;
        for (auto i : lib::irange(bytes.size())) {
            equal = equal && bytes[i] == expected[i];
        }
        return equal;
    }
    void clock_training_bytes() {
        right_model.observe_tx_arm();
        uint8_t wire = 0;
        for (auto i : lib::irange(x035::ac::training_characters)) {
            EXPECT(right_model.service_tx());
            EXPECT(right_model.start_character());
            EXPECT(east.poll_transmit(11u + i) == TxProgress::Sending);
            EXPECT(right_model.finish_stop_bit(wire) && wire == x035::ac::filler);
        }
    }

public:
    void duplex_frames_recover_one_port() {
        EXPECT(
            west.complete_training(timer_dma, {.first = 20, .last = 3092, .overcapture = false}));
        EXPECT(east.set_nominal_clock(36));
        exchange<1>({.west_bytes = {{0x01}},
                     .east_bytes = {{0x02}},
                     .boundary = SyncBoundary::AfterMark,
                     .fault = Fault::None,
                     .tick = 100});
        exchange<2>({.west_bytes = {{0xab, 0xcd}},
                     .east_bytes = {{0x17, 0xe8}},
                     .boundary = SyncBoundary::Aligned,
                     .fault = Fault::LeftOverrun,
                     .tick = 110});

        // The overrun left a pending byte. It cannot reopen an aligned block
        // or consume space once a new mark starts a window.
        EXPECT((left.statr.read() & 0x28u) == 0x28u);
        EXPECT(!west.arm_receive({.launch = 120, .bytes = 1}, SyncBoundary::Aligned));
        exchange<1>({.west_bytes = {{0xf0}},
                     .east_bytes = {{0x55}},
                     .boundary = SyncBoundary::AfterMark,
                     .fault = Fault::None,
                     .tick = 120});
        EXPECT((left.statr.read() & 0x28u) == 0);
    }

    void training_handoff_excludes_late_timer_request() {
        auto& shared = dma.channels[6];
        shared.cfgr = 1;
        shared.cntr = 2;
        timer_edge();
        EXPECT(shared.cntr == 1);
        dma.intfr = dma.intfr | 0x220u; // Sibling DMA flags.
        EXPECT(west.complete_training(timer_dma, {0xfffffff0u, 0xbd3u, false}));
        EXPECT(left.brr == 48 && timer_dma == 1);
        EXPECT(shared.cfgr == 0 && dma.intfr == 0x220u);
        EXPECT(west.arm_receive({.launch = 0, .bytes = 1}, SyncBoundary::AfterMark));
        const lib::Array<uint8_t, 1> payload{{0x12}};
        EXPECT(west.send_frame(payload, 0));
        left_model.observe_tx_arm();
        timer_edge();
        EXPECT(shared.cntr == 3 && dma.intfr == 0x220u);
        EXPECT(left_model.service_tx());
        EXPECT(shared.cntr == 2);
    }

    void overcapture_and_excessive_capture_interval_cannot_arm_rx() {
        EXPECT(!west.complete_training(timer_dma, {.first = 0, .last = 3072, .overcapture = true}));
        EXPECT(!west.arm_receive({.launch = 0, .bytes = 1}, SyncBoundary::AfterMark));
        EXPECT(
            !west.complete_training(timer_dma, {.first = 0, .last = 65536, .overcapture = false}));
        EXPECT(!west.arm_receive({.launch = 0, .bytes = 1}, SyncBoundary::AfterMark));
        EXPECT(west.complete_training(timer_dma, {.first = 0, .last = 3072, .overcapture = false}));
        EXPECT(west.arm_receive({.launch = 0, .bytes = 1}, SyncBoundary::AfterMark));
    }

    void break_discards_partial_dma_and_pending_uart_data() {
        EXPECT(west.complete_training(timer_dma, {0, 3072, false}));
        EXPECT(west.arm_receive({.launch = 0, .bytes = 1}, SyncBoundary::AfterMark));
        left_model.observe_rx_arm();
        left_model.receive(x035::ac::sync);
        EXPECT(left_model.service_rx());
        EXPECT(west.poll_receive(1) == RxProgress::Receiving);
        left_model.receive(0xff);
        west.abort_receive();
        EXPECT(!left_model.service_rx());
        EXPECT(!west.arm_receive({.launch = 2, .bytes = 1}, SyncBoundary::Aligned));

        const x035::TrainingMark mark{.falling = {.first = 100, .last = 3172, .overcapture = false},
                                      .rising = 3220,
                                      .uninterrupted_high = true};
        EXPECT(west.reacquire(timer_dma, mark, {.launch = 3412, .bytes = 1}));
        left_model.observe_rx_arm();
        EXPECT(!left_model.service_rx());
        const lib::Array<uint8_t, 3> frame{{x035::ac::sync, 0x17u, 0x17u}};
        for (auto byte : frame) {
            left_model.receive(byte);
            EXPECT(left_model.service_rx());
        }
        EXPECT(west.finish_receive(5000, [](lib::Span<const uint8_t> bytes) {
            return bytes.size() == 1 && bytes[0] == 0;
        }) == RxResult::Accepted);
    }

    void check_mark(x035::TrainingMark mark, uint32_t launch, bool expected) {
        EXPECT(west.reacquire(timer_dma, mark, {.launch = launch, .bytes = 1}) == expected);
        EXPECT(((left.ctlr1 & 0x04u) != 0) == expected);
        EXPECT(((left.ctlr3 & 0x40u) != 0) == expected);
        EXPECT(timer_dma == 1);
        west.abort_receive();
    }

    void training_mark_starts_after_wire_completion() {
        EXPECT(east.set_nominal_clock(48));
        EXPECT(east.send_training(10));
        clock_training_bytes();
        EXPECT(east.poll_transmit(20) == TxProgress::Complete);
        const lib::Array<uint8_t, 1> payload{{0xa5}};
        EXPECT(!east.send_frame(payload, 20 + (8 * 48) - 1));
        EXPECT(east.send_frame(payload, 20 + (8 * 48)));
        uint8_t wire = 0;
        right_model.observe_tx_arm();
        EXPECT(right_model.service_tx());
        EXPECT(right_model.start_character());
        EXPECT(right_model.finish_stop_bit(wire) && wire == x035::ac::sync);
    }

    void receive_deadline_and_extra_byte_force_new_mark() {
        EXPECT(east.set_nominal_clock(36));
        EXPECT(east.arm_receive({.launch = 0xfffffff0u, .bytes = 1}, SyncBoundary::AfterMark));
        EXPECT(east.poll_receive(19984) == RxProgress::Fault);
        EXPECT(!east.arm_receive({.launch = 20000, .bytes = 1}, SyncBoundary::Aligned));
        EXPECT(east.arm_receive({.launch = 20000, .bytes = 1}, SyncBoundary::AfterMark));
        right_model.observe_rx_arm();
        const lib::Array<uint8_t, 4> symbols{{0xe8u, 0x17u, 0x17u, 0x55u}};
        for (const uint8_t symbol : symbols) {
            right_model.receive(symbol);
            EXPECT(right_model.service_rx() == (symbol != 0x55u));
        }
        EXPECT(east.finish_receive(20010, [](auto) {
            EXPECT(false);
            return true;
        }) == RxResult::Incomplete);
        EXPECT(!east.arm_receive({.launch = 20020, .bytes = 1}, SyncBoundary::Aligned));
    }
};

TEST_CASE(duplex_frames_recover_one_port) {
    Board().duplex_frames_recover_one_port();
}

TEST_CASE(training_handoff_excludes_late_timer_request) {
    Board().training_handoff_excludes_late_timer_request();
}

TEST_CASE(overcapture_and_excessive_capture_interval_cannot_arm_rx) {
    Board().overcapture_and_excessive_capture_interval_cannot_arm_rx();
}

TEST_CASE(break_discards_partial_dma_and_pending_uart_data) {
    Board().break_discards_partial_dma_and_pending_uart_data();
}

TEST_CASE(reacquire_within_mark_only) {
    Board board;
    // 3073 ticks over 64 bits. BRR rounds down to 48. The final
    // falling edge precedes timer wrap by 16 ticks.
    constexpr uint32_t last = 0xfffffff0u;
    constexpr x035::TrainingCapture capture{
        .first = last - 3073u, .last = last, .overcapture = false};
    constexpr x035::TrainingMark mark{
        .falling = capture, .rising = last + 48u, .uninterrupted_high = true};
    board.check_mark(mark, last + 240u, false);
    board.check_mark(mark, last + 241u, true);
    board.check_mark(mark, last + 432u, true);
    board.check_mark(mark, last + 433u, false);
    board.check_mark(mark, last - 1u, false);
    board.check_mark({.falling = capture, .rising = last + 48u, .uninterrupted_high = false},
                     last + 300u, false);
    board.check_mark({.falling = capture, .rising = last + 24u, .uninterrupted_high = true},
                     last + 300u, false);
    board.check_mark({.falling = capture, .rising = last + 73u, .uninterrupted_high = true},
                     last + 300u, false);
    board.check_mark({.falling = {.first = last - 3073u, .last = last, .overcapture = true},
                      .rising = last + 48u,
                      .uninterrupted_high = true},
                     last + 300u, false);
}

TEST_CASE(training_mark_starts_after_wire_completion) {
    Board().training_mark_starts_after_wire_completion();
}

TEST_CASE(receive_deadline_and_extra_byte_force_new_mark) {
    Board().receive_deadline_and_extra_byte_force_new_mark();
}

} // namespace
