#include "../lib/array.hpp"
#include "../lib/range.hpp"
#include "../lib/test.hpp"
#include "duplex.hpp"

#include <cstdint>

#include "register_model.hpp"
#include "usart_dma_model.hpp"
namespace {
using x035::Port;
using x035::RegisterModel;

struct Board {
    x035::Dma dma{};
    x035::Usart left{};
    x035::Usart right{};
    x035::Buffers<4> first{};
    x035::Buffers<3> second{};
    x035::Trial<Port::Left, 4> west{dma, left, first};
    x035::Trial<Port::Right, 3> east{dma, right, second};
};

template <typename Bytes> bool matches(const x035::Channel& channel, Bytes& bytes) {
    return channel.maddr == static_cast<uint32_t>(reinterpret_cast<uintptr_t>(bytes.data())) &&
           channel.cntr == bytes.size();
}

TEST_CASE(independent_clocks_and_dma) {
    Board board{};
    auto& dma = board.dma;
    EXPECT(board.west.arm(48));
    EXPECT(RegisterModel::cleared(dma) == 0x01100000u);
    EXPECT(board.east.arm(36));
    EXPECT(RegisterModel::cleared(dma) == 0x110u);
    EXPECT(board.left.brr == 48 && board.right.brr == 36);
    EXPECT(board.left.ctlr1 == 0x200cu && board.right.ctlr1 == 0x200cu);
    EXPECT(board.left.ctlr3 == 64 && board.right.ctlr3 == 64);
}

TEST_CASE(independent_addresses_and_direction) {
    Board board{};
    auto& channel = board.dma.channels;
    EXPECT(board.west.arm(48));
    EXPECT(board.east.arm(36));
    EXPECT(matches(channel[5], board.first.incoming));
    EXPECT(matches(channel[6], board.first.outgoing));
    EXPECT(matches(channel[2], board.second.incoming));
    EXPECT(matches(channel[1], board.second.outgoing));
    EXPECT(channel[5].paddr == 0x40004404u && channel[6].paddr == 0x40004404u);
    EXPECT(channel[2].paddr == 0x40004804u && channel[1].paddr == 0x40004804u);
    EXPECT(channel[5].cfgr == 0x2081u && channel[2].cfgr == 0x2081u);
    EXPECT(channel[6].cfgr == 0x91u && channel[1].cfgr == 0x91u);
}

TEST_CASE(launch_after_arming) {
    Board board{};
    EXPECT(board.west.arm(48));
    EXPECT(board.east.arm(36));
    EXPECT(board.west.launch());
    EXPECT(board.left.ctlr3 == 192 && board.right.ctlr3 == 64);
    EXPECT(board.east.launch());
    EXPECT(board.left.statr.read() == 0x320u && board.right.statr.read() == 0x320u);
    EXPECT(board.right.ctlr3 == 192);
}

TEST_CASE(independent_completion) {
    Board board{};
    auto& dma = board.dma;
    auto& channel = dma.channels;
    EXPECT(board.west.arm(48));
    EXPECT(board.east.arm(36));
    EXPECT(board.west.launch());
    EXPECT(board.east.launch());
    // A left overrun and a DMA error must not poison right completion.
    dma.intfr = 0x02a00220u;
    channel[5].cntr = 0;
    channel[6].cntr = 0;
    RegisterModel::inject(board.left, 0x48u);
    EXPECT(!board.west.finish({}));
    EXPECT(board.left.ctlr3 == 0 && board.left.ctlr1 == 0);
    EXPECT(channel[5].cfgr == 0 && channel[6].cfgr == 0);
    EXPECT(board.right.ctlr3 == 192 && channel[1].cfgr != 0 && channel[2].cfgr != 0);
    channel[1].cntr = 0;
    channel[2].cntr = 0;
    RegisterModel::inject(board.right, 0xc0u);
    board.second.incoming[0] = 0x83;
    board.second.incoming[1] = 0x00;
    board.second.incoming[2] = 0xff;
    EXPECT(board.east.finish({{0x83, 0x00, 0xff}}));
}

TEST_CASE(closed_trial_cannot_rearm) {
    Board board{};
    EXPECT(board.east.arm(48));
    EXPECT(board.east.launch());
    RegisterModel::inject(board.right, 0x40);
    board.dma.intfr = 0x220;
    board.dma.channels[1].cntr = 0;
    board.dma.channels[2].cntr = 0;
    EXPECT(board.east.finish({}));
    EXPECT(!board.east.finish({}));
    EXPECT(!board.east.arm(48));
}

struct Sample {
    uint32_t flags = 0x02200000u;
    uint16_t status = 0x40u;
    uint32_t rx = 0;
    uint32_t tx = 0;
    uint8_t final_byte = 0;
};

bool accepts(Sample sample) {
    Board board{};
    EXPECT(board.west.arm(36));
    EXPECT(board.west.launch());
    RegisterModel::inject(board.left, sample.status);
    board.dma.intfr = sample.flags;
    board.dma.channels[5].cntr = sample.rx;
    board.dma.channels[6].cntr = sample.tx;
    board.first.incoming[3] = sample.final_byte;
    return board.west.finish({});
}

TEST_CASE(reject_incomplete_or_damaged_window) {
    EXPECT(accepts({}));
    EXPECT(!accepts({.final_byte = 1}));
    EXPECT(!accepts({.status = 0x80u}));
    EXPECT(!accepts({.status = 0x60u}));
    for (auto bit : lib::irange(4u)) {
        EXPECT(!accepts({.status = static_cast<uint16_t>(0x40u | (1u << bit))}));
    }
    EXPECT(!accepts({.rx = 1}));
    EXPECT(!accepts({.tx = 1}));
    EXPECT(!accepts({.flags = 0x02000000u}));
    EXPECT(!accepts({.flags = 0x00200000u}));
    EXPECT(!accepts({.flags = 0x02a00000u}));
    EXPECT(!accepts({.flags = 0x0a200000u}));
}

TEST_CASE(refuse_active_hardware) {
    x035::Dma dma{};
    x035::Usart uart{};
    x035::Buffers<1> bytes{};
    {
        x035::Trial<Port::Right, 1> trial{dma, uart, bytes};
        EXPECT(!trial.launch());
        EXPECT(!trial.finish({}));
        EXPECT(!trial.arm(15));
        uart.ctlr1 = 1;
        EXPECT(!trial.arm(48));
        uart.ctlr1 = 0;
        uart.ctlr3 = 1;
        EXPECT(!trial.arm(48));
        uart.ctlr3 = 0;
        RegisterModel::inject(uart, 0x20u);
        EXPECT(!trial.arm(48));
        RegisterModel::inject(uart, 0);
        dma.channels[1].cfgr = 1;
        EXPECT(!trial.arm(48));
        dma.channels[1].cfgr = 0;
        dma.channels[2].cfgr = 1;
        EXPECT(!trial.arm(48));
        EXPECT(RegisterModel::cleared(dma) == 0 && uart.brr == 0);
    }
}

TEST_CASE(abort_before_launch) {
    x035::Dma dma{};
    x035::Usart uart{};
    x035::Buffers<1> bytes{};
    {
        x035::Trial<Port::Right, 1> trial{dma, uart, bytes};
        EXPECT(trial.arm(48));
    }
    EXPECT(dma.channels[1].cfgr == 0 && dma.channels[2].cfgr == 0);
    EXPECT(uart.ctlr1 == 0 && uart.ctlr3 == 0);
}

TEST_CASE(abort_on_scope_exit) {
    x035::Dma dma{};
    x035::Usart uart{};
    x035::Buffers<1> bytes{};
    {
        x035::Trial<Port::Right, 1> trial{dma, uart, bytes};
        EXPECT(trial.arm(16));
        EXPECT(!trial.arm(48));
        EXPECT(!trial.finish({}));
        EXPECT(trial.launch());
        EXPECT(!trial.launch());
    }
    EXPECT(dma.channels[1].cfgr == 0 && dma.channels[2].cfgr == 0);
    EXPECT(uart.ctlr1 == 0 && uart.ctlr3 == 0);
}

enum class Arrival : uint8_t { Normal, LeftOverrun };

class SimulatedBoard {
    x035::Dma dma{};
    x035::Usart left{};
    x035::Usart right{};
    x035::Buffers<2> left_data{};
    x035::Buffers<2> right_data{};
    x035::UsartDmaModel<Port::Left, 2> left_model{dma, left, left_data};
    x035::UsartDmaModel<Port::Right, 2> right_model{dma, right, right_data};

    using West = x035::Trial<Port::Left, 2, x035::ModelRegisterAccess>;
    using East = x035::Trial<Port::Right, 2, x035::ModelRegisterAccess>;

public:
    struct Traffic {
        lib::Array<uint8_t, 2> left_rx;
        lib::Array<uint8_t, 2> right_rx;
        lib::Array<uint8_t, 2> left_tx;
        lib::Array<uint8_t, 2> right_tx;
    };

    void exchange(const Traffic& traffic, Arrival arrival) {
        for (auto i : lib::irange(traffic.left_tx.size())) {
            left_data.outgoing[i] = traffic.left_tx[i];
            right_data.outgoing[i] = traffic.right_tx[i];
        }
        West west{dma, left, left_data};
        East east{dma, right, right_data};
        launch(west, east);
        receive_first_bytes(traffic, arrival);
        start_transmit(east);
        finish_left(traffic, arrival, west);
        finish_right(traffic, east);
    }

private:
    void launch(West& west, East& east) {
        const uint32_t old_right_flags = dma.intfr & 0x330u;
        EXPECT(west.arm(48));
        EXPECT((dma.intfr & 0x330u) == old_right_flags);
        EXPECT(east.arm(36));
        EXPECT(dma.intfr == 0);
        EXPECT(!right_model.service_tx());
        EXPECT(west.launch());
        EXPECT(east.launch());
        EXPECT((right.statr.read() & 0xc0u) == 0x80u);
    }

    void receive_first_bytes(const Traffic& traffic, Arrival arrival) {
        left_model.receive(traffic.left_rx[0]);
        if (arrival == Arrival::LeftOverrun) {
            // The second character arrives while RX DMA is still pending.
            left_model.receive(0xffu);
            EXPECT((left.statr.read() & 0x28u) == 0x28u);
        }
        EXPECT(left_model.service_rx());
        left_model.receive(traffic.left_rx[1]);
        EXPECT(left_model.service_rx());
        right_model.receive(traffic.right_rx[0]);
        EXPECT(right_model.service_rx());
    }

    void start_transmit(East& east) {
        EXPECT(left_model.service_tx());
        EXPECT(right_model.service_tx());
        EXPECT(left_model.start_character());
        EXPECT(right_model.start_character());
        // DMA can load the second byte while the first is still shifting.
        EXPECT(left_model.service_tx());
        EXPECT(right_model.service_tx());
        EXPECT(dma.channels[1].cntr == 0 && (dma.intfr & 0x20u) != 0);
        EXPECT(!east.transfer_complete());
    }

    void finish_left(const Traffic& traffic, Arrival arrival, West& west) {
        uint8_t sent = 0;
        EXPECT(left_model.finish_stop_bit(sent) && sent == traffic.left_tx[0]);
        EXPECT(right_model.finish_stop_bit(sent) && sent == traffic.right_tx[0]);
        EXPECT(left_model.start_character());
        EXPECT(right_model.start_character());
        EXPECT(left_model.finish_stop_bit(sent) && sent == traffic.left_tx[1]);
        EXPECT(west.transfer_complete());
        EXPECT(left_data.incoming[0] == traffic.left_rx[0]);
        EXPECT(left_data.incoming[1] == traffic.left_rx[1]);
        EXPECT(west.finish(traffic.left_rx) == (arrival == Arrival::Normal));
    }

    void finish_right(const Traffic& traffic, East& east) {
        uint8_t sent = 0;
        // RX continues after the left closes. Both right DMA channels
        // then finish, while the last right stop bit is still pending.
        right_model.receive(traffic.right_rx[1]);
        EXPECT(right_model.service_rx());
        EXPECT(dma.channels[1].cntr == 0 && dma.channels[2].cntr == 0);
        EXPECT((dma.intfr & 0x220u) == 0x220u);
        EXPECT(!east.transfer_complete());
        EXPECT(right_model.finish_stop_bit(sent) && sent == traffic.right_tx[1]);
        EXPECT(east.transfer_complete());
        EXPECT(east.finish(traffic.right_rx));
    }
};

TEST_CASE(back_to_back_duplex_with_left_overrun) {
    SimulatedBoard board{};
    board.exchange({.left_rx = {{0x1a, 0x29}},
                    .right_rx = {{0x38, 0x47}},
                    .left_tx = {{0x56, 0x65}},
                    .right_tx = {{0x74, 0x83}}},
                   Arrival::Normal);
    board.exchange({.left_rx = {{0x9b, 0xac}},
                    .right_rx = {{0xbd, 0xce}},
                    .left_tx = {{0xdf, 0xe1}},
                    .right_tx = {{0xf2, 0x03}}},
                   Arrival::LeftOverrun);
}
} // namespace
