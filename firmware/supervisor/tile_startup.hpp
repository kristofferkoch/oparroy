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
    TileStartup(const TileStartup&) = delete;
    TileStartup& operator=(const TileStartup&) = delete;

    template <typename Bus> [[nodiscard]] StartupStatus poll(Bus& bus) {
        if (!bus.usb_authorized() || status_ == StartupStatus::Fault) {
            bus.disable_outputs();
            if (status_ != StartupStatus::Waiting) {
                status_ = StartupStatus::Fault;
            }
            return status_;
        }
        if (status_ == StartupStatus::Waiting) {
            bus.disable_outputs();
            if (!latch(bus)) {
                return stop(bus);
            }
            bus.enable_outputs();
            status_ = StartupStatus::Starting;
        }
        if (!bus.outputs_enabled()) {
            return stop(bus);
        }
        if (status_ == StartupStatus::Running) {
            return status_;
        }
        // Unsigned subtraction handles timer rollover. Never catch up late polls.
        if (next_ != 0 && bus.now_us() - last_commit_us_ < interval_us) {
            return status_;
        }
        frame_[power_bits[next_]] = true;
        if (!latch(bus)) {
            return stop(bus);
        }
        last_commit_us_ = bus.now_us();
        ++next_;
        if (next_ == power_bits.size()) {
            status_ = StartupStatus::Running;
        }
        return status_;
    }

private:
    static constexpr uint32_t interval_us = 5000;
    static constexpr lib::Array<unsigned, 8> power_bits{
        {x035_scan::tx::t0_power_on, x035_scan::tx::t1_power_on, x035_scan::tx::t2_power_on,
         x035_scan::tx::t3_power_on, x035_scan::tx::t4_power_on, x035_scan::tx::t5_power_on,
         x035_scan::tx::t6_power_on, x035_scan::tx::t7_power_on}};
    lib::Array<bool, x035_scan::clocks> frame_{};
    uint32_t last_commit_us_{};
    unsigned next_{};
    StartupStatus status_{StartupStatus::Waiting};

    template <typename Bus> [[nodiscard]] bool latch(Bus& bus) const {
        // Shift twice without pulsing COMMIT between frames. The second
        // pass reads the entire first frame, including padding and spares.
        for (bool bit : frame_) {
            static_cast<void>(bus.shift(bit));
        }
        for (bool bit : frame_) {
            if (bus.shift(bit) != bit) {
                return false;
            }
        }
        const bool enabled = status_ == StartupStatus::Starting;
        return bus.usb_authorized() && bus.outputs_enabled() == enabled && bus.commit();
    }

    template <typename Bus> StartupStatus stop(Bus& bus) {
        bus.disable_outputs();
        status_ = StartupStatus::Fault;
        return status_;
    }
};
} // namespace supervisor
