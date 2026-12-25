#pragma once

#include "../lib/array.hpp"
#include "duplex.hpp"
#include "register_model.hpp"

#include <cstdint>

namespace x035 {

// Apply the side effects of the driver's actual writes to host registers.
struct ModelRegisterAccess {
    template <Port Side> static void clear_dma(Dma& dma) {
        RegisterAccess::clear_dma<Side>(dma);
        apply_dma_clear(dma);
    }
    template <unsigned Index> static void clear_channel(Dma& dma) {
        RegisterAccess::clear_channel<Index>(dma);
        apply_dma_clear(dma);
    }

    static void clear_tc(Usart& usart) {
        const uint16_t before = usart.statr.read();
        RegisterAccess::clear_tc(usart);
        constexpr uint16_t write_zero_to_clear = 0x320u | 0x40u;
        const auto preserved = static_cast<uint16_t>(usart.statr.read() | ~write_zero_to_clear);
        RegisterModel::inject(usart, static_cast<uint16_t>(before & preserved));
    }
    static void discard_rx(Usart& usart) {
        RegisterAccess::discard_rx(usart);
        RegisterModel::inject(usart, static_cast<uint16_t>(usart.statr.read() & ~0x3fu));
    }

private:
    static void apply_dma_clear(Dma& dma) {
        const uint32_t groups = RegisterModel::cleared(dma) & 0x11111111u;
        dma.intfr = dma.intfr & ~(15u * groups);
    }
};

// Character-level model for normal, incrementing byte DMA. The test
// schedules arrivals, DMA grants, and the end of each stop bit separately.
// RX and TX have separate latches behind the shared DATAR address.
template <Port Side, uint16_t Count> class UsartDmaModel {
    using Map = Link<Side>;
    static constexpr uint16_t overrun = 0x08u;
    static constexpr uint16_t rx_not_empty = 0x20u;
    static constexpr uint16_t tx_complete = 0x40u;
    static constexpr uint16_t tx_empty = 0x80u;

public:
    UsartDmaModel(Dma& dma, Usart& port, Buffers<Count>& buffers)
        : m_dma(&dma), m_port(&port), m_buffers(&buffers) {
        RegisterModel::inject(*m_port, tx_empty | tx_complete);
    }

    // The event runner calls these at channel enable for variable-length
    // transfers. The hardware latches the starting count at that point.
    void observe_rx_arm() {
        m_rx_count = m_dma->channels[Map::rx].cntr;
    }
    void observe_tx_arm() {
        m_tx_count = m_dma->channels[Map::tx].cntr;
    }

    void receive(uint8_t byte) {
        if ((m_port->ctlr1 & 0x2004u) != 0x2004u) {
            return;
        }
        if ((m_port->statr.read() & rx_not_empty) != 0) {
            status(overrun, 0);
            return;
        }
        m_port->datar = byte;
        status(rx_not_empty, 0);
    }

    [[nodiscard]] bool service_rx() {
        auto& channel = m_dma->channels[Map::rx];
        if ((m_port->ctlr1 & 0x2004u) != 0x2004u || (m_port->ctlr3 & 0x40u) == 0 ||
            (m_port->statr.read() & rx_not_empty) == 0 ||
            !configured(channel, m_buffers->incoming, m_rx_count, 0x81u)) {
            return false;
        }
        m_buffers->incoming[m_rx_count - channel.cntr] = static_cast<uint8_t>(m_port->datar);
        status(0, rx_not_empty);
        advance(channel, Map::rx);
        return true;
    }

    [[nodiscard]] bool service_tx() {
        auto& channel = m_dma->channels[Map::tx];
        if ((m_port->ctlr1 & 0x2008u) != 0x2008u || (m_port->ctlr3 & 0x80u) == 0 ||
            (m_port->statr.read() & tx_empty) == 0 ||
            !configured(channel, m_buffers->outgoing, m_tx_count, 0x91u)) {
            return false;
        }
        m_tx_data = m_buffers->outgoing[m_tx_count - channel.cntr];
        status(0, tx_empty | tx_complete);
        advance(channel, Map::tx);
        return true;
    }

    [[nodiscard]] bool start_character() {
        if (m_shifting || (m_port->ctlr1 & 0x2008u) != 0x2008u ||
            (m_port->statr.read() & tx_empty) != 0) {
            return false;
        }
        m_tx_shift = m_tx_data;
        m_shifting = true;
        status(tx_empty, 0);
        return true;
    }

    [[nodiscard]] bool finish_stop_bit(uint8_t& byte) {
        if (!m_shifting || (m_port->ctlr1 & 0x2008u) != 0x2008u) {
            return false;
        }
        byte = m_tx_shift;
        m_shifting = false;
        if ((m_port->statr.read() & tx_empty) != 0) {
            status(tx_complete, 0);
        }
        return true;
    }

private:
    static bool configured(const Channel& channel, const lib::Array<volatile uint8_t, Count>& bytes,
                           uint32_t count, uint32_t mode) {
        const auto address = static_cast<uint32_t>(reinterpret_cast<uintptr_t>(bytes.data()));
        return (channel.cfgr & 0xff1u) == mode && channel.paddr == Map::base + 4u &&
               channel.maddr == address && count <= Count && channel.cntr > 0 &&
               channel.cntr <= count;
    }

    void advance(Channel& channel, unsigned index) {
        const uint32_t remaining = channel.cntr - 1u;
        channel.cntr = remaining;
        if (remaining == 0) {
            m_dma->intfr = m_dma->intfr | (3u << (4u * index));
        }
    }

    void status(uint16_t set, uint16_t clear) {
        RegisterModel::inject(*m_port,
                              static_cast<uint16_t>((m_port->statr.read() & ~clear) | set));
    }

    Dma* m_dma;
    Usart* m_port;
    Buffers<Count>* m_buffers;
    uint32_t m_rx_count = Count;
    uint32_t m_tx_count = Count;
    uint8_t m_tx_data = 0;
    uint8_t m_tx_shift = 0;
    bool m_shifting = false;
};

} // namespace x035
