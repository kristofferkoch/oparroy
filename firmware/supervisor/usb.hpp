#pragma once

#include "../lib/array.hpp"
#include "../lib/span.hpp"
#include "scan.hpp"

#include <cstdint>

namespace supervisor {
inline constexpr unsigned packet_size = 64;
inline constexpr unsigned message_limit = 1024;

enum class Type : uint8_t { Info = 1, Echo = 2, Scan = 3, Error = 255 };
enum class Action : uint8_t { Receive, Reply, Terminate };

// Type n occupies bit n % 8 of bitmap byte n / 8. Omit high zero bytes.
template <uint8_t... Commands> consteval auto capability_reply() {
    constexpr lib::Array<uint8_t, sizeof...(Commands)> ids{Commands...};
    constexpr auto width = [ids] {
        unsigned bytes = 0;
        for (auto id : ids) {
            if (id / 8U >= bytes) {
                bytes = id / 8U + 1;
            }
        }
        return bytes;
    }();
    lib::Array<uint8_t, 8 + width> reply{'O', 'P', 'A', 'R', 'R', 'O', 'Y', 2};
    for (auto id : ids) {
        reply[8 + (id / 8U)] |= static_cast<uint8_t>(1U << (id % 8U));
    }
    return reply;
}

inline constexpr auto capabilities =
    capability_reply<static_cast<uint8_t>(Type::Info), static_cast<uint8_t>(Type::Echo),
                     static_cast<uint8_t>(Type::Scan)>();
static_assert(capabilities.size() <= packet_size);

enum class Control : uint8_t { Stall, Discover, Restart, Bootsel };

struct Setup {
    uint8_t type;
    uint8_t request;
    uint16_t value;
    uint16_t index;
    uint16_t length;
};

[[nodiscard]] constexpr Control control(Setup setup) {
    if (setup.type != 0xc0 || setup.index != 0 || setup.length != packet_size) {
        return Control::Stall;
    }
    if (setup.request == 0 && setup.value == 0) {
        return Control::Discover;
    }
    if (setup.request == 1 && setup.value <= 1) {
        return setup.value == 0 ? Control::Restart : Control::Bootsel;
    }
    return Control::Stall;
}

// One outstanding request. The endpoint driver leaves OUT unarmed until
// the complete reply (including any terminating ZLP) has left IN.
class Exchange {
public:
    [[nodiscard]] uint8_t* data() {
        return m_bytes.data();
    }

    [[nodiscard]] unsigned size() const {
        return m_used;
    }

    void reset() {
        m_used = 0;
        m_overflow = false;
    }

    template <typename Bus>
    [[nodiscard]] Action receive(lib::Span<const uint8_t> packet, lib::Span<char> build, Bus& bus) {
        if (packet.size() > message_limit - m_used) {
            m_overflow = true;
        }
        if (!m_overflow) {
            for (auto byte : packet) {
                m_bytes[m_used++] = byte;
            }
        }
        // Drain oversized messages through the delimiter before replying.
        if (packet.size() == packet_size) {
            return Action::Receive;
        }
        if (m_overflow || m_used == 0) {
            return error();
        }
        switch (static_cast<Type>(m_bytes[0])) {
        case Type::Info:
            if (m_used != 1 || build.size() >= message_limit) {
                return error();
            }
            for (auto byte : build) {
                m_bytes[m_used++] = static_cast<uint8_t>(byte);
            }
            return Action::Reply;
        case Type::Echo:
            return Action::Reply;
        case Type::Scan:
            return scan(bus);
        case Type::Error:
            break;
        }
        return error();
    }

    [[nodiscard]] Action sent(unsigned count) {
        if (count != 0 && count % packet_size == 0) {
            return Action::Terminate;
        }
        reset();
        return Action::Receive;
    }

private:
    lib::Array<uint8_t, message_limit> m_bytes{};
    unsigned m_used{};
    bool m_overflow{};

    template <typename Bus> [[nodiscard]] Action scan(Bus& bus) {
        ScanWord pattern{};
        if (m_used != 1 + pattern.size()) {
            return error();
        }
        for (unsigned i = 0; i < pattern.size(); ++i) {
            pattern[i] = m_bytes[i + 1];
        }
        ScanCapture capture{};
        if (!disarmed_scan(bus, pattern, capture)) {
            return error();
        }
        m_used = 1;
        for (auto byte : capture.first) {
            m_bytes[m_used++] = byte;
        }
        for (auto byte : capture.second) {
            m_bytes[m_used++] = byte;
        }
        m_bytes[m_used++] = echo_matches(pattern, capture.second) ? 1 : 0;
        return Action::Reply;
    }

    [[nodiscard]] Action error() {
        m_bytes[0] = static_cast<uint8_t>(Type::Error);
        m_used = 1;
        return Action::Reply;
    }
};
} // namespace supervisor
