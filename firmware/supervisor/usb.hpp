#pragma once

#include "../lib/array.hpp"
#include "../lib/span.hpp"

#include <cstdint>

namespace supervisor {
inline constexpr unsigned packet_size = 64;
inline constexpr unsigned message_limit = 1024;

enum class Type : uint8_t { Info = 1, Echo = 2, Error = 255 };
enum class Action : uint8_t { Receive, Reply, Terminate };

[[nodiscard]] constexpr bool valid_reset(uint8_t type, uint8_t request, uint16_t value,
                                         uint16_t index, uint16_t length) {
    return type == 0x40 && request == 1 && value <= 1 && index == 0 && length == 0;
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

    [[nodiscard]] Action receive(lib::Span<uint8_t> packet, lib::Span<char> build) {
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

    [[nodiscard]] Action error() {
        m_bytes[0] = static_cast<uint8_t>(Type::Error);
        m_used = 1;
        return Action::Reply;
    }
};
} // namespace supervisor
