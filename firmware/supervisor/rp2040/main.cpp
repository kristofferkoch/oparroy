#include "../pins.hpp"
#include "../usb.hpp"
#include "../x035_program.hpp"

#include "hardware/gpio.h"
#include "hardware/watchdog.h"
#include "pico/bootrom.h"
#include "pico/time.h"
#include "pico/unique_id.h"
#include "tusb.h"

#include "device/usbd_pvt.h"

namespace {
constexpr uint8_t out = 0x01;
constexpr uint8_t in = 0x81;
constexpr uint16_t config_size = TUD_CONFIG_DESC_LEN + TUD_VENDOR_DESC_LEN;
constexpr lib::Array<uint8_t, config_size> config{
    TUD_CONFIG_DESCRIPTOR(1, 1, 0, config_size, 0, 100),
    TUD_VENDOR_DESCRIPTOR(0, 0, out, in, supervisor::packet_size)};
// Shared, non-unique ID for in-house tests only. Never manufacture,
// redistribute or sell devices with it. https://pid.codes/1209/0001/
constexpr tusb_desc_device_t device{sizeof(tusb_desc_device_t),
                                    TUSB_DESC_DEVICE,
                                    0x0200,
                                    0,
                                    0,
                                    0,
                                    CFG_TUD_ENDPOINT0_SIZE,
                                    0x1209,
                                    0x0001,
                                    0x0100,
                                    0,
                                    2,
                                    1,
                                    1};

supervisor::Exchange exchange;
lib::Array<uint8_t, supervisor::packet_size> packet{};

void disarm() {
    // External pull-ups release OE, idle COMMIT and deselect the ADC.
    // Only an explicit diagnostic may take SRCLK and SDO.
    gpio_init(x035_program::request);
    gpio_put(x035_program::request, false);
    gpio_set_dir(x035_program::request, GPIO_OUT);
    for (unsigned pin = 0; pin <= pins::oe_n.bit; ++pin) {
        if (pin != x035_program::request) {
            gpio_init(pin);
            if (pin != pins::dbg_rx.bit) {
                gpio_disable_pulls(pin);
            }
        }
    }
}

struct ScanPins {
    static bool safe() {
        return !gpio_get_dir(pins::oe_n.bit) && gpio_get(pins::oe_n.bit) &&
               gpio_get(pins::commit.bit) && !gpio_get(x035_program::request) &&
               !gpio_get_dir(x035_program::clock) && !gpio_get_dir(x035_program::data);
    }

    static void acquire() {
        gpio_set_slew_rate(pins::srclk.bit, GPIO_SLEW_RATE_SLOW);
        gpio_set_slew_rate(pins::sdo.bit, GPIO_SLEW_RATE_SLOW);
        gpio_put(pins::srclk.bit, false);
        gpio_put(pins::sdo.bit, false);
        gpio_set_dir(pins::sdo.bit, GPIO_OUT);
        gpio_set_dir(pins::srclk.bit, GPIO_OUT);
    }

    static void data(bool level) {
        gpio_put(pins::sdo.bit, level);
    }
    static bool sample() {
        return gpio_get(pins::sdi.bit);
    }
    static void clock(bool level) {
        gpio_put(pins::srclk.bit, level);
    }
    static void wait_half_period() {
        // Allow one tick for the unknown phase of the microsecond timer.
        busy_wait_us_32(2);
    }
    static void release() {
        gpio_set_dir(pins::srclk.bit, GPIO_IN);
        gpio_set_dir(pins::sdo.bit, GPIO_IN);
    }
};

bool receive() {
    return usbd_edpt_xfer(0, out, packet.data(), packet.size());
}

uint16_t open_interface(uint8_t port, const tusb_desc_interface_t* desc, uint16_t length) {
    if (length < TUD_VENDOR_DESC_LEN || desc->bInterfaceClass != TUSB_CLASS_VENDOR_SPECIFIC) {
        return 0;
    }
    uint8_t rx{}, tx{};
    if (!usbd_open_edpt_pair(port, reinterpret_cast<const uint8_t*>(desc + 1), 2, TUSB_XFER_BULK,
                             &rx, &tx) ||
        rx != out || tx != in || !receive()) {
        return 0;
    }
    return TUD_VENDOR_DESC_LEN;
}

// Use TinyUSB's application class API so FIFO occupancy never decides
// the end of a message. A full final IN transfer needs its own ZLP.
bool complete(uint8_t port, uint8_t endpoint, xfer_result_t result, uint32_t count) {
    if (result != XFER_RESULT_SUCCESS) {
        return false; // Leave bulk stopped until reset. EP0 stays available.
    }
    ScanPins scan;
    const auto action = endpoint == out ? exchange.receive({packet.data(), count},
                                                           {BUILD_ID, sizeof(BUILD_ID) - 1}, scan)
                                        : exchange.sent(count);
    switch (action) {
    case supervisor::Action::Receive:
        return receive();
    case supervisor::Action::Reply:
        return usbd_edpt_xfer(port, in, exchange.data(), exchange.size());
    case supervisor::Action::Terminate:
        return usbd_edpt_xfer(port, in, nullptr, 0);
    }
    return false;
}
} // namespace

extern "C" const usbd_class_driver_t* usbd_app_driver_get_cb(uint8_t* count) {
    static constexpr usbd_class_driver_t driver{
        .name = "supervisor",
        .init = [] {},
        .deinit = nullptr,
        .reset = [](uint8_t) { exchange.reset(); },
        .open = open_interface,
        .control_xfer_cb = [](uint8_t, uint8_t, const tusb_control_request_t*) { return false; },
        .xfer_cb = complete,
        .sof = nullptr};
    *count = 1;
    return &driver;
}

extern "C" bool tud_vendor_control_xfer_cb(uint8_t port, uint8_t stage,
                                           const tusb_control_request_t* request) {
    using supervisor::Control;
    const auto command = supervisor::control({.type = request->bmRequestType,
                                              .request = request->bRequest,
                                              .value = request->wValue,
                                              .index = request->wIndex,
                                              .length = request->wLength});
    if (command == Control::Stall) {
        return false;
    }
    if (stage == CONTROL_STAGE_SETUP) {
        // TinyUSB keeps this buffer through the control transfer.
        static auto reply = supervisor::capabilities;
        return tud_control_xfer(port, request, reply.data(), reply.size());
    }
    if (stage == CONTROL_STAGE_ACK && command != Control::Discover) {
        disarm();
        if (command == Control::Bootsel) {
            reset_usb_boot(0, 0);
        }
        watchdog_reboot(0, 0, 1);
        while (true) {}
    }
    return true;
}

extern "C" const uint8_t* tud_descriptor_device_cb() {
    return reinterpret_cast<const uint8_t*>(&device);
}

extern "C" const uint8_t* tud_descriptor_configuration_cb(uint8_t) {
    return config.data();
}

extern "C" const uint16_t* tud_descriptor_string_cb(uint8_t index, uint16_t) {
    static constexpr lib::Array<uint16_t, 2> language{0x0304, 0x0409};
    static lib::Array<uint16_t, 17> serial{};
    if (index == 0) {
        return language.data();
    }
    if (index == 2) {
        static constexpr auto product = [] {
            constexpr char name[] = "oparroy supervisor";
            lib::Array<uint16_t, sizeof(name)> descriptor{};
            descriptor[0] = (TUSB_DESC_STRING << 8) | (2 * descriptor.size());
            for (unsigned i = 1; i < descriptor.size(); ++i) {
                descriptor[i] = name[i - 1];
            }
            return descriptor;
        }();
        return product.data();
    }
    if (index != 1) {
        return nullptr;
    }
    lib::Array<char, 17> id{};
    pico_get_unique_board_id_string(id.data(), id.size());
    serial[0] = 0x0322;
    for (unsigned i = 1; i < serial.size(); ++i) {
        serial[i] = id[i - 1];
    }
    return serial.data();
}

int main() {
    disarm();
    if (!tud_init(0)) {
        return 1;
    }
    while (true) {
        tud_task();
    }
}
