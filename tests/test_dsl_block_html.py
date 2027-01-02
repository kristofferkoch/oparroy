"""Inspect the actual wires even when the port names suggest otherwise."""

from oparroy.dsl import Circuit, PortDirection, SymbolTable, to_block_html
from oparroy.dsl._signals import Endpoint, Signal
from oparroy.dsl.block_html import _review


def _driver(child: Circuit) -> None:
    child.bundle(
        "east",
        a=child.port("TX_A", direction=PortDirection.OUTPUT),
        data=child.port("SDA"),
    )


def _peer(child: Circuit) -> None:
    child.bundle(
        "west",
        a=child.port("RX_A", direction=PortDirection.INPUT),
        data=child.port("SCL"),
    )


def test_review(symbols: SymbolTable) -> None:
    circuit = Circuit("Loop <&>", symbols)
    link = circuit.bundle("pair", a=circuit.net("line1"), data=circuit.net("line2"))
    circuit.instance("A", _driver, east=link)
    circuit.instance("B", _peer, west=link)
    html = to_block_html(circuit)
    assert "Loop &lt;&amp;&gt;" in html
    assert "SDA / SCL" in html
    assert "TX → RX" in html
    assert "A.east" in html
    assert "B.west" in html
    assert html == to_block_html(circuit)


def test_no_instances(circuit: Circuit) -> None:
    assert "No instance ports" in to_block_html(circuit)


def test_direction_hints() -> None:
    def hint(tx: Endpoint, rx: Endpoint, *taps: Endpoint) -> str:
        return _review(Signal("wire", "", (tx, rx, *taps)))[1]

    tx = Endpoint("left", "TX_A", PortDirection.OUTPUT)
    rx = Endpoint("right", "RX_A", PortDirection.INPUT)
    assert hint(tx, rx, Endpoint("sup", "tap_tx", None)) == "TX → RX"
    assert hint(tx, Endpoint("right", "RX_B", PortDirection.INPUT)) == "TX / RX names"
    assert hint(tx, Endpoint("right", "RX_A", None)) == "TX / RX"
    assert (
        hint(tx, Endpoint("right", "RX_A", PortDirection.OUTPUT)) == "Multiple outputs"
    )
    assert (
        hint(Endpoint("left", "TX_A", PortDirection.INPUT), rx) == "TX / RX direction"
    )
    assert hint(Endpoint("left", "tx", None, "f", "a"), rx) == "Member changed"
