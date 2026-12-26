"""Order-specific trial database. Keep shared watchdog sourcing independent."""

from datetime import date

from oparroy.dsl import Circuit, PartRecord, PartsDb, Stock

_QUOTE = date(2026, 12, 24)
PARTS = PartsDb(
    [
        PartRecord(
            name="74LVC2G17GW,125",
            kind="buffer",
            symbol="74xGxx:74LVC2G17",
            value="74LVC2G17GW,125",
            footprint="Package_TO_SOT_SMD:SOT-363_SC-70-6",
            lcsc="C80500",
            datasheet="datasheets/74LVC2G17",
            stock=Stock(13415, _QUOTE, "JLCPCB C80500"),
            note="Nexperia",
        ),
        PartRecord(
            name="PESD5V0U1BL,315",
            kind="diode",
            symbol="Device:D_TVS",
            value="PESD5V0U1BL,315",
            footprint="Diode_SMD:D_SOD-882",
            lcsc="C85389",
            datasheet="datasheets/PESD5V0U1BL",
            stock=Stock(684103, _QUOTE, "JLCPCB C85389"),
            note="Nexperia",
        ),
        PartRecord(
            name="BAS70-04",
            kind="diode",
            # Same series-pair pinout as the trial, 1 -> 3 -> 2.
            symbol="Diode:BAT54S",
            value="BAS70-04",
            footprint="Package_TO_SOT_SMD:SOT-23",
            lcsc="C77298",
            datasheet="datasheets/BAS70-04",
            note="JSCJ",
        ),
        PartRecord(
            name="BAT54S",
            kind="diode",
            symbol="Diode:BAT54S",
            value="BAT54S",
            footprint="Package_TO_SOT_SMD:SOT-23",
            lcsc="C7420333",
            datasheet="datasheets/BAT54S",
            stock=Stock(902749, _QUOTE, "JLCPCB C7420333"),
            note="hongjiacheng",
        ),
        PartRecord(
            name="LBAT54ALT1G",
            kind="diode",
            symbol="Diode:BAT54A",
            value="LBAT54ALT1G",
            footprint="Package_TO_SOT_SMD:SOT-23",
            lcsc="C12743",
            datasheet="datasheets/LBAT54ALT1G",
            stock=Stock(220297, _QUOTE, "JLCPCB C12743"),
            note="LRC",
        ),
        PartRecord(
            name="RB751V-40",
            kind="diode",
            symbol="Device:D_Schottky",
            value="RB751V-40",
            footprint="Diode_SMD:D_SOD-323",
            lcsc="C7502691",
            datasheet="datasheets/RB751V-40",
            stock=Stock(548355, _QUOTE, "JLCPCB C7502691"),
            note="hongjiacheng",
        ),
        PartRecord(
            name="BZT52C3V9S",
            kind="diode",
            symbol="Device:D_Zener",
            value="BZT52C3V9S",
            footprint="Diode_SMD:D_SOD-323",
            lcsc="C22375299",
            datasheet="datasheets/BZT52C3V9S",
            stock=Stock(380826, _QUOTE, "JLCPCB C22375299"),
            note="hongjiacheng",
        ),
        PartRecord(
            name="0603WAF1500T5E",
            kind="resistor",
            symbol="Device:R",
            value="150",
            footprint="Resistor_SMD:R_0603_1608Metric",
            lcsc="C22808",
            datasheet="datasheets/0603WAF",
            stock=Stock(1307534, _QUOTE, "JLCPCB C22808"),
            note="UNI-ROYAL(Uniroyal Elec)",
        ),
        PartRecord(
            name="0603WAF4700T5E",
            kind="resistor",
            symbol="Device:R",
            value="470",
            footprint="Resistor_SMD:R_0603_1608Metric",
            lcsc="C23179",
            datasheet="datasheets/0603WAF",
            stock=Stock(4514315, _QUOTE, "JLCPCB C23179"),
            note="UNI-ROYAL(Uniroyal Elec)",
        ),
        PartRecord(
            name="0603WAF3302T5E",
            kind="resistor",
            symbol="Device:R",
            value="33k",
            footprint="Resistor_SMD:R_0603_1608Metric",
            lcsc="C4216",
            datasheet="datasheets/0603WAF",
            stock=Stock(1817378, _QUOTE, "JLCPCB C4216"),
            note="UNI-ROYAL(Uniroyal Elec)",
        ),
        PartRecord(
            name="YC164-FR-0710KL",
            kind="resistor",
            symbol="Device:R_Pack04",
            value="10k",
            footprint="Resistor_SMD:R_Array_Convex_4x0603",
            lcsc="C110924",
            datasheet="datasheets/YC164",
            stock=Stock(545228, _QUOTE, "JLCPCB C110924"),
            note="YAGEO",
        ),
        PartRecord(
            name="0603WAF3301T5E",
            kind="resistor",
            symbol="Device:R",
            value="3k3",
            footprint="Resistor_SMD:R_0603_1608Metric",
            lcsc="C22978",
            datasheet="datasheets/0603WAF",
            stock=Stock(3282842, _QUOTE, "JLCPCB C22978"),
            note="UNI-ROYAL(Uniroyal Elec)",
        ),
        PartRecord(
            name="0603WAF8200T5E",
            kind="resistor",
            symbol="Device:R",
            value="820",
            footprint="Resistor_SMD:R_0603_1608Metric",
            lcsc="C23253",
            datasheet="datasheets/0603WAF",
            stock=Stock(559474, _QUOTE, "JLCPCB C23253"),
            note="UNI-ROYAL(Uniroyal Elec)",
        ),
        PartRecord(
            name="CC0603KRX7R9BB104",
            kind="capacitor",
            symbol="Device:C",
            value="100n",
            footprint="Capacitor_SMD:C_0603_1608Metric",
            lcsc="C14663",
            datasheet="datasheets/CC0603KRX7R9BB104",
            stock=Stock(32290565, _QUOTE, "JLCPCB C14663"),
            note="YAGEO",
        ),
        PartRecord(
            name="CL10B222KB8NNNC",
            kind="capacitor",
            symbol="Device:C",
            value="2n2",
            footprint="Capacitor_SMD:C_0603_1608Metric",
            lcsc="C16033",
            datasheet="datasheets/CL10B222KB8NNNC",
            stock=Stock(147632, _QUOTE, "JLCPCB C16033"),
            note="Samsung Electro-Mechanics",
        ),
    ]
)
_GROUPS = {
    "U1 U2": "74LVC2G17GW,125",
    "D1 D2 D3 D4": "PESD5V0U1BL,315",
    "D5 D6 D7 D8": "BAT54S",
    "D9": "LBAT54ALT1G",
    "D10": "RB751V-40",
    "D11": "BZT52C3V9S",
    "R1 R2": "0603WAF1500T5E",
    "R3 R4": "0603WAF4700T5E",
    "R5 R6": "0603WAF3302T5E",
    "RN1": "YC164-FR-0710KL",
    "R11": "0603WAF3301T5E",
    "R12": "0603WAF8200T5E",
    "C1 C2 C3 C4": "CC0603KRX7R9BB104",
    "C5 C6": "CL10B222KB8NNNC",
}


def fitted(board: Circuit) -> dict[str, PartRecord]:
    """Require a unique order code for every populated position."""
    selected = {
        ref: PARTS.find(key) for refs, key in _GROUPS.items() for ref in refs.split()
    }
    if selected.keys() != board.parts.keys():
        raise ValueError("AC trial reference set changed")
    for ref, record in selected.items():
        part = board.parts[ref]
        if part.dnp or (part.symbol.ref, part.value, part.footprint) != (
            record.symbol,
            record.value,
            record.footprint,
        ):
            raise ValueError(f"{ref} differs from {record.name}")
    return selected
