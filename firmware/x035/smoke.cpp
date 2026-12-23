#include <cstdint>

// A probe reads the status word after reset. Keep both RAM checks visible
// even when the compiler knows the C++ initializers.
extern "C" [[noreturn]] void x035_smoke() {
    static constinit volatile std::uint32_t seed = 0x13579BDFU;
    static constinit volatile std::uint32_t status = 0;
    const bool ready = (seed == 0x13579BDFU) && (status == 0);
    seed = 0; // A second reset must reload the seed from flash.
    status = ready ? 0x600D0350U : 0xBAD00350U;
    // Stay here until reset so the probe can inspect RAM.
    for (;;) {
        asm volatile("nop");
    }
}
