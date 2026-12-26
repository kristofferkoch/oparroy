"""Order candidates specific to the protected board. Confirm stock before release."""

from design import x035_ac_parts
from oparroy.dsl import Circuit, PartRecord

_R4 = "Resistor_SMD:R_0402_1005Metric"
_R6 = "Resistor_SMD:R_0603_1608Metric"
_TSSOP = "Package_SO:TSSOP-14_4.4x5mm_P0.65mm"
_LED = "LED_SMD:LED_0603_1608Metric"


def _part(symbol: str, footprint: str, value: str, code: str, mpn: str) -> PartRecord:
    return PartRecord(
        name=mpn,
        kind=symbol.rsplit(":", maxsplit=1)[-1],
        symbol=symbol,
        footprint=footprint,
        value=value,
        lcsc=code,
    )


# Each code can be checked at https://www.lcsc.com/product-detail/<code>.html.
# Keep 0.1% divider parts and C0G timing parts out of generic value bins.
_SITES = {
    "Rov": _part("Device:R", _R6, "34k8", "C4135533", "ERJ-PB3B3482V"),
    "RovLo": _part("Device:R", _R6, "10k", "C2076118", "CPF0603B10KE"),
    "Rlimit": _part("Device:R", _R6, "6k65", "C4268585", "ERA-3VRB6651V"),
    "Ztime": _part(
        "Device:C", "Capacitor_SMD:C_0603_1608Metric", "1n", "C1636", "0603CG102J500NT"
    ),
    "Xinhibit": _part(
        "74xx:SN74HCS14", _TSSOP, "SN74HCS14", "C2866133", "SN74HCS14PWR"
    ),
    "Zguard": _part("74xx:SN74HCS08", _TSSOP, "SN74HCS08", "C2868022", "SN74HCS08PWR"),
    "Uin": _part(
        "Power_Management:TPS259470LRPWR",
        "Oparroy:TI_RPW0010A",
        "TPS259470LRPWR",
        "C3662793",
        "TPS259470LRPWR",
    ),
    "Dpower": _part("Device:LED", _LED, "KT-0603G", "C12624", "KT-0603G"),
    "Dfault": _part("Device:LED", _LED, "KT-0603R", "C2286", "KT-0603R"),
}
_COMMON = (
    _part(
        "74xx:74HC165",
        "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        "SN74HCS165DR",
        "C2864745",
        "SN74HCS165DR",
    ),
    _part("Device:R", _R4, "10k", "C25744", "0402WGF1002TCE"),
    _part("Device:R", _R4, "47", "C25118", "0402WGF470JTCE"),
    _part("Device:R", _R4, "100", "C25076", "0402WGF1000TCE"),
    _part("Device:R", _R4, "150", "C25082", "0402WGF1500TCE"),
    _part("Device:R", _R4, "220", "C25091", "0402WGF2200TCE"),
    _part("Device:R", _R4, "330", "C25104", "0402WGF3300TCE"),
    _part("Device:R", _R4, "1k", "C11702", "0402WGF1001TCE"),
    _part("Device:R", _R6, "100", "C22775", "0603WAF1000T5E"),
    _part("Device:R", _R6, "180k", "C22827", "0603WAF1803T5E"),
    _part("Device:R", _R6, "360k", "C23146", "0603WAF3603T5E"),
    _part("Device:R", _R6, "390k", "C23150", "0603WAF3903T5E"),
    _part("Device:R", _R6, "1M", "C22935", "0603WAF1004T5E"),
    _part(
        "Device:C",
        "Capacitor_SMD:C_0402_1005Metric",
        "82p",
        "C45501",
        "0402CG820J500NT",
    ),
    _part(
        "Device:C",
        "Capacitor_SMD:C_0402_1005Metric",
        "100n",
        "C610207",
        "V104K0402X7R160NBT",
    ),
    _part(
        "74xx:SN74HC594",
        "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        "74HC594",
        "C91727",
        "SN74HC594DR",
    ),
    x035_ac_parts.PARTS.find("74LVC2G17GW,125"),
)
RECORDS = (*_COMMON, *_SITES.values())


def overrides(board: Circuit, ac: dict[str, PartRecord]) -> dict[str, PartRecord]:
    """Check the protected capture before assigning order codes by site."""
    common = {(p.value, p.footprint): p for p in _COMMON}
    orders = _SITES.copy()
    for key, part in board.parts.items():
        if key.endswith(("/AC/D5", "/AC/D6")):
            orders[key] = x035_ac_parts.PARTS.find("BAS70-04")
        elif "/AC/" in key:
            orders[key] = ac[key.split("/")[-1]]
        elif (
            isinstance(part.value, str)
            and part.footprint
            and (part.value, part.footprint) in common
        ):
            orders[key] = common[part.value, part.footprint]
    for key, order in orders.items():
        site = board.parts[key]
        if (site.symbol.ref, site.value, site.footprint) != (
            order.symbol,
            order.value,
            order.footprint,
        ):
            raise ValueError(f"{key} differs from {order.name}")
    return orders
