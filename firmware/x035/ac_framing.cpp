#include "ac_framing.hpp"

#include "../lib/array.hpp"
#include "../lib/range.hpp"

#include <bit>
#include <cstddef>
#include <cstdint>

namespace x035::ac {
namespace {

    // Assign six-bit values in ascending order of the usable wire bytes.
    constexpr auto data_symbols = [] {
        lib::Array<uint8_t, 64> symbols{};
        std::size_t index = 0;
        for (const unsigned byte : lib::irange(256u)) {
            if (std::popcount(byte) == 4 && byte != 0x0fu && byte != 0xf0u && byte != filler &&
                byte != sync && byte != 0x33u && byte != 0xccu) {
                symbols[index] = static_cast<uint8_t>(byte);
                ++index;
            }
        }
        return symbols;
    }();

    constexpr auto data_values = [] {
        lib::Array<uint8_t, 256> values{};
        for (auto index : lib::irange(values.size())) {
            values[index] = detail::invalid_symbol;
        }
        for (auto index : lib::irange(data_symbols.size())) {
            values[data_symbols[index]] = static_cast<uint8_t>(index);
        }
        return values;
    }();

} // namespace

uint8_t detail::decode_symbol(uint8_t symbol) {
    return data_values[symbol];
}

Symbols Encoder::push(uint8_t byte) {
    const unsigned pending = (static_cast<unsigned>(m_pending) << 8u) | byte;
    m_bits += 8;
    Symbols output{};
    // There can be at most 13 bits pending when a byte arrives.
    while (m_bits >= 6) {
        m_bits -= 6;
        output.bytes[output.count] = data_symbols[(pending >> m_bits) & 0x3fu];
        ++output.count;
    }
    m_pending = static_cast<uint8_t>(pending & detail::low_mask(m_bits));
    return output;
}

Symbols Encoder::finish() {
    if (m_bits == 0) {
        return {};
    }
    const auto symbol = data_symbols[static_cast<unsigned>(m_pending) << (6u - m_bits)];
    m_pending = 0;
    m_bits = 0;
    return {.bytes = {{symbol, 0}}, .count = 1};
}

} // namespace x035::ac
