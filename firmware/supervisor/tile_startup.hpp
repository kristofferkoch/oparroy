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
enum class StartupStatus : uint8_t { Waiting, Starting, Running, Fault, Stopping, Stopped };

using TileFrame = lib::Array<bool, x035_scan::clocks>;
inline constexpr lib::Array<unsigned, 8> power_bits{
    {x035_scan::tx::t0_power_on, x035_scan::tx::t1_power_on, x035_scan::tx::t2_power_on,
     x035_scan::tx::t3_power_on, x035_scan::tx::t4_power_on, x035_scan::tx::t5_power_on,
     x035_scan::tx::t6_power_on, x035_scan::tx::t7_power_on}};

// Only a cumulative power prefix may reach storage. The planned stop
// additionally needs KA_CUT to drain T0 before removing its supply.
[[nodiscard]] constexpr bool valid_tile_frame(const TileFrame& frame, unsigned count, bool drain) {
    if (count > power_bits.size()) {
        return false;
    }
    TileFrame expected{};
    for (unsigned i = 0; i < count; ++i) {
        expected[power_bits[i]] = true;
    }
    expected[x035_scan::tx::t0_ka_cut] = drain;
    for (unsigned i = 0; i < frame.size(); ++i) {
        if (frame[i] != expected[i]) {
            return false;
        }
    }
    return true;
}

class TileStartup {
public:
    TileStartup() = default;
    ~TileStartup() = default;
    TileStartup(TileStartup&&) = delete;
    TileStartup& operator=(TileStartup&&) = delete;
    TileStartup(const TileStartup&) = delete;
    TileStartup& operator=(const TileStartup&) = delete;

    [[nodiscard]] StartupStatus state() const {
        return status;
    }

    template <typename Bus> void revoke(Bus& bus) {
        if (status != StartupStatus::Waiting && status != StartupStatus::Stopped) {
            stop(bus);
        }
    }

    // A planned stop retains USB permission through the final verified cut.
    // Faults always take the immediate clear path instead.
    template <typename Bus> void shutdown(Bus& bus) {
        if (status != StartupStatus::Starting && status != StartupStatus::Running) {
            return;
        }
        if (!ready(bus)) {
            stop(bus);
            return;
        }
        if (next == 0) {
            finish_shutdown(bus);
            return;
        }
        bus.disarm_debug();
        bus.drain_pots();
        frame[x035_scan::tx::t0_ka_cut] = true;
        if (!latch(bus, next, true)) {
            stop(bus);
            return;
        }
        last_edge_us = bus.now_us();
        status = StartupStatus::Stopping;
    }

    template <typename Bus> [[nodiscard]] StartupStatus poll(Bus& bus) {
        if (status == StartupStatus::Stopped) {
            return status;
        }
        if (status == StartupStatus::Waiting) {
            return prepare(bus);
        }
        if (status == StartupStatus::Fault || !ready(bus)) {
            return stop(bus);
        }
        if (status == StartupStatus::Running) {
            return status;
        }
        if (status == StartupStatus::Stopping) {
            return drain(bus);
        }
        if (phase != Phase::Power) {
            return advance_reset(bus);
        }
        // Unsigned subtraction handles timer rollover. Never catch up late polls.
        if (next != 0 && bus.now_us() - last_edge_us < interval_us) {
            return status;
        }
        // Keep the last charging bank inside the startup exclusion too.
        if (next == power_bits.size()) {
            status = StartupStatus::Running;
            return status;
        }
        frame[power_bits[next]] = true;
        if (!latch(bus, next + 1, false)) {
            return stop(bus);
        }
        last_edge_us = bus.now_us();
        ++next;
        return status;
    }

private:
    enum class Phase : uint8_t { Clear, Release, Power };
    Phase phase{Phase::Clear};
    static constexpr uint32_t guard_us = 10;
    static constexpr uint32_t interval_us = 5000;
    TileFrame frame{};
    uint32_t last_edge_us{};
    unsigned next{};
    StartupStatus status{StartupStatus::Waiting};

    template <typename Bus> StartupStatus finish_shutdown(Bus& bus) {
        bus.disarm_debug();
        bus.disable_outputs();
        status = bus.outputs_enabled() || !bus.debug_safe() || !bus.usb_authorized()
                     ? StartupStatus::Fault
                     : StartupStatus::Stopped;
        return status;
    }

    template <typename Bus> StartupStatus drain(Bus& bus) {
        // docs/x035-switch.md#pot-override and docs/x035-usb.md#watchdog-discharge.
        if (bus.now_us() - last_edge_us < 6001U) {
            return status;
        }
        for (auto bit : power_bits) {
            frame[bit] = false;
        }
        if (!latch(bus, 0, true)) {
            return stop(bus);
        }
        return finish_shutdown(bus);
    }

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
        if (!latch(bus, 0, false)) {
            return stop(bus);
        }
        phase = Phase::Power;
        return status;
    }

    template <typename Bus>
    [[nodiscard]] bool latch(Bus& bus, unsigned count, bool draining) const {
        return valid_tile_frame(frame, count, draining) && verify(bus) && bus.commit() &&
               ready(bus);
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
