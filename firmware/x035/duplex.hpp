#pragma once

// One transfer per Trial. See datasheets/CH32X035/notes/usart.md
// and datasheets/CH32X035/notes/dma.md. The board owns pin mux, clocks,
// peripheral resets, exclusive channel allocation and the stop deadline.
#include "../lib/array.hpp"
#include "../lib/range.hpp"

#include <cstddef>
#include <cstdint>

namespace x035 {

// W0C status and W1C DMA groups must never use read-modify-write.
// RegisterModel supplies the device side of the cells in host tests.
class Status {
public:
    [[nodiscard]] uint16_t read() const {
        return m_bits;
    }
    void clear_tc() {
        m_bits = 0x320u;
    } // Preserve RXNE/LBD/CTS.
    Status() = default;
    Status(const Status&) = delete;
    Status(Status&&) = delete;
    Status& operator=(const Status&) = delete;
    Status& operator=(Status&&) = delete;
    ~Status() = default;

private:
    friend struct RegisterModel;
    volatile uint16_t m_bits;
};

enum class Port : uint8_t { Left, Right };
template <Port Side> struct Link;
class Clear {
public:
    template <Port Side> void pair() {
        m_bits = Link<Side>::groups;
    }
    template <unsigned Index> void channel() {
        static_assert(Index < 8);
        m_bits = 1u << (4u * Index);
    }
    Clear() = default;
    Clear(const Clear&) = delete;
    Clear(Clear&&) = delete;
    Clear& operator=(const Clear&) = delete;
    Clear& operator=(Clear&&) = delete;
    ~Clear() = default;

private:
    friend struct RegisterModel;
    volatile uint32_t m_bits;
};

struct Usart {
    Status statr;
    uint16_t reserved0;
    volatile uint16_t datar;
    uint16_t reserved1;
    volatile uint16_t brr;
    uint16_t reserved2;
    volatile uint16_t ctlr1;
    uint16_t reserved3;
    volatile uint16_t ctlr2;
    uint16_t reserved4;
    volatile uint16_t ctlr3;
};
static_assert(offsetof(Usart, datar) == 4 && offsetof(Usart, brr) == 8);
static_assert(offsetof(Usart, ctlr1) == 12 && offsetof(Usart, ctlr2) == 16 &&
              offsetof(Usart, ctlr3) == 20);

struct Channel {
    volatile uint32_t cfgr;
    volatile uint32_t cntr;
    volatile uint32_t paddr;
    volatile uint32_t maddr;
    uint32_t reserved;
};
struct Dma {
    volatile uint32_t intfr;
    Clear intfcr;
    lib::Array<Channel, 8> channels;
};
static_assert(offsetof(Dma, intfcr) == 4 && offsetof(Dma, channels) == 8);
static_assert(sizeof(Channel) == 20 && offsetof(Channel, cntr) == 4 &&
              offsetof(Channel, paddr) == 8 && offsetof(Channel, maddr) == 12);

template <Port Side> struct Link {
    static constexpr uint32_t base = Side == Port::Left ? 0x40004400u : 0x40004800u;
    // Zero-based slots for DMA1 channels 6/7 and 3/2 (RX/TX).
    static constexpr unsigned rx = Side == Port::Left ? 5u : 2u;
    static constexpr unsigned tx = Side == Port::Left ? 6u : 1u;
    static constexpr uint32_t groups = (1u << (4u * rx)) | (1u << (4u * tx));

    // Both TCIFs, neither TEIF, TC on the wire and no unread excess
    // byte or USART error. Ignore the other six channels.
    [[nodiscard]] static constexpr bool complete(uint32_t flags, uint16_t status) {
        return (flags & (10u * groups)) == 2u * groups && (status & 0x6fu) == 0x40u;
    }
};

struct RegisterAccess {
    template <Port Side> static void clear_dma(Dma& dma) {
        dma.intfcr.pair<Side>();
    }
    static void clear_tc(Usart& usart) {
        usart.statr.clear_tc();
    }
    template <unsigned Index> static void clear_channel(Dma& dma) {
        dma.intfcr.channel<Index>();
    }
    // Quiesce RX DMA before this status-then-data sequence.
    static void discard_rx(Usart& usart) {
        if ((usart.statr.read() & 0x3fu) != 0) {
            [[maybe_unused]] const uint16_t discarded = usart.datar;
        }
    }
};

template <Port Side, uint16_t Capacity>
void configure_byte_dma(Channel& channel, lib::Array<volatile uint8_t, Capacity>& bytes,
                        uint16_t count) {
    channel.cntr = count;
    channel.paddr = Link<Side>::base + 4u;
    // The target has 32-bit pointers. The host compares tokens only.
    channel.maddr = static_cast<uint32_t>(reinterpret_cast<uintptr_t>(bytes.data()));
}

// Separate storage per port. Keep it in SRAM and leave it untouched
// between arm and finish. Volatile bytes also serve a host DMA model.
template <uint16_t Count> struct Buffers {
    lib::Array<volatile uint8_t, Count> incoming{};
    lib::Array<volatile uint8_t, Count> outgoing{};
};

template <Port Side, uint16_t Count, typename Access = RegisterAccess> class Trial {
    using Map = Link<Side>;
    enum class Phase : uint8_t { Fresh, Armed, Sending, Closed };

public:
    Trial(Dma& dma, Usart& usart, Buffers<Count>& data)
        : m_dma(dma), m_usart(usart), m_rx(dma.channels[Map::rx]), m_tx(dma.channels[Map::tx]),
          m_data(data) {}
    Trial(const Trial&) = delete;
    Trial(Trial&&) = delete;
    Trial& operator=(const Trial&) = delete;
    Trial& operator=(Trial&&) = delete;
    ~Trial() {
        if (m_phase == Phase::Armed || m_phase == Phase::Sending) {
            stop_dma();
            m_usart.ctlr1 = 0;
        }
    }

    // Arm both peers before releasing either transmitter.
    [[nodiscard]] bool arm(uint16_t ticks_per_bit) {
        if (m_phase != Phase::Fresh || ticks_per_bit < 16u || m_usart.ctlr1 != 0 ||
            m_usart.ctlr3 != 0 || (m_rx.cfgr & 1u) != 0 || (m_tx.cfgr & 1u) != 0 ||
            (m_usart.statr.read() & 0x2fu) != 0) {
            return false;
        }
        Access::template clear_dma<Side>(m_dma);
        m_usart.brr = ticks_per_bit;
        m_usart.ctlr2 = 0;
        configure_byte_dma<Side, Count>(m_rx, m_data.incoming, Count);
        configure_byte_dma<Side, Count>(m_tx, m_data.outgoing, Count);
        m_rx.cfgr = 0x2080u;
        m_tx.cfgr = 0x0090u;
        m_rx.cfgr = 0x2081u;     // High priority, MINC, byte P->M, EN.
        m_tx.cfgr = 0x0091u;     // Low priority, MINC, byte M->P, EN.
        m_usart.ctlr1 = 0x200cu; // UE, TE, RE, 8N1.
        m_usart.ctlr3 = 0x40u;   // DMAR.
        m_phase = Phase::Armed;
        return true;
    }

    [[nodiscard]] bool launch() {
        if (m_phase != Phase::Armed) {
            return false;
        }
        Access::clear_tc(m_usart);
        m_usart.ctlr3 = 0xc0u; // DMAR and DMAT.
        m_phase = Phase::Sending;
        return true;
    }

    // Poll without shutting down either direction. DMA can finish while
    // the last TX character is still on the wire.
    [[nodiscard]] bool transfer_complete() const {
        return m_phase == Phase::Sending && m_rx.cntr == 0 && m_tx.cntr == 0 &&
               (m_usart.statr.read() & 0x40u) != 0;
    }

    // Call at the quiet boundary or to abort at the deadline. A clean
    // port can start another Trial. The board must recover a faulted port.
    [[nodiscard]] bool finish(const lib::Array<uint8_t, Count>& expected) {
        if (m_phase != Phase::Sending) {
            return false;
        }
        stop_dma();
        const uint32_t flags = m_dma.intfr;
        const uint16_t status = m_usart.statr.read();
        m_usart.ctlr1 = 0;
        m_phase = Phase::Closed;
        if (!Map::complete(flags, status) || m_rx.cntr != 0 || m_tx.cntr != 0) {
            return false;
        }
        for (auto i : lib::irange(expected.size())) {
            if (m_data.incoming[i] != expected[i]) {
                return false;
            }
        }
        return true;
    }

private:
    void stop_dma() {
        m_usart.ctlr3 = 0;
        m_rx.cfgr = 0;
        m_tx.cfgr = 0;
    }

    Dma& m_dma;
    Usart& m_usart;
    Channel& m_rx;
    Channel& m_tx;
    Buffers<Count>& m_data;
    Phase m_phase = Phase::Fresh;
};

// Only the board binds physical addresses. Keep the host model on
// ordinary storage with the same volatile register members.
template <Port Side, uint16_t Count>
[[nodiscard]] Trial<Side, Count> on_chip(Buffers<Count>& data) {
    // NOLINTNEXTLINE(performance-no-int-to-ptr) — DMA1 register block
    auto& dma = *reinterpret_cast<Dma*>(0x40020000u);
    // NOLINTNEXTLINE(performance-no-int-to-ptr) — USART2/3 register block
    auto& port = *reinterpret_cast<Usart*>(Link<Side>::base);
    return {dma, port, data};
}
} // namespace x035
