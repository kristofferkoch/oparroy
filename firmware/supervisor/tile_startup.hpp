#pragma once

#include "../lib/array.hpp"
#include "x035_scan.hpp"

#include <cstdint>

namespace supervisor {

// Sole scan owner during startup. The transport samples SDI before each
// shift edge. commit() returns only after the rising latch edge, never on
// DMA enqueue. USB permission includes the configured source budget.
// GPIO22 high clears the 594 storage registers. The shift registers
// remain clockable. Keep prog_request low and debug pins high impedance
// through both guards. The bus must latch transient USB and pin faults.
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
        if (status == StartupStatus::Waiting) {
            return prepare(bus);
        }
        if (status == StartupStatus::Fault || !ready(bus)) {
            return stop(bus);
        }
        if (status == StartupStatus::Running) {
            return status;
        }
        if (phase != Phase::Power) {
            return advance_reset(bus);
        }
        // Unsigned subtraction handles timer rollover. Never catch up late polls.
        if (next != 0 && bus.now_us() - last_edge_us < interval_us) {
            return status;
        }
        frame[power_bits[next]] = true;
        if (!verify(bus) || !pulse(bus)) {
            return stop(bus);
        }
        last_edge_us = bus.now_us();
        ++next;
        if (next == power_bits.size()) {
            status = StartupStatus::Running;
        }
        return status;
    }

private:
    enum class Phase : uint8_t { Clear, Release, Power };
    Phase phase{Phase::Clear};
    static constexpr uint32_t guard_us = 10;
    static constexpr uint32_t interval_us = 5000;
    static constexpr lib::Array<unsigned, 8> power_bits{
        {x035_scan::tx::t0_power_on, x035_scan::tx::t1_power_on, x035_scan::tx::t2_power_on,
         x035_scan::tx::t3_power_on, x035_scan::tx::t4_power_on, x035_scan::tx::t5_power_on,
         x035_scan::tx::t6_power_on, x035_scan::tx::t7_power_on}};
    lib::Array<bool, x035_scan::clocks> frame{};
    uint32_t last_edge_us{};
    unsigned next{};
    StartupStatus status{StartupStatus::Waiting};

    template <typename Bus> [[nodiscard]] bool ready(const Bus& bus) const {
        return bus.usb_authorized() && bus.debug_safe() && bus.commit_high() &&
               bus.outputs_enabled() == (phase != Phase::Clear);
    }

    template <typename Bus> StartupStatus prepare(Bus& bus) {
        bus.disarm_debug();
        bus.disable_outputs();
        if (bus.outputs_enabled() || !bus.debug_safe()) {
            return stop(bus);
        }
        if (!bus.usb_authorized()) {
            return status;
        }
        bus.idle_commit();
        if (!ready(bus)) {
            return stop(bus);
        }
        last_edge_us = bus.now_us();
        status = StartupStatus::Starting;
        return status;
    }

    template <typename Bus> StartupStatus advance_reset(Bus& bus) {
        if (bus.now_us() - last_edge_us < guard_us) {
            return status;
        }
        if (phase == Phase::Clear) {
            // commit_high() reads the source. The gate holds both 165s
            // in parallel load, so SDI cannot echo the 594 preflush.
            shift_frame(bus);
            if (!ready(bus)) {
                return stop(bus);
            }
            bus.enable_outputs();
            phase = Phase::Release;
            last_edge_us = bus.now_us();
            return ready(bus) ? status : stop(bus);
        }
        // After the gated COMMIT rises under clear and the guard expires,
        // verify a fresh zero word before the first deliberate latch pulse.
        if (!verify(bus) || !pulse(bus)) {
            return stop(bus);
        }
        phase = Phase::Power;
        return status;
    }

    template <typename Bus> [[nodiscard]] bool pulse(Bus& bus) const {
        return bus.commit() && ready(bus);
    }

    // shift completes one physical rising edge synchronously. delay_us must
    // wait at least the requested interval, even across a timer tick.
    // Include the final bit so a new frame or latch cannot follow too soon.
    template <typename Bus> static bool shift(Bus& bus, bool bit) {
        const bool sample = bus.shift(bit);
        bus.delay_us(1U); // SRCLK <= 1 MHz with the 1k / 82 pF serial networks.
        return sample;
    }

    template <typename Bus> void shift_frame(Bus& bus) const {
        for (bool bit : frame) {
            static_cast<void>(shift(bus, bit));
        }
    }

    template <typename Bus> [[nodiscard]] bool verify(Bus& bus) const {
        // Shift twice without pulsing COMMIT between frames. The second
        // pass reads the entire first frame, including padding and spares.
        shift_frame(bus);
        for (bool bit : frame) {
            if (shift(bus, bit) != bit) {
                return false;
            }
        }
        return ready(bus);
    }

    template <typename Bus> StartupStatus stop(Bus& bus) {
        bus.disarm_debug();
        bus.disable_outputs();
        status = StartupStatus::Fault;
        return status;
    }
};
} // namespace supervisor
