#pragma once

// CH32X035 receive core. The scheduler owns delimiters, lengths and
// timestamps. The two ports never share a byte count, buffer or deadline.
// See docs/two-ports.md#write-safety-during-handover.
#include "../lib/array.hpp"
#include "../lib/span.hpp"

#include <cstddef>
#include <cstdint>

namespace oparroy {

struct RxWindow {
    uint32_t launch;
    std::size_t bytes;
};

struct RxByte {
    uint32_t tick;
    uint8_t value;
};

enum class RxResult : uint8_t { Incomplete, Rejected, Accepted };

template <std::size_t Capacity, uint32_t TimeoutTicks> class TrainReceiver {
    static_assert(Capacity > 0 && TimeoutTicks > 0);

public:
    // Only a trusted start event re-arms a port. Even an invalid new
    // window discards all previous work. Zero expected bytes means idle.
    constexpr void start(RxWindow window) {
        m_count = 0;
        m_window = window;
        if (window.bytes > Capacity) {
            fault();
        }
    }

    // UART error, lost DMA entries, reset or a handover.
    constexpr void fault() {
        m_window.bytes = 0;
    }

    // Use one monotonic uint32_t clock per port. Service a live window
    // before a whole counter revolution, including while the line is quiet.
    constexpr void expire(uint32_t now) {
        if (now - m_window.launch >= TimeoutTicks) {
            fault();
        }
    }

    constexpr void receive(RxByte byte) {
        expire(byte.tick);
        if (m_count >= m_window.bytes) {
            fault();
            return;
        }
        m_storage[m_count] = byte.value;
        ++m_count;
    }

    // Close exactly once, after all bytes and error flags for this
    // window. Validation is synchronous. The callback must check integrity
    // and assignment before applying anything and must not retain the span.
    template <typename Validate>
    [[nodiscard]] constexpr RxResult finish(uint32_t now, Validate validate) {
        expire(now);
        const bool complete = m_window.bytes != 0 && m_count == m_window.bytes;
        fault();
        if (!complete) {
            return RxResult::Incomplete;
        }
        const lib::Span<const uint8_t> train{m_storage.data(), m_count};
        return validate(train) ? RxResult::Accepted : RxResult::Rejected;
    }

private:
    lib::Array<uint8_t, Capacity> m_storage{};
    RxWindow m_window{};
    std::size_t m_count = 0;
};

template <std::size_t Capacity, uint32_t TimeoutTicks> struct DualRx {
    TrainReceiver<Capacity, TimeoutTicks> left;
    TrainReceiver<Capacity, TimeoutTicks> right;
};

} // namespace oparroy
