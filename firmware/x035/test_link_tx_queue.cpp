#include "../lib/array.hpp"
#include "../lib/range.hpp"
#include "../lib/span.hpp"
#include "../lib/test.hpp"
#include "../protocol/dual_rx.hpp"
#include "ac_framing.hpp"
#include "duplex.hpp"
#include "link_scheduler.hpp"
#include "link_tx_queue.hpp"
#include "usart_dma_model.hpp"

#include <cstddef>
#include <cstdint>

namespace {

using oparroy::RxResult;
using x035::Port;
using x035::RxProgress;
using x035::TxProgress;
using x035::ac::SyncBoundary;

template <Port Side> class TestPort {
    using Scheduler = x035::LinkScheduler<Side, 3, 50, x035::ModelRegisterAccess>;

    using Queue = x035::LinkTxQueue<Side, 3, 50, 2, x035::ModelRegisterAccess>;

public:
    explicit TestPort(x035::Dma& dma)
        : m_model(dma, m_usart, m_buffers), m_scheduler(dma, m_usart, m_buffers) {}

    [[nodiscard]] Scheduler& scheduler() {
        return m_scheduler;
    }

    [[nodiscard]] Queue& queue() {
        return m_queue;
    }

    void arm(uint32_t tick, std::size_t bytes) {
        EXPECT(m_scheduler.arm_receive({.launch = tick, .bytes = bytes}, SyncBoundary::AfterMark));
        m_model.observe_rx_arm();
    }

    void arrive(uint8_t byte) {
        m_model.receive(byte);
        EXPECT(m_model.service_rx());
    }

    template <std::size_t N>
    void check_receive(uint32_t tick, const lib::Array<uint8_t, N>& expected) {
        EXPECT(m_scheduler.finish_receive(tick, [&expected](lib::Span<const uint8_t> bytes) {
            EXPECT(bytes.size() == expected.size());
            for (auto i : lib::irange(expected.size())) {
                EXPECT(i < bytes.size() && bytes[i] == expected[i]);
            }
            return true;
        }) == RxResult::Accepted);
    }

    void start(uint32_t tick) {
        EXPECT(m_queue.start_next(tick));
        m_model.observe_tx_arm();
    }

    void shift() {
        EXPECT(m_model.service_tx());
        EXPECT(m_model.start_character());
    }

    void check_stop(uint8_t expected) {
        uint8_t wire = 0;
        EXPECT(m_model.finish_stop_bit(wire) && wire == expected);
    }

    void send_character(uint8_t expected) {
        shift();
        check_stop(expected);
    }

private:
    x035::Usart m_usart{};
    x035::Buffers<Scheduler::buffer_size> m_buffers{};
    x035::UsartDmaModel<Side, Scheduler::buffer_size> m_model;
    Scheduler m_scheduler;
    Queue m_queue{m_scheduler};
};

constexpr lib::Array<uint8_t, 1> one_byte{{0xa5}};
constexpr lib::Array<uint8_t, 2> two_bytes{{0x01, 0x23}};
constexpr lib::Array<uint8_t, 3> three_bytes{{0x01, 0x23, 0x45}};

void fill_queues(TestPort<Port::Left>& west, TestPort<Port::Right>& east) {
    auto caller_buffer = one_byte;
    EXPECT(!west.queue().enqueue({caller_buffer.data(), 0}));
    EXPECT(west.queue().enqueue(caller_buffer));
    caller_buffer[0] = 0;
    EXPECT(west.queue().enqueue(two_bytes));
    EXPECT(!west.queue().enqueue(three_bytes));
    EXPECT(east.queue().enqueue(three_bytes));
    EXPECT(east.queue().enqueue(one_byte));
}

void finish_east_queue(TestPort<Port::Right>& east) {
    east.send_character(0x56);
    east.send_character(0x47);
    east.send_character(0x2b);
    EXPECT(east.scheduler().poll_transmit(24) == TxProgress::Complete);
    east.start(25);
    east.send_character(0xe8);
    east.send_character(0x9c);
    east.send_character(0x4e);
    EXPECT(east.scheduler().poll_transmit(26) == TxProgress::Complete);
    EXPECT(!east.queue().start_next(27));
}

TEST_CASE(staggered_transmit_queues_keep_order_across_wrap) {
    x035::Dma dma{};
    TestPort<Port::Left> west{dma};
    TestPort<Port::Right> east{dma};
    volatile uint16_t timer_dma = 0x1000u;
    EXPECT(west.scheduler().complete_training(timer_dma, {20, 3092, false}));
    EXPECT(east.scheduler().set_nominal_clock(36));

    fill_queues(west, east);
    west.start(10);
    EXPECT(west.queue().enqueue(three_bytes));
    EXPECT(!west.queue().start_next(11));
    west.send_character(0xe8);
    west.send_character(0x9c);
    west.shift();

    east.start(17);
    east.send_character(0xe8);
    EXPECT(west.scheduler().poll_transmit(17) == TxProgress::Sending);
    EXPECT(!west.queue().start_next(17));
    west.check_stop(0x4e);
    EXPECT(west.scheduler().poll_transmit(18) == TxProgress::Complete);
    west.start(19);
    west.send_character(0xe8);
    west.send_character(0x17);
    east.send_character(0x17);
    west.send_character(0x56);
    west.send_character(0x3c);
    EXPECT(west.scheduler().poll_transmit(20) == TxProgress::Complete);
    west.start(21);
    west.send_character(0xe8);
    west.send_character(0x17);
    west.send_character(0x56);
    west.send_character(0x47);
    west.send_character(0x2b);
    EXPECT(west.scheduler().poll_transmit(22) == TxProgress::Complete);
    EXPECT(!west.queue().start_next(23));

    finish_east_queue(east);
}

TEST_CASE(partial_receive_recovery_leaves_other_stream_live) {
    x035::Dma dma{};
    TestPort<Port::Left> west{dma};
    TestPort<Port::Right> east{dma};
    volatile uint16_t timer_dma = 0x1000u;
    EXPECT(west.scheduler().complete_training(timer_dma, {20, 3092, false}));
    EXPECT(east.scheduler().set_nominal_clock(36));

    west.arm(10, 2);
    west.arrive(0xe8); // The left peer stops after sync.
    EXPECT(west.scheduler().poll_receive(11) == RxProgress::Receiving);
    east.arm(30, 2);
    east.arrive(0xe8);
    east.arrive(0x17);
    EXPECT(east.scheduler().poll_receive(31) == RxProgress::Receiving);

    // Right TX is a separate frame from the external right RX stream.
    EXPECT(east.queue().enqueue(one_byte));
    east.start(32);
    east.send_character(0xe8);
    east.send_character(0x9c);
    east.shift();
    EXPECT(west.scheduler().poll_receive(60) == RxProgress::Fault);
    EXPECT(east.scheduler().poll_receive(60) == RxProgress::Receiving);
    EXPECT(east.scheduler().poll_transmit(60) == TxProgress::Sending);

    west.arm(61, 1);
    west.arrive(0xe8);
    east.arrive(0x56);
    west.arrive(0x9c);
    east.arrive(0x3c);
    EXPECT(east.scheduler().poll_receive(62) == RxProgress::Ready);
    EXPECT(west.scheduler().poll_receive(62) == RxProgress::Receiving);
    east.check_receive(63, two_bytes);
    east.check_stop(0x4e);
    EXPECT(east.scheduler().poll_transmit(63) == TxProgress::Complete);

    west.arrive(0x4e);
    EXPECT(west.scheduler().poll_receive(64) == RxProgress::Ready);
    west.check_receive(65, one_byte);
}

} // namespace
