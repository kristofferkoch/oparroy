#pragma once

#include "../lib/array.hpp"
#include "../protocol/dual_rx.hpp"

#include <cstddef>
#include <cstdint>

namespace x035::ac {

inline constexpr uint8_t filler = 0x55u;
inline constexpr uint8_t sync = 0xe8u;
inline constexpr unsigned training_characters = 8;
inline constexpr unsigned mark_bits = 8; // Additional high bits after the last stop.

struct Symbols {
    lib::Array<uint8_t, 2> bytes{};
    uint8_t count = 0;
};

// Pack payload bytes from most to least significant bit. The UART
// still transmits each encoded character LSB first.
class Encoder {
public:
    [[nodiscard]] Symbols push(uint8_t byte);
    [[nodiscard]] Symbols finish();

private:
    uint8_t m_pending = 0;
    unsigned m_bits = 0;
};

enum class SyncBoundary : uint8_t { AfterMark, Aligned };

namespace detail {
    inline constexpr uint8_t invalid_symbol = 0xffu;
    [[nodiscard]] uint8_t decode_symbol(uint8_t symbol);

    [[nodiscard]] constexpr unsigned low_mask(unsigned bits) {
        return (1u << bits) - 1u;
    }
} // namespace detail

template <std::size_t Capacity, uint32_t TimeoutTicks> class Receiver {
    enum class Phase : uint8_t { Idle, AfterMark, Aligned, Payload, Complete };

public:
    // The scheduler supplies the raw byte count and launch time. When
    // reacquiring, it must flush stale DMA entries and observe the mark
    // before arming. Aligned windows may have filler ahead of sync.
    void arm(oparroy::RxWindow window, SyncBoundary boundary) {
        fault();
        if (window.bytes == 0 || window.bytes > Capacity) {
            return;
        }
        m_train.start(window);
        m_remaining = window.bytes;
        m_phase = boundary == SyncBoundary::AfterMark ? Phase::AfterMark : Phase::Aligned;
    }

    // Also used for UART errors, break and loss of DMA progress.
    void fault() {
        m_train.fault();
        m_remaining = 0;
        m_phase = Phase::Idle;
        m_pending = 0;
        m_bits = 0;
    }

    void receive(oparroy::RxByte byte) {
        switch (m_phase) {
        case Phase::Idle:
            return;
        case Phase::AfterMark:
        case Phase::Aligned:
            if (byte.value == sync) {
                m_phase = Phase::Payload;
            } else if (m_phase != Phase::Aligned || byte.value != filler) {
                fault();
            }
            return;
        case Phase::Payload:
            receive_data(byte);
            return;
        case Phase::Complete:
            if (byte.value != filler) {
                fault();
            }
            return;
        }
    }

    // Call after accounting for all characters and UART errors in the
    // window. The validator owns identity, freshness and integrity checks.
    template <typename Validate>
    [[nodiscard]] oparroy::RxResult finish(uint32_t now, Validate validate) {
        if (m_phase != Phase::Complete) {
            fault();
        }
        m_phase = Phase::Idle;
        return m_train.finish(now, validate);
    }

private:
    void receive_data(oparroy::RxByte byte) {
        const uint8_t value = detail::decode_symbol(byte.value);
        if (value == detail::invalid_symbol) {
            fault();
            return;
        }
        const unsigned pending = (static_cast<unsigned>(m_pending) << 6u) | value;
        m_bits += 6;
        if (m_bits < 8) {
            m_pending = static_cast<uint8_t>(pending);
            return;
        }
        m_bits -= 8;
        m_pending = static_cast<uint8_t>(pending & detail::low_mask(m_bits));
        m_train.receive({byte.tick, static_cast<uint8_t>(pending >> m_bits)});
        --m_remaining;
        if (m_remaining == 0) {
            if (m_pending != 0) {
                fault();
                return;
            }
            m_phase = Phase::Complete;
        }
    }

    oparroy::TrainReceiver<Capacity, TimeoutTicks> m_train;
    std::size_t m_remaining = 0;
    Phase m_phase = Phase::Idle;
    uint8_t m_pending = 0;
    unsigned m_bits = 0;
};

} // namespace x035::ac
