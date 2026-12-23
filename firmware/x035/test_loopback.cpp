#include "../lib/range.hpp"
#include "../lib/test.hpp"
#include "duplex.hpp"
#include "loopback.hpp"
#include "register_model.hpp"

#include <cstdint>

namespace {
using x035::RegisterModel;
using x035::Result;
using x035::Storage;

struct Fixture {
    x035::Rcc rcc{.reserved0 = 0,
                  .cfgr0 = 0x50,
                  .reserved1 = 0,
                  .reserved2 = 0,
                  .apb1prstr = 0x10,
                  .ahbpcenr = 4,
                  .apb2pcenr = 0x10,
                  .apb1pcenr = 0x20};
    uint32_t pcfr1 = 0x1000;
    uint32_t pa = 0x55554455;
    uint32_t pb = 0x33344333;
    x035::Dma dma{};
    x035::Usart left{};
    x035::Usart right{};
    x035::Board board{rcc, pcfr1, dma, left, pa, right, pb};
};

void check_active(const Fixture& f) {
    EXPECT(f.rcc.ahbpcenr == 5);
    EXPECT(f.rcc.apb2pcenr == 0x1d);
    EXPECT(f.rcc.apb1pcenr == 0x60020);
    EXPECT(f.rcc.apb1prstr == 0x10);
    EXPECT(f.pa == 0x55554955);
    EXPECT(f.pb == 0x33349333);
    EXPECT(f.left.brr == 80 && f.right.brr == 80);
    EXPECT(f.left.ctlr3 == 192 && f.right.ctlr3 == 192);
}

void check_released(const Fixture& f) {
    EXPECT(f.rcc.ahbpcenr == 4);
    EXPECT(f.rcc.apb2pcenr == 0x10);
    EXPECT(f.rcc.apb1pcenr == 0x20);
    EXPECT(f.pa == 0x55554455);
    EXPECT(f.pb == 0x33344333);
    EXPECT(f.left.ctlr1 == 0 && f.right.ctlr1 == 0);
    EXPECT(f.left.ctlr3 == 0 && f.right.ctlr3 == 0);
    for (const auto& channel : f.dma.channels) {
        EXPECT(channel.cfgr == 0);
    }
}

void cross_wires(Storage& source, Storage& peer) {
    for (auto i : lib::irange(source.incoming.size())) {
        source.incoming[i] = peer.outgoing[i];
        peer.incoming[i] = source.outgoing[i];
    }
}
void drained(Fixture& f) {
    for (auto& channel : f.dma.channels) {
        channel.cntr = 0;
    }
    f.dma.intfr = 0x02200220;
    RegisterModel::inject(f.left, 0xc0);
    RegisterModel::inject(f.right, 0xc0);
}

TEST_CASE(crossed_transfer_waits_for_slowest_port) {
    Fixture f{};
    unsigned calls = 0;
    auto poll = [&](Storage& first, Storage& second) {
        ++calls;
        check_active(f);
        cross_wires(first, second);
        EXPECT(first.incoming[0] == 0xff && second.incoming[0] == 0);
        EXPECT(first.incoming[7] == 0xf2 && second.incoming[7] == 0x0d);
        drained(f);
        if (calls == 1) {
            f.dma.intfr = 0x02200200;
        } else if (calls == 2) {
            RegisterModel::inject(f.left, 0x80);
        } else if (calls == 3) {
            RegisterModel::inject(f.right, 0x80);
        }
    };
    EXPECT(f.board.run(poll) == Result::Pass);
    EXPECT(calls == 4);
    check_released(f);
}

TEST_CASE(crossed_transfer_rejects_one_changed_byte_on_either_side) {
    for (auto i : lib::irange(16u)) {
        Fixture f{};
        auto poll = [&](Storage& first, Storage& second) {
            cross_wires(first, second);
            auto& bytes = i < 8 ? first.incoming : second.incoming;
            bytes[i % 8] = static_cast<uint8_t>(bytes[i % 8] ^ 1u);
            drained(f);
        };
        EXPECT(f.board.run(poll) == Result::Data);
        check_released(f);
    }
}

TEST_CASE(missing_jumper_times_out) {
    Fixture f{};
    unsigned calls = 0;
    auto poll = [&](Storage&, Storage&) { ++calls; };
    EXPECT(f.board.run(poll) == Result::Timeout);
    EXPECT(calls == 32768u);
    check_released(f);
}

void no_transfer(Storage& /*first*/, Storage& /*second*/) {
    EXPECT(false);
}

TEST_CASE(refuse_wrong_hclk_and_active_gates) {
    Fixture f{};
    f.rcc.cfgr0 = 0;
    EXPECT(f.board.run(no_transfer) == Result::Clock);
    f.rcc.cfgr0 = 0x50;
    f.rcc.ahbpcenr = 5;
    EXPECT(f.board.run(no_transfer) == Result::Busy);
    f.rcc.ahbpcenr = 4;
    f.rcc.apb1pcenr = 0x20000;
    EXPECT(f.board.run(no_transfer) == Result::Busy);
    f.rcc.apb1pcenr = 0x20;
    f.rcc.apb1prstr = 0x40000;
    EXPECT(f.board.run(no_transfer) == Result::Busy);
    check_released(f);
}

TEST_CASE(refuse_nondefault_pins_or_routes) {
    Fixture f{};
    f.pcfr1 = 0x80;
    EXPECT(f.board.run(no_transfer) == Result::Pads);
    f.pcfr1 = 0x800;
    EXPECT(f.board.run(no_transfer) == Result::Pads);
    f.pcfr1 = 0;
    f.pa = 0;
    EXPECT(f.board.run(no_transfer) == Result::Pads);
    EXPECT(f.pa == 0);
    f.pa = 0x55554455;
    f.pb = 0;
    EXPECT(f.board.run(no_transfer) == Result::Pads);
    EXPECT(f.pb == 0);
    f.pb = 0x33344333;
    check_released(f);
}

TEST_CASE(second_arm_failure_releases_first_receiver) {
    Fixture f{};
    RegisterModel::inject(f.right, 0x20);
    EXPECT(f.board.run(no_transfer) == Result::Arm);
    check_released(f);
}
} // namespace
