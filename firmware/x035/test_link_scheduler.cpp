#include "../lib/test.hpp"
#include "link_scheduler.hpp"
#include "usart_dma_model.hpp"

namespace {
using oparroy::RxResult;
using x035::Port;
using x035::RxProgress;
using x035::TxProgress;
using x035::ac::SyncBoundary;

template <Port Side>
using Scheduler = x035::LinkScheduler<Side, 40, 20000, x035::ModelRegisterAccess>;

enum class Fault : uint8_t { None, LeftOverrun };

struct Board {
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

    template <std::size_t N>
    void exchange(const lib::Array<uint8_t, N>& west_bytes, const lib::Array<uint8_t, N>& east_bytes,
                  SyncBoundary boundary, Fault fault, uint32_t now) {
        EXPECT(west.arm_receive({now, N}, boundary));
        EXPECT(east.arm_receive({now, N}, boundary));
        left_model.observe_rx_arm();
        right_model.observe_rx_arm();
        EXPECT(west.send_frame(west_bytes, now));
        EXPECT(east.send_frame(east_bytes, now));
        left_model.observe_tx_arm();
        right_model.observe_tx_arm();
        const uint32_t count = 1u + (8u * N + 5u) / 6u;
        for (auto i : lib::irange(count)) {
            ++now;
            EXPECT(left_model.service_tx());
            EXPECT(right_model.service_tx());
            EXPECT(left_model.start_character());
            EXPECT(right_model.start_character());
            if (i + 1 == count) {
                EXPECT(dma.channels[1].cntr == 0);
                EXPECT(east.poll_transmit(now) == TxProgress::Sending);
            }
            uint8_t wire = 0;
            EXPECT(left_model.finish_stop_bit(wire));
            right_model.receive(wire);
            EXPECT(right_model.service_rx());
            const auto expected_progress = i + 1 == count ? RxProgress::Ready : RxProgress::Receiving;
            EXPECT(east.poll_receive(now) == expected_progress);
            EXPECT(right_model.finish_stop_bit(wire));
            left_model.receive(wire);
            if (fault == Fault::None) {
                EXPECT(left_model.service_rx());
                EXPECT(west.poll_receive(now) == expected_progress);
            } else if (i == 1) {
                EXPECT((left.statr.read() & 0x08u) != 0);
                EXPECT(west.poll_receive(now) == RxProgress::Fault);
                EXPECT(!left_model.service_rx());
            }
        }
        EXPECT(west.poll_transmit(now) == TxProgress::Complete);
        EXPECT(east.poll_transmit(now) == TxProgress::Complete);
        EXPECT(east.finish_receive(now, [&west_bytes](lib::Span<const uint8_t> bytes) {
            return matches(bytes, west_bytes);
        }) == RxResult::Accepted);
        EXPECT(west.finish_receive(now, [&east_bytes, fault](lib::Span<const uint8_t> bytes) {
            EXPECT(fault == Fault::None);
            return matches(bytes, east_bytes);
        }) == (fault == Fault::None ? RxResult::Accepted : RxResult::Incomplete));
    }

    template <std::size_t N>
    static bool matches(lib::Span<const uint8_t> bytes, const lib::Array<uint8_t, N>& expected) {
        if (bytes.size() != expected.size()) {
            return false;
        }
        for (auto i : lib::irange(bytes.size())) {
            if (bytes[i] != expected[i]) {
                return false;
            }
        }
        return true;
    }
};

TEST_CASE(duplex_frames_recover_one_port) {
    Board board;
    EXPECT(board.west.complete_training(board.timer_dma, {20, 3092, false}));
    EXPECT(board.east.set_nominal_clock(36));
    board.exchange<1>({{0x01}}, {{0x02}}, SyncBoundary::AfterMark, Fault::None, 100);
    board.exchange<2>({{0xab, 0xcd}}, {{0x17, 0xe8}}, SyncBoundary::Aligned, Fault::LeftOverrun, 110);

    // The overrun left a pending byte. It cannot reopen an aligned block
    // or consume space once a new mark starts a window.
    EXPECT((board.left.statr.read() & 0x28u) == 0x28u);
    EXPECT(!board.west.arm_receive({120, 1}, SyncBoundary::Aligned));
    board.exchange<1>({{0xf0}}, {{0x55}}, SyncBoundary::AfterMark, Fault::None, 120);
    EXPECT((board.left.statr.read() & 0x28u) == 0);
}

TEST_CASE(training_handoff_excludes_late_timer_request) {
    Board board;
    auto& shared = board.dma.channels[6];
    shared.cfgr = 1;
    shared.cntr = 2;
    board.timer_edge();
    EXPECT(shared.cntr == 1);
    board.dma.intfr = board.dma.intfr | 0x220u; // Sibling DMA flags.
    EXPECT(board.west.complete_training(board.timer_dma, {0xfffffff0u, 0xbd3u, false}));
    EXPECT(board.left.brr == 48 && board.timer_dma == 1);
    EXPECT(shared.cfgr == 0 && board.dma.intfr == 0x220u);
    EXPECT(board.west.arm_receive({0, 1}, SyncBoundary::AfterMark));
    const lib::Array<uint8_t, 1> payload{{0x12}};
    EXPECT(board.west.send_frame(payload, 0));
    board.left_model.observe_tx_arm();
    board.timer_edge();
    EXPECT(shared.cntr == 3 && board.dma.intfr == 0x220u);
    EXPECT(board.left_model.service_tx());
    EXPECT(shared.cntr == 2);
}

TEST_CASE(overcapture_and_excessive_capture_interval_cannot_arm_rx) {
    Board board;
    EXPECT(!board.west.complete_training(board.timer_dma, {0, 3072, true}));
    EXPECT(!board.west.arm_receive({0, 1}, SyncBoundary::AfterMark));
    EXPECT(!board.west.complete_training(board.timer_dma, {0, 65536, false}));
    EXPECT(!board.west.arm_receive({0, 1}, SyncBoundary::AfterMark));
    EXPECT(board.west.complete_training(board.timer_dma, {0, 3072, false}));
    EXPECT(board.west.arm_receive({0, 1}, SyncBoundary::AfterMark));
}

TEST_CASE(training_mark_starts_after_wire_completion) {
    Board board;
    EXPECT(board.east.set_nominal_clock(48));
    EXPECT(board.east.send_training(10));
    board.right_model.observe_tx_arm();
    uint8_t wire = 0;
    for (auto i : lib::irange(x035::ac::training_characters)) {
        EXPECT(board.right_model.service_tx());
        EXPECT(board.right_model.start_character());
        EXPECT(board.east.poll_transmit(11u + i) == TxProgress::Sending);
        EXPECT(board.right_model.finish_stop_bit(wire) && wire == x035::ac::filler);
    }
    EXPECT(board.east.poll_transmit(20) == TxProgress::Complete);
    const lib::Array<uint8_t, 1> payload{{0xa5}};
    EXPECT(!board.east.send_frame(payload, 20 + 8 * 48 - 1));
    EXPECT(board.east.send_frame(payload, 20 + 8 * 48));
    board.right_model.observe_tx_arm();
    EXPECT(board.right_model.service_tx());
    EXPECT(board.right_model.start_character());
    EXPECT(board.right_model.finish_stop_bit(wire) && wire == x035::ac::sync);
}

TEST_CASE(receive_deadline_and_extra_byte_force_new_mark) {
    Board board;
    EXPECT(board.east.set_nominal_clock(36));
    EXPECT(board.east.arm_receive({0xfffffff0u, 1}, SyncBoundary::AfterMark));
    EXPECT(board.east.poll_receive(19984) == RxProgress::Fault);
    EXPECT(!board.east.arm_receive({20000, 1}, SyncBoundary::Aligned));
    EXPECT(board.east.arm_receive({20000, 1}, SyncBoundary::AfterMark));
    board.right_model.observe_rx_arm();
    const lib::Array<uint8_t, 4> symbols{{0xe8u, 0x17u, 0x17u, 0x55u}};
    for (uint8_t symbol : symbols) {
        board.right_model.receive(symbol);
        EXPECT(board.right_model.service_rx() == (symbol != 0x55u));
    }
    EXPECT(board.east.finish_receive(20010, [](auto) {
        EXPECT(false);
        return true;
    }) == RxResult::Incomplete);
    EXPECT(!board.east.arm_receive({20020, 1}, SyncBoundary::Aligned));
}

} // namespace
