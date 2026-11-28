"""Tests for client fixed-IP reservations and forgetting known clients."""

import json

import httpx
import pytest
import respx

from unifi_mcp.auth.client import UnifiClient
from unifi_mcp.auth.discovery import DiscoveryRegistry
from unifi_mcp.cache import TTLCache
from unifi_mcp.config import UnifiConfig

BASE = "https://192.168.1.1/proxy/network/api/s/default"
USERS = f"{BASE}/rest/user"
ONLINE = f"{BASE}/stat/sta"
NETWORKS = f"{BASE}/rest/networkconf"
STAMGR = f"{BASE}/cmd/stamgr"

LAN_ID = "net-lan"
IOT_ID = "net-iot"

MAC_OFFLINE = "aa:bb:cc:00:00:01"   # reserved, offline
MAC_ONLINE = "aa:bb:cc:00:00:02"    # reserved, online, local DNS record on
MAC_PLAIN = "aa:bb:cc:00:00:03"     # no reservation, offline, stale fixed_ip
MAC_WIFI = "aa:bb:cc:00:00:04"      # no reservation, offline


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setenv("UNIFI_HOST", "https://192.168.1.1")
    monkeypatch.setenv("UNIFI_API_KEY", "test-key")
    return UnifiConfig()


@pytest.fixture
def mock_client(config):
    return UnifiClient(config, TTLCache(), DiscoveryRegistry())


@pytest.fixture(autouse=True)
def reset_module_state(monkeypatch):
    from unifi_mcp.tools.network import client_reservations

    client_reservations._previewed.clear()
    monkeypatch.setattr(client_reservations, "_SETTLE_DELAYS", (0.0, 0.0))
    yield
    client_reservations._previewed.clear()


def user(mac, _id, **extra):
    return {
        "_id": _id, "mac": mac, "hostname": f"host-{_id}", "name": None,
        "use_fixedip": False, "fixed_ip": None,
        "local_dns_record_enabled": False, "local_dns_record": "",
        "last_connection_network_id": LAN_ID, "last_seen": 1_700_000_000,
        **extra,
    }


def users():
    return [
        user(MAC_OFFLINE, "u1", use_fixedip=True, fixed_ip="192.168.1.50"),
        user(MAC_ONLINE, "u2", use_fixedip=True, fixed_ip="192.168.1.60",
             local_dns_record_enabled=True, local_dns_record="nas.home.arpa"),
        # A cleared reservation keeps its old fixed_ip: it must not count as reserved.
        user(MAC_PLAIN, "u3", use_fixedip=False, fixed_ip="192.168.1.70"),
        user(MAC_WIFI, "u4"),
    ]


def networks():
    return {"meta": {"rc": "ok"}, "data": [
        {"_id": LAN_ID, "name": "LAN", "purpose": "corporate", "ip_subnet": "192.168.1.1/24"},
        {"_id": IOT_ID, "name": "IoT", "purpose": "corporate", "ip_subnet": "192.168.20.1/24"},
        {"_id": "net-wan", "name": "WAN", "purpose": "wan"},
    ]}


def ok(data):
    return httpx.Response(200, json={"meta": {"rc": "ok"}, "data": data})


def mock_reads(user_rows=None, online_macs=(MAC_ONLINE,)):
    rows = users() if user_rows is None else user_rows
    users_route = respx.get(USERS).mock(return_value=ok(rows))
    respx.get(ONLINE).mock(return_value=ok([{"mac": m} for m in online_macs]))
    respx.get(NETWORKS).mock(return_value=httpx.Response(200, json=networks()))
    return users_route


def sent_json(route, index=-1):
    return json.loads(route.calls[index].request.content)


# --- list_fixed_ip_clients ---------------------------------------------------

@respx.mock
@pytest.mark.asyncio
async def test_list_fixed_ip_clients_only_active_reservations(mock_client):
    from unifi_mcp.tools.network.client_reservations import list_fixed_ip_clients

    mock_reads()
    result = await list_fixed_ip_clients(mock_client)
    assert [r["mac"] for r in result] == [MAC_OFFLINE, MAC_ONLINE]
    assert result[0]["fixed_ip"] == "192.168.1.50"
    assert result[0]["network"] == "LAN"
    assert result[0]["online"] is False
    assert result[1]["online"] is True
    assert result[1]["local_dns_record"] == "nas.home.arpa"
    assert result[0]["local_dns_record"] == ""


@respx.mock
@pytest.mark.asyncio
async def test_list_fixed_ip_clients_sorts_by_address(mock_client):
    from unifi_mcp.tools.network.client_reservations import list_fixed_ip_clients

    rows = [
        user("aa:bb:cc:00:00:09", "a", use_fixedip=True, fixed_ip="192.168.1.200"),
        user("aa:bb:cc:00:00:08", "b", use_fixedip=True, fixed_ip="192.168.1.9"),
    ]
    mock_reads(rows)
    result = await list_fixed_ip_clients(mock_client)
    assert [r["fixed_ip"] for r in result] == ["192.168.1.9", "192.168.1.200"]


# --- set_client_fixed_ip: validation -----------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("mac", ["", "not-a-mac", "../etc", None])
async def test_set_fixed_ip_rejects_bad_mac(mock_client, mac):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    result = await set_client_fixed_ip(mock_client, mac=mac, fixed_ip=None)
    assert result["category"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
@pytest.mark.parametrize("ip", ["192.168.1", "300.1.1.1", "fe80::1", 12, "192.168.1.5/24"])
async def test_set_fixed_ip_rejects_bad_ip(mock_client, ip):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip=ip)
    assert result["category"] == "VALIDATION_ERROR"


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_unknown_client(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    result = await set_client_fixed_ip(mock_client, mac="aa:bb:cc:99:99:99", fixed_ip="192.168.1.80")
    assert result["category"] == "NOT_FOUND"


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("ip", ["10.0.0.5", "192.168.1.0", "192.168.1.255", "192.168.1.1"])
async def test_set_fixed_ip_refuses_address_outside_or_reserved_in_subnet(mock_client, ip):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip=ip)
    assert result["category"] == "VALIDATION_ERROR"


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_refuses_address_held_by_another_client(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip="192.168.1.50")
    assert result["category"] == "VALIDATION_ERROR"
    assert MAC_OFFLINE in result["message"]


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_ignores_stale_fixed_ip_of_cleared_reservation(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip="192.168.1.70")
    assert result["preview"] is True


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_refuses_other_network_than_last_connection(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip="192.168.20.10")
    assert result["category"] == "VALIDATION_ERROR"
    assert "IoT" in result["message"]


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_nothing_to_change(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    same = await set_client_fixed_ip(mock_client, mac=MAC_OFFLINE, fixed_ip="192.168.1.50")
    clear = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip=None)
    assert same["executed"] is False and "already" in same["message"]
    assert clear["executed"] is False and "no fixed IP" in clear["message"]


# --- set_client_fixed_ip: preview and confirm --------------------------------

@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_preview_sends_nothing(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    put = respx.put(f"{USERS}/u4").mock(return_value=ok([]))
    result = await set_client_fixed_ip(mock_client, mac="AA-BB-CC-00-00-04", fixed_ip="192.168.1.80")
    assert result["preview"] is True
    assert result["before"] == {"use_fixedip": False, "fixed_ip": None}
    assert result["after"] == {"use_fixedip": True, "fixed_ip": "192.168.1.80"}
    assert result["network"] == "LAN"
    assert "confirm=True" in result["message"]
    assert not put.called


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_confirm_without_preview_is_refused(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    put = respx.put(f"{USERS}/u4").mock(return_value=ok([]))
    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip="192.168.1.80", confirm=True)
    assert result["category"] == "PREVIEW_REQUIRED"
    assert not put.called


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_confirm_puts_and_verifies(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    route = mock_reads()
    await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip="192.168.1.80")
    after = [r if r["mac"] != MAC_WIFI else {**r, "use_fixedip": True, "fixed_ip": "192.168.1.80"}
             for r in users()]
    route.side_effect = [ok(users()), ok(after)]
    put = respx.put(f"{USERS}/u4").mock(return_value=ok([after[3]]))
    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip="192.168.1.80", confirm=True)
    assert sent_json(put) == {"use_fixedip": True, "fixed_ip": "192.168.1.80"}
    assert result["executed"] is True
    assert result["verified"] is True
    assert result["saved"] == {"use_fixedip": True, "fixed_ip": "192.168.1.80"}


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_clear_sends_only_the_flag(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    route = mock_reads()
    preview = await set_client_fixed_ip(mock_client, mac=MAC_OFFLINE, fixed_ip=None)
    assert preview["after"] == {"use_fixedip": False}
    after = [r if r["mac"] != MAC_OFFLINE else {**r, "use_fixedip": False} for r in users()]
    route.side_effect = [ok(users()), ok(after)]
    put = respx.put(f"{USERS}/u1").mock(return_value=ok([after[0]]))
    result = await set_client_fixed_ip(mock_client, mac=MAC_OFFLINE, fixed_ip=None, confirm=True)
    assert sent_json(put) == {"use_fixedip": False}
    assert result["verified"] is True


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_clear_warns_about_local_dns_record(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    result = await set_client_fixed_ip(mock_client, mac=MAC_ONLINE, fixed_ip=None)
    assert result["preview"] is True
    assert "nas.home.arpa" in result["impact"]


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_reports_unverified_when_console_ignores_write(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    mock_reads()
    await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip="192.168.1.80")
    respx.put(f"{USERS}/u4").mock(return_value=ok([]))
    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip="192.168.1.80", confirm=True)
    assert result["verified"] is False
    assert result["mismatches"]["use_fixedip"] == {"intended": True, "saved": False}


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_conflict_when_record_changed_after_preview(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    route = mock_reads()
    await set_client_fixed_ip(mock_client, mac=MAC_OFFLINE, fixed_ip=None)
    changed = [r if r["mac"] != MAC_OFFLINE else {**r, "fixed_ip": "192.168.1.51"} for r in users()]
    route.mock(return_value=ok(changed))
    put = respx.put(f"{USERS}/u1").mock(return_value=ok([]))
    result = await set_client_fixed_ip(mock_client, mac=MAC_OFFLINE, fixed_ip=None, confirm=True)
    assert result["category"] == "CONFLICT"
    assert not put.called


@respx.mock
@pytest.mark.asyncio
async def test_set_fixed_ip_console_error_is_returned(mock_client):
    from unifi_mcp.tools.network.client_reservations import set_client_fixed_ip

    respx.get(USERS).mock(return_value=httpx.Response(500))
    result = await set_client_fixed_ip(mock_client, mac=MAC_WIFI, fixed_ip=None)
    assert result["error"] is True


# --- forget_client -----------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("macs", [[], "bad", ["aa:bb:cc:00:00:01", "nope"], 5,
                                  [f"aa:bb:cc:00:01:{i:02x}" for i in range(21)]])
async def test_forget_rejects_bad_input(mock_client, macs):
    from unifi_mcp.tools.network.client_reservations import forget_client

    result = await forget_client(mock_client, macs=macs)
    assert result["category"] == "VALIDATION_ERROR"


@respx.mock
@pytest.mark.asyncio
async def test_forget_refuses_unknown_mac_and_sends_nothing(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    mock_reads()
    post = respx.post(STAMGR).mock(return_value=ok([]))
    result = await forget_client(mock_client, macs=[MAC_WIFI, "aa:bb:cc:99:99:99"])
    assert result["category"] == "NOT_FOUND"
    assert "aa:bb:cc:99:99:99" in result["message"]
    assert not post.called


@respx.mock
@pytest.mark.asyncio
async def test_forget_refuses_online_client(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    mock_reads()
    result = await forget_client(mock_client, macs=[MAC_ONLINE])
    assert result["category"] == "VALIDATION_ERROR"
    assert "online" in result["message"]


@respx.mock
@pytest.mark.asyncio
async def test_forget_preview_lists_records_and_reservations(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    mock_reads()
    post = respx.post(STAMGR).mock(return_value=ok([]))
    result = await forget_client(mock_client, macs=[MAC_OFFLINE, "AA:BB:CC:00:00:04", MAC_WIFI])
    assert result["preview"] is True
    assert [c["mac"] for c in result["clients"]] == [MAC_OFFLINE, MAC_WIFI]
    assert result["clients"][0]["fixed_ip"] == "192.168.1.50"
    assert result["clients"][1]["fixed_ip"] is None
    assert "192.168.1.50" in result["impact"]
    assert not post.called


@respx.mock
@pytest.mark.asyncio
async def test_forget_single_mac_string_is_accepted(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    mock_reads()
    result = await forget_client(mock_client, macs=MAC_WIFI)
    assert result["preview"] is True


@respx.mock
@pytest.mark.asyncio
async def test_forget_confirm_without_preview_is_refused(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    mock_reads()
    post = respx.post(STAMGR).mock(return_value=ok([]))
    result = await forget_client(mock_client, macs=[MAC_WIFI], confirm=True)
    assert result["category"] == "PREVIEW_REQUIRED"
    assert not post.called


@respx.mock
@pytest.mark.asyncio
async def test_forget_confirm_posts_macs_list_and_verifies_gone(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    route = mock_reads()
    await forget_client(mock_client, macs=[MAC_OFFLINE, MAC_WIFI])
    route.side_effect = [ok(users()), ok([r for r in users() if r["mac"] not in (MAC_OFFLINE, MAC_WIFI)])]
    post = respx.post(STAMGR).mock(return_value=ok([]))
    result = await forget_client(mock_client, macs=[MAC_OFFLINE, MAC_WIFI], confirm=True)
    assert sent_json(post) == {"cmd": "forget-sta", "macs": [MAC_OFFLINE, MAC_WIFI]}
    assert result["executed"] is True
    assert result["verified"] is True
    assert result["remaining"] == []


@respx.mock
@pytest.mark.asyncio
async def test_forget_waits_for_purge_then_verifies(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    route = mock_reads()
    await forget_client(mock_client, macs=[MAC_WIFI])
    gone = [r for r in users() if r["mac"] != MAC_WIFI]
    route.side_effect = [ok(users()), ok(users()), ok(gone)]
    respx.post(STAMGR).mock(return_value=ok([]))
    result = await forget_client(mock_client, macs=[MAC_WIFI], confirm=True)
    assert result["verified"] is True


@respx.mock
@pytest.mark.asyncio
async def test_forget_reports_remaining_when_still_listed(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    mock_reads()
    await forget_client(mock_client, macs=[MAC_WIFI])
    respx.post(STAMGR).mock(return_value=ok([]))
    result = await forget_client(mock_client, macs=[MAC_WIFI], confirm=True)
    assert result["verified"] is False
    assert result["remaining"] == [MAC_WIFI]
    assert "purg" in result["message"]


@respx.mock
@pytest.mark.asyncio
async def test_forget_conflict_when_record_changed_after_preview(mock_client):
    from unifi_mcp.tools.network.client_reservations import forget_client

    route = mock_reads()
    await forget_client(mock_client, macs=[MAC_WIFI])
    changed = [r if r["mac"] != MAC_WIFI else {**r, "use_fixedip": True, "fixed_ip": "192.168.1.90"}
               for r in users()]
    route.mock(return_value=ok(changed))
    post = respx.post(STAMGR).mock(return_value=ok([]))
    result = await forget_client(mock_client, macs=[MAC_WIFI], confirm=True)
    assert result["category"] == "CONFLICT"
    assert not post.called


# --- registration ------------------------------------------------------------

def test_module_declares_core_group_and_tier2_tools():
    from unifi_mcp.tools.network import client_reservations as mod

    assert mod.GROUP == "core"
    assert mod.TIER2_TOOLS == {"set_client_fixed_ip": "clients", "forget_client": "clients"}
    assert [t.__name__ for t in mod.TOOLS] == [
        "list_fixed_ip_clients", "set_client_fixed_ip", "forget_client",
    ]
