"""Interface inspection follows actual bindings, including crossed wires."""

from design.segment import segment_ports
from oparroy.dsl import Circuit, PortDirection, SymbolTable
from oparroy.dsl._signals import Endpoint, Group, Signal, groups


def _tile(child: Circuit) -> None:
    segment_ports(child)


def test_shared_rails_do_not_join_unrelated_faces(symbols: SymbolTable) -> None:
    board = Circuit("ring", symbols)
    rails = {name: board.net(name) for name in ("unreg", "v3v3", "gnd")}
    second = board.bundle("seg10", **rails, a=board.net("a2"), b=board.net("b2"))
    first = board.bundle("seg2", **rails, a=board.net("a1"), b=board.net("b1"))
    board.instance("tile10", _tile, upstream=first, downstream=second)
    board.instance("tile2", _tile, downstream=first, upstream=second)
    left, right = groups(board)
    assert (left.name, right.name) == ("seg2", "seg10")
    assert left.signals[0] == Signal(
        "a1",
        "a",
        (
            Endpoint("tile2", "TX_A", PortDirection.OUTPUT, "downstream", "a"),
            Endpoint("tile10", "RX_A", PortDirection.INPUT, "upstream", "a"),
        ),
    )
    for signal in left.signals:
        assert [end.face for end in signal.ends] == ["downstream", "upstream"]
    for signal in right.signals:
        assert [end.face for end in signal.ends] == ["upstream", "downstream"]


def _pair(child: Circuit) -> None:
    child.bundle("bus", y=child.port("Y"), x=child.port("X"))


def test_mapping_retains_crossed_members_and_array_tap(circuit: Circuit) -> None:
    def tap(child: Circuit) -> None:
        child.port_array("sense", 2)

    circuit.instance("B", _pair, bus={"y": "a", "x": "mid"})
    circuit.instance("A", _pair, bus={"x": "a", "y": "mid"})
    circuit.instance("P", tap, sense=["mid", "a"])
    (link,) = groups(circuit)
    assert link.bundle
    assert link.name == "A.bus"
    assert link.signals[0] == Signal(
        "a",
        "x",
        (
            Endpoint("A", "X", None, "bus", "x"),
            Endpoint("B", "Y", None, "bus", "y"),
            Endpoint("P", "sense[1]", None),
        ),
    )
    assert [e.port for e in link.signals[1].ends] == ["Y", "X", "sense[0]"]


def test_parent_member_wins_even_when_both_ends_swapped(circuit: Circuit) -> None:
    circuit.bundle("pair", y="a", x="mid")
    for name in ("A", "B"):
        circuit.instance(name, _pair, bus={"x": "a", "y": "mid"})
    (link,) = groups(circuit)
    assert [(s.net, s.member) for s in link.signals] == [("mid", "x"), ("a", "y")]
    assert all(end.member == "y" for end in link.signals[0].ends)


def test_singletons_and_unbound_ports_stay_distinct(circuit: Circuit) -> None:
    def capture(child: Circuit) -> None:
        child.port_array("sense", 2)

    probe = circuit.instance("P", capture, sense=["mid", "a"])
    probe.circuit.port("spare")
    assert groups(circuit) == (
        Group(
            "P",
            (
                Signal("a", "", (Endpoint("P", "sense[1]", None),)),
                Signal("mid", "", (Endpoint("P", "sense[0]", None),)),
                Signal("", "", (Endpoint("P", "spare", None),)),
            ),
            bundle=False,
        ),
    )


def test_tied_members_both_visible(circuit: Circuit) -> None:
    circuit.instance("A", _pair, bus={"x": "a", "y": "a"})
    (link,) = groups(circuit)
    (signal,) = link.signals
    assert [end.member for end in signal.ends] == ["x", "y"]


def test_partial_parent_binding_keeps_the_connected_member(circuit: Circuit) -> None:
    circuit.bundle("pair", x="a", y="mid")
    circuit.instance("A", _pair, bus={"x": "a", "y": circuit.net("other")})
    parent, child = groups(circuit)
    assert parent.signals[0].ends == (Endpoint("A", "X", None, "bus", "x"),)
    assert parent.signals[1].ends == ()
    assert child.signals[1].net == "other"
