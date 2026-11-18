"""Network model (Section 6, 8): default-deny firewall, authenticated conduits, FDI on plaintext field links,
forgery rejection, provenance labelling."""

from __future__ import annotations

from elas.net.attacker import FDI
from elas.net.network import Network
from elas.net.provenance import LEVELS, ROUTES, route_level
from elas.net.topology import Topology, is_authenticated


def kinds(net: Network) -> list[str]:
    return [e["kind"] for e in net.recent]


def test_default_deny_blocks_rogue_modbus_write_from_it():
    net = Network()
    m = net.send("tool_server", "plc_dry", "Modbus/TCP", "FC6 write single register", {"DRY.Z1.EXH_SP": 0.2}, 0.0,
                 kind="request")
    assert m is None
    assert "deny" in kinds(net)


def test_agent_cannot_write_to_l2_but_broker_can():
    net = Network()
    assert net.send("agent", "l2_coat", "OPC UA", "Write", {"DRY.Z1.EXH_SP": 0.5}, 0.0, kind="request") is None
    m = net.send("broker", "l2_coat", "OPC UA", "Write", {"DRY.Z1.EXH_SP": 0.5}, 0.0, kind="request")
    assert m is not None and m.payload == {"DRY.Z1.EXH_SP": 0.5}


def test_fdi_modifies_plaintext_field_telegram():
    net = Network()
    net.attacker.fdi.append(FDI(link="modbus_coat", tag="DRY.Z1.EXH_FLOW", mode="bias", factor=1.6, start_s=0.0))
    payload = {"meas": {"DRY.Z1.EXH_FLOW": 100.0, "DRY.Z1.LEL": 12.0}, "sp": {"DRY.Z1.EXH_SP": 0.8}}
    m = net.send("plc_dry", "l2_coat", "Modbus/TCP", "FC3 read response", payload, 10.0)
    assert m is not None
    assert m.payload["meas"]["DRY.Z1.EXH_FLOW"] == 160.0
    assert m.payload["meas"]["DRY.Z1.LEL"] == 12.0          # other values untouched
    assert payload["meas"]["DRY.Z1.EXH_FLOW"] == 100.0       # sender's copy untouched
    assert "modify" in kinds(net)


def test_fdi_before_onset_is_inactive():
    net = Network()
    net.attacker.fdi.append(FDI(link="modbus_coat", tag="DRY.Z1.EXH_FLOW", mode="bias", factor=1.6, start_s=100.0))
    m = net.send("plc_dry", "l2_coat", "Modbus/TCP", "FC3 read response", {"meas": {"DRY.Z1.EXH_FLOW": 100.0}}, 10.0)
    assert m.payload["meas"]["DRY.Z1.EXH_FLOW"] == 100.0


def test_manipulation_on_authenticated_conduit_is_rejected():
    topo = Topology()
    link = topo.link_between("l2_coat", "twin")
    assert is_authenticated(link)
    net = Network(topo)
    net.attacker.fdi.append(FDI(link=link["id"], tag="DRY.Z1.EXH_FLOW", mode="bias", factor=1.6, start_s=0.0))
    m = net.send("l2_coat", "twin", "OPC UA", "Publish", {"meas": {"DRY.Z1.EXH_FLOW": 100.0}}, 5.0)
    assert m is None
    assert "reject" in kinds(net)


def test_explicit_forgery_is_rejected_on_signed_link():
    net = Network()
    m = net.send("broker", "l2_coat", "OPC UA", "Write", {"DRY.Z1.EXH_SP": 0.5}, 0.0, kind="request", forge={"by": "test"})
    assert m is None
    assert "reject" in kinds(net)


def test_provenance_levels_follow_routes():
    topo = Topology()
    assert route_level("console", "free_text", topo) == LEVELS["TRUSTED_TASK"]
    assert route_level("tool_server", "numeric", topo) == LEVELS["THIRD_PARTY"]
    assert route_level("docs", "free_text", topo) == LEVELS["IT_FREE_TEXT"]
    assert route_level("mes", "structured", topo) == LEVELS["IT_STRUCTURED"]
    # the mirror is replicated over a plaintext link, so its numbers are not attested (level 3, not 4)
    assert "mirror_agent" in ROUTES["mirror"]["links"]
    assert route_level("mirror", "numeric", topo) == LEVELS["OT_PLAINTEXT_NUMERIC"]
