#pragma once

#include "../lib/array.hpp"
#include "../lib/range.hpp"
#include "../lib/span.hpp"
#include "duplex.hpp"
#include "link_scheduler.hpp"

#include <cstddef>
#include <cstdint>

namespace x035 {

// One FIFO per port. Queue operations and scheduler operations share
// one service context. The active DMA block uses the scheduler buffer.
template <Port Side, uint16_t PayloadCapacity, uint32_t TimeoutTicks, std::size_t Depth,
          typename Access = RegisterAccess>
class LinkTxQueue {
    using Scheduler = LinkScheduler<Side, PayloadCapacity, TimeoutTicks, Access>;

    struct Frame {
        lib::Array<uint8_t, PayloadCapacity> bytes{};
        std::size_t size = 0;
    };

public:
    explicit LinkTxQueue(Scheduler& scheduler) : m_scheduler(scheduler) {}
    LinkTxQueue(const LinkTxQueue&) = delete;
    LinkTxQueue(LinkTxQueue&&) = delete;
    LinkTxQueue& operator=(const LinkTxQueue&) = delete;
    LinkTxQueue& operator=(LinkTxQueue&&) = delete;
    ~LinkTxQueue() = default;

    [[nodiscard]] bool enqueue(lib::Span<const uint8_t> payload) {
        if (m_size == Depth || payload.size() == 0 || payload.size() > PayloadCapacity) {
            return false;
        }
        auto& slot = m_frames[(m_head + m_size) % Depth];
        for (auto i : lib::irange(payload.size())) {
            slot.bytes[i] = payload[i];
        }
        slot.size = payload.size();
        ++m_size;
        return true;
    }

    // Call at a permitted wire boundary. A busy scheduler or enforced
    // mark keeps the head pending. Once launched, poll_transmit reports
    // the result and the caller decides how to handle a failed frame.
    [[nodiscard]] bool start_next(uint32_t now) {
        if (m_size == 0) {
            return false;
        }
        const auto& frame = m_frames[m_head];
        if (!m_scheduler.send_frame({frame.bytes.data(), frame.size}, now)) {
            return false;
        }
        m_head = (m_head + 1u) % Depth;
        --m_size;
        return true;
    }

private:
    Scheduler& m_scheduler;
    lib::Array<Frame, Depth> m_frames{};
    std::size_t m_head = 0;
    std::size_t m_size = 0;
};

} // namespace x035
