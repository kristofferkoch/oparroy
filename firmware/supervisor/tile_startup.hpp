#pragma once

#include "../lib/array.hpp"
#include "x035_scan.hpp"

#include <cstdint>

namespace supervisor {

// Sole scan owner during startup. The transport samples SDI before each
// shift edge. commit() returns only after the rising latch edge, never on
// DMA enqueue. USB permission includes the configured source budget.
enum class StartupStatus : uint8_t { Waiting, Starting, Running, Fault };

class TileStartup {
public:
    TileStartup() = default;
    ~TileStartup() = default;
    TileStartup(TileStartup&&) = delete;
    TileStartup& operator=(TileStartup&&) = delete;
    TileStartup(const TileStartup&) = delete;
    TileStartup& operator=(const TileStartup&) = delete;

    template <typename Bus> [[nodiscard]] StartupStatus poll(Bus& bus) {
        if (!bus.usb_authorized() || status == StartupStatus::Fault) {
            bus.disable_outputs();
            if (status != StartupStatus::Waiting) {
                status = StartupStatus::Fault;
            }
            return status;
        }
        if (status == StartupStatus::Waiting) {
            bus.disable_outputs();
            if (!latch(bus)) {
                return stop(bus);
            }
            bus.enable_outputs();
            status = StartupStatus::Starting;
        }
        if (!bus.outputs_enabled()) {
            return stop(bus);
        }
        if (status == StartupStatus::Running) {
            return status;
        }
        // Unsigned subtraction handles timer rollover. Never catch up late polls.
        if (next != 0 && bus.now_us() - last_commit_us < interval_us) {
            return status;
        }
        frame[power_bits[next]] = true;
        if (!latch(bus)) {
            return stop(bus);
        }
        last_commit_us = bus.now_us();
        ++next;
        if (next == power_bits.size()) {
            status = StartupStatus::Running;
        }
        return status;
    }

private:
    static constexpr uint32_t interval_us = 5000;
    static constexpr lib::Array<unsigned, 8> power_bits{
        {x035_scan::tx::t0_power_on, x035_scan::tx::t1_power_on, x035_scan::tx::t2_power_on,
         x035_scan::tx::t3_power_on, x035_scan::tx::t4_power_on, x035_scan::tx::t5_power_on,
         x035_scan::tx::t6_power_on, x035_scan::tx::t7_power_on}};
    lib::Array<bool, x035_scan::clocks> frame{};
    uint32_t last_commit_us{};
    unsigned next{};
    StartupStatus status{StartupStatus::Waiting};

    template <typename Bus> [[nodiscard]] bool latch(Bus& bus) const {
        // Shift twice without pulsing COMMIT between frames. The second
        // pass reads the entire first frame, including padding and spares.
        for (bool bit : frame) {
            static_cast<void>(bus.shift(bit));
        }
        for (bool bit : frame) {
            if (bus.shift(bit) != bit) {
                return false;
            }
        }
        const bool enabled = status == StartupStatus::Starting;
        return bus.usb_authorized() && bus.outputs_enabled() == enabled && bus.commit();
    }

    template <typename Bus> StartupStatus stop(Bus& bus) {
        bus.disable_outputs();
        status = StartupStatus::Fault;
        return status;
    }
};
} // namespace supervisor
