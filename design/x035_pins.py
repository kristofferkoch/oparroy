"""Two-port G8R6 experiment. Keep the V003 production candidate separate."""

from oparroy.dsl import Chip, Pad, PinMap

# Port name, package pad and purpose. The MCU capture wires each reservation.
RESERVED = (
    ("sdi_clock", "PC19", "SDI clock"),
    ("sdi_data", "PC18", "SDI data"),
    ("boot", "PC17", "BOOT strap"),
    ("reset", "PC3", "Reset"),
)


def _gpio(pin: int, name: str, **channels: int | None) -> Pad:
    return Pad(name, pin, name[1], int(name[2:]), channels)


# datasheets/CH32X035/notes/ports.md#g8r6-package-and-payload
# Default routes used by this experiment only. Each USART direction
# carries its fixed DMA1 request from the WCH USART_DMA example.
G8R6 = Chip(
    "CH32X035G8R6",
    (
        _gpio(1, "PC19"),
        _gpio(2, "PC16"),
        _gpio(2, "PC11"),
        _gpio(3, "PC17"),
        _gpio(3, "PC10"),
        _gpio(4, "PA12"),
        _gpio(4, "PC14"),
        _gpio(5, "PA13"),
        _gpio(5, "PC15"),
        Pad("VDD", 6, None, None),
        Pad("GND", 7, None, None),
        _gpio(8, "PC3"),
        _gpio(9, "PA0"),
        _gpio(10, "PA1", adc=1),
        _gpio(11, "PA2", usart2_tx=None, dma=7),
        _gpio(12, "PA3", usart2_rx=None, dma=6, tim2_ch=4),
        _gpio(13, "PA6"),
        _gpio(14, "PB0"),
        _gpio(15, "PA4"),
        _gpio(16, "PA5"),
        _gpio(17, "PA7"),
        _gpio(18, "PB3", usart3_tx=None, dma=2),
        _gpio(19, "PB4", usart3_rx=None, dma=3),
        _gpio(20, "PB1"),
        _gpio(20, "PB5"),
        _gpio(21, "PB6"),
        _gpio(22, "PB7"),
        _gpio(23, "PB8"),
        _gpio(24, "PB9", tim1_ch=1),
        _gpio(25, "PB10", usart1_tx=None),
        _gpio(26, "PB11"),
        _gpio(27, "PB12"),
        _gpio(28, "PC18"),
    ),
    {"A": 0x40010800, "B": 0x40010C00, "C": 0x40011000},
)


def capture() -> PinMap:
    """Allocate link, diagnostic and demonstrator functions together."""
    gpio = PinMap(G8R6)
    for _, pad, reason in RESERVED:
        gpio.reserve(pad, reason=reason)
    gpio.request(
        "rx_a",
        uses=("usart2_rx", "dma", "tim2_ch"),
        doc="Train with TIM2 CH4 first, then switch to USART2 RX.",
    )
    gpio.request("tx_b", uses=("usart2_tx", "dma"))
    gpio.request("rx_b", uses=("usart3_rx", "dma"))
    gpio.request("tx_a", uses=("usart3_tx", "dma"))
    gpio.request("debug_tx", uses=("usart1_tx",))
    gpio.request("led_working")
    gpio.request("led_segments")
    gpio.request("pot", uses=("adc",))
    gpio.request("buzzer", uses=("tim1_ch",))
    gpio.request("button_a")
    gpio.request("button_b")
    gpio.bind(
        rx_a="PA3",
        tx_b="PA2",
        rx_b="PB4",
        tx_a="PB3",
        debug_tx="PB10",
        led_working="PA4",
        led_segments="PA5",
        pot="PA1",
        buzzer="PB9",
        button_a="PA6",
        button_b="PA7",
    )
    return gpio
