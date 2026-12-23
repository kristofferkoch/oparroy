#pragma once
#include "duplex.hpp"
#include <cstdint>
namespace x035 {
struct RegisterModel {
    static void inject(Usart& port, uint16_t flags) {
        port.statr.m_bits = flags;
    }
    static uint32_t cleared(const Dma& dma) {
        return dma.intfcr.m_bits;
    }
};
} // namespace x035
