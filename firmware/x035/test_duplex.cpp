#include "../lib/range.hpp"
#include "../lib/test.hpp"
#include "duplex.hpp"

#include <cstdint>

namespace x035 {
struct RegisterModel {
    static void inject(Usart& port, uint16_t flags) {
        port.statr.m_bits = flags;
    }
    static uint32_t cleared(const Dma& dma) {
        return dma.intfcr.m_bits;
    }
};
} // namespace x035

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
} // namespace
