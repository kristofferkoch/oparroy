// Two-byte capacity. Sweep window size, launch across counter wrap,
// truncation, overflow, fault, expiry and contents on one port while
// a known-good two-byte train crosses the other.
#include "../dual_rx.hpp"
#include "../../lib/klee.hpp"
#include "../../lib/range.hpp"
#include "../../lib/span.hpp"

#include <cstdint>

namespace {

using Bytes = lib::Span<const uint8_t>;
using oparroy::RxResult;

struct Inputs {
    uint32_t launch;
    uint8_t length;
    uint8_t sent;
    uint8_t elapsed;
    uint8_t fault;
    uint8_t first;
    uint8_t second;
};

void check_left(oparroy::TrainReceiver<2, 4>& receiver, Inputs input) {
    const uint32_t sent = input.sent % 4;
    const uint32_t end = input.launch + input.elapsed;
    const bool complete =
        sent >= 1 && sent <= 2 && sent == input.length && input.elapsed < 4 && input.fault == 0;
    const auto left = [&](Bytes bytes) {
        KLEE_PROVE(complete && bytes.size() == sent && bytes[0] == input.first);
        if (sent == 2) {
            KLEE_PROVE(bytes[1] == input.second);
        }
        return input.first != 0;
    };
    const RxResult result = receiver.finish(end, left);
    if (complete) {
        KLEE_PROVE(result == (input.first == 0 ? RxResult::Rejected : RxResult::Accepted));
    } else {
        KLEE_PROVE(result == RxResult::Incomplete);
    }
    KLEE_PROVE(receiver.finish(end, left) == RxResult::Incomplete);
}

} // namespace

extern "C" int klee_dual_rx() {
    Inputs input{};
    klee_make_symbolic(&input, sizeof input, "input");
    const uint32_t sent = input.sent % 4;
    const uint32_t end = input.launch + input.elapsed;
    oparroy::DualRx<2, 4> ports;
    ports.left.start({.launch = input.launch, .bytes = input.length});
    ports.right.start({.launch = input.launch, .bytes = 2});
    ports.right.receive({.tick = input.launch, .value = 11});
    for (const uint32_t i : lib::irange(sent)) {
        ports.left.receive({.tick = end, .value = i == 0 ? input.first : input.second});
    }
    if (input.fault != 0) {
        ports.left.fault();
    }
    ports.right.receive({.tick = input.launch + 1, .value = 22});
    const auto right = [](Bytes bytes) {
        return bytes.size() == 2 && bytes[0] == 11 && bytes[1] == 22;
    };
    KLEE_PROVE(ports.right.finish(input.launch + 2, right) == RxResult::Accepted);

    check_left(ports.left, input);
    return 0;
}
