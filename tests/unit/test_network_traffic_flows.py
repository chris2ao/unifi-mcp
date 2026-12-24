import json
from pathlib import Path

import httpx
import pytest
import respx

from unifi_mcp.auth.client import UnifiClient
from unifi_mcp.auth.discovery import DiscoveryRegistry
from unifi_mcp.cache import TTLCache
from unifi_mcp.config import UnifiConfig
from unifi_mcp.tools.network import traffic_flows as tf

FIXTURES = Path(__file__).parent.parent / "fixtures"
URL = "https://192.0.2.1/proxy/network/v2/api/site/default/traffic-flows"
NOW = 1_700_000_100_000


@pytest.fixture
def mock_client(monkeypatch):
    monkeypatch.setenv("UNIFI_HOST", "https://192.0.2.1")
    monkeypatch.setenv("UNIFI_API_KEY", "test-key")
    monkeypatch.setattr(tf, "_now_ms", lambda: NOW)
    return UnifiClient(UnifiConfig(), TTLCache(), DiscoveryRegistry())


def fixture() -> dict:
    return json.loads((FIXTURES / "traffic_flows.json").read_text())


def body_of(route, call=0) -> dict:
    return json.loads(route.calls[call].request.content)


def test_module_declarations():
    assert tf.GROUP == "insights"
    assert tf.TIER2_TOOLS == {}
    assert len(tf.TOOLS) == 6
    assert {t.__name__ for t in tf.TOOLS} >= {"get_blocked_flows", "get_flow_summary"}


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_compact_and_body(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.list_traffic_flows(mock_client, minutes=30, limit=3)
    body = body_of(route)
    assert body == {
        "timestampFrom": NOW - 30 * 60_000, "timestampTo": NOW,
        "pageNumber": 0, "pageSize": 3,
    }
    assert result["returned"] == 3
    assert result["total_matching"] == 6
    first = result["flows"][0]
    assert first["time"] > result["flows"][1]["time"]
    assert first["source"]["name"] == "Laptop"
    assert first["destination"]["domains"] == ["www.example.com"]
    assert first["bytes_total"] == 905000
    assert first["network_in"] == "Main LAN"
    assert "traffic_data" not in first


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_filters_sent(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(
        mock_client, direction="OUTGOING", protocol="udp", action="Blocked", risk="low", search=" dns "
    )
    body = body_of(route)
    assert body["direction"] == ["outgoing"]
    assert body["protocol"] == ["UDP"]
    assert body["action"] == ["blocked"]
    assert body["risk"] == ["low"]
    assert body["search_text"] == "dns"


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_port_and_service_filters_sent(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(
        mock_client, destination_port=123, source_port=[123, 5353], service=" ntp "
    )
    body = body_of(route)
    assert body["destination_port"] == ["123"]
    assert body["source_port"] == ["123", "5353"]
    assert body["service"] == ["NTP"]


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_port_filter_dedupes_and_keeps_order(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(mock_client, destination_port=[443, 53, 443])
    assert body_of(route)["destination_port"] == ["443", "53"]


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_no_port_or_service_keys_by_default(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(mock_client)
    assert not {"source_port", "destination_port", "service"} & set(body_of(route))


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_empty(mock_client):
    respx.post(URL).mock(return_value=httpx.Response(
        200, json={"data": [], "total_element_count": 0, "has_next": False}))
    result = await tf.list_traffic_flows(mock_client)
    assert result["flows"] == []
    assert "No flows" in result["message"]


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_total_cap_note(mock_client):
    payload = {**fixture(), "total_element_count": 10000, "has_next": True}
    respx.post(URL).mock(return_value=httpx.Response(200, json=payload))
    result = await tf.list_traffic_flows(mock_client, limit=2)
    assert "10,000" in result["note"]


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_bare_list_shape(mock_client):
    respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()["data"]))
    result = await tf.list_traffic_flows(mock_client)
    assert result["returned"] == 6


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"minutes": 0}, {"minutes": 10081}, {"minutes": "60"}, {"minutes": True},
    {"limit": 0}, {"limit": 501},
    {"direction": "sideways"}, {"action": "maybe"}, {"risk": "critical"},
    {"protocol": "TCP;DROP"}, {"protocol": ""}, {"search": "   "}, {"search": "x" * 101},
    {"destination_port": 0}, {"destination_port": 65536}, {"destination_port": "123"},
    {"destination_port": True}, {"destination_port": []}, {"destination_port": "120-125"},
    {"source_port": [123, "x"]}, {"source_port": [123, None]}, {"source_port": list(range(1, 22))},
    {"service": ""}, {"service": "   "}, {"service": "NTP;DROP"}, {"service": "x" * 41},
    {"service": ["NTP"]},
])
async def test_list_traffic_flows_validation(mock_client, kwargs):
    result = await tf.list_traffic_flows(mock_client, **kwargs)
    assert result["error"] is True
    assert result["category"] == "VALIDATION_ERROR"


@respx.mock
@pytest.mark.asyncio
async def test_pagination_pages_and_cap(mock_client):
    page = lambda n: {"data": [{"id": f"{n}-{i}", "flow_start_time": i} for i in range(500)],
                      "total_element_count": 10000, "has_next": True}
    route = respx.post(URL).mock(side_effect=[
        httpx.Response(200, json=page(0)), httpx.Response(200, json=page(1)),
    ])
    flows, total, truncated, _scan_info = await tf._scan(mock_client, 60, {}, 700)
    assert len(flows) == 700
    assert truncated is True
    assert total == 10000
    assert [body_of(route, i)["pageNumber"] for i in range(2)] == [0, 1]
    assert [body_of(route, i)["pageSize"] for i in range(2)] == [500, 200]


@respx.mock
@pytest.mark.asyncio
async def test_scan_stops_when_no_next(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    flows, total, truncated, _scan_info = await tf._scan(mock_client, 60, {}, 2000)
    assert (len(flows), total, truncated) == (6, 6, False)
    assert route.call_count == 1


@respx.mock
@pytest.mark.asyncio
async def test_top_talkers_by_source(mock_client):
    respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.get_top_talkers(mock_client, limit=2)
    assert result["by"] == "source"
    assert result["flows_scanned"] == 6
    assert result["truncated"] is False
    top = result["top"]
    assert len(top) == 2
    assert top[0]["key"] == "10.0.0.11"
    assert top[0]["name"] == "Laptop"
    assert top[0]["bytes_total"] == 905000 + 300
    assert top[0]["flows"] == 2


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("by,first", [
    ("destination", "203.0.113.10"), ("service", "HTTPS"), ("domain", "www.example.com"),
])
async def test_top_talkers_groupings(mock_client, by, first):
    respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.get_top_talkers(mock_client, by=by)
    assert result["top"][0]["key"] == first


@respx.mock
@pytest.mark.asyncio
async def test_top_talkers_service_defaults_other(mock_client):
    respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.get_top_talkers(mock_client, by="service", limit=100)
    assert "OTHER" in {r["key"] for r in result["top"]}


@respx.mock
@pytest.mark.asyncio
async def test_top_talkers_empty(mock_client):
    respx.post(URL).mock(return_value=httpx.Response(200, json={"data": [], "has_next": False}))
    result = await tf.get_top_talkers(mock_client)
    assert result["top"] == []
    assert "No flows" in result["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"by": "app"}, {"limit": 0}, {"limit": 101}, {"max_flows": 99}, {"max_flows": 5001}, {"minutes": 0},
])
async def test_top_talkers_validation(mock_client, kwargs):
    result = await tf.get_top_talkers(mock_client, **kwargs)
    assert result["category"] == "VALIDATION_ERROR"


@respx.mock
@pytest.mark.asyncio
async def test_filter_flows_by_app(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.filter_flows_by_app(mock_client, "google", minutes=120, limit=5)
    assert body_of(route)["search_text"] == "google"
    assert result["app_name"] == "google"
    assert result["window_minutes"] == 120


@pytest.mark.asyncio
async def test_filter_flows_by_app_validation(mock_client):
    assert (await tf.filter_flows_by_app(mock_client, ""))["category"] == "VALIDATION_ERROR"
    assert (await tf.filter_flows_by_app(mock_client, "x", limit=0))["category"] == "VALIDATION_ERROR"


@respx.mock
@pytest.mark.asyncio
async def test_filter_flows_by_client_ip_queries_both_sides(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.filter_flows_by_client(mock_client, client_ip="10.0.0.11")
    assert route.call_count == 2
    assert body_of(route, 0)["source_ip"] == ["10.0.0.11"]
    assert body_of(route, 1)["destination_ip"] == ["10.0.0.11"]
    # same ids returned by both queries are deduplicated
    assert result["returned"] == 6
    assert result["client"]["client_ip"] == "10.0.0.11"


@respx.mock
@pytest.mark.asyncio
async def test_filter_flows_by_client_mac_normalized(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.filter_flows_by_client(mock_client, client_mac="AA-BB-CC-00-00-01")
    assert body_of(route, 0)["source_mac"] == ["aa:bb:cc:00:00:01"]
    assert body_of(route, 1)["destination_mac"] == ["aa:bb:cc:00:00:01"]


@respx.mock
@pytest.mark.asyncio
async def test_filter_flows_by_client_ip_and_mac(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.filter_flows_by_client(mock_client, client_ip="10.0.0.11", client_mac="aabbcc000001")
    body = body_of(route, 0)
    assert body["source_ip"] == ["10.0.0.11"] and body["source_mac"] == ["aa:bb:cc:00:00:01"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {}, {"client_ip": "not-an-ip"}, {"client_mac": "zz"}, {"client_ip": "10.0.0.1", "limit": 0},
])
async def test_filter_flows_by_client_validation(mock_client, kwargs):
    result = await tf.filter_flows_by_client(mock_client, **kwargs)
    assert result["category"] == "VALIDATION_ERROR"


@respx.mock
@pytest.mark.asyncio
async def test_get_blocked_flows(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.get_blocked_flows(mock_client, minutes=15, limit=10)
    assert body_of(route)["action"] == ["blocked"]
    assert result["window_minutes"] == 15


@pytest.mark.asyncio
async def test_get_blocked_flows_validation(mock_client):
    assert (await tf.get_blocked_flows(mock_client, minutes=-1))["category"] == "VALIDATION_ERROR"


@respx.mock
@pytest.mark.asyncio
async def test_get_flow_summary(mock_client):
    respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.get_flow_summary(mock_client)
    assert result["flows_scanned"] == 6
    assert result["by_action"] == {"allowed": 5, "blocked": 1}
    assert result["by_risk"] == {"low": 5, "medium": 1}
    assert result["by_direction"] == {"outgoing": 4, "incoming": 1, "local": 1}
    assert result["by_protocol"] == {"TCP": 4, "UDP": 2}
    assert result["top_services"][0] == {"service": "HTTPS", "flows": 3}
    assert result["bytes_total"] > 1_000_000


@pytest.mark.asyncio
async def test_get_flow_summary_validation(mock_client):
    assert (await tf.get_flow_summary(mock_client, minutes=99999))["category"] == "VALIDATION_ERROR"


def test_compact_flow_handles_sparse_flow():
    out = tf._compact_flow({"action": "allowed"})
    assert out["bytes_total"] == 0
    assert out["policies"] == []
    assert out["destination"]["domains"] == []
    assert "network_in" not in out


def test_compact_flow_network_out():
    out = tf._compact_flow({"out": {"network_name": "Guest"}})
    assert out["network_out"] == "Guest"


# --- Bounded slicing (CLAUD-1329) -------------------------------------------

def test_window_slices_short_window_is_one_slice():
    slices, unscanned = tf._window_slices(60, NOW)
    assert slices == [(NOW - 60 * 60_000, NOW)]
    assert unscanned == []


def test_window_slices_long_window_non_overlapping_newest_first_fixed_end():
    slices, unscanned = tf._window_slices(300, NOW)
    assert unscanned == []
    assert len(slices) == 3
    assert slices[0][1] == NOW  # single captured end time
    assert [s[1] - s[0] for s in slices] == [120 * 60_000, 120 * 60_000, 60 * 60_000]
    # Consecutive and non-overlapping: each slice starts where the next ends.
    for newer, older in zip(slices, slices[1:]):
        assert newer[0] == older[1]
    assert slices[-1][0] == NOW - 300 * 60_000


def test_window_slices_seven_days_capped_at_24_slices_with_unscanned():
    slices, unscanned = tf._window_slices(10080, NOW)
    assert len(slices) == 24
    assert all(s[1] - s[0] == 120 * 60_000 for s in slices)
    assert slices[0][1] == NOW
    assert slices[-1][0] == NOW - 24 * 120 * 60_000
    assert unscanned == [(NOW - 10080 * 60_000, NOW - 24 * 120 * 60_000)]


@pytest.mark.asyncio
async def test_query_uses_150_second_timeout():
    seen = {}

    class Stub:
        async def post(self, path, json=None, timeout=None):
            seen["timeout"] = timeout
            seen["body"] = json
            return {"data": [], "has_next": False}

    await tf._query(Stub(), NOW - 120 * 60_000, NOW, 0, 10, {})
    assert seen["timeout"] == 150.0
    assert seen["body"]["timestampFrom"] == NOW - 120 * 60_000
    assert seen["body"]["timestampTo"] == NOW


@respx.mock
@pytest.mark.asyncio
async def test_scan_long_window_pages_each_slice_under_global_cap(mock_client):
    page = lambda n: {"data": [{"id": f"{n}-{i}", "flow_start_time": i} for i in range(500)],
                      "total_element_count": 10000, "has_next": True}
    route = respx.post(URL).mock(side_effect=[
        httpx.Response(200, json=page(0)), httpx.Response(200, json=page(1)),
    ])
    flows, total, truncated, scan = await tf._scan(mock_client, 300, {}, 700)
    assert len(flows) == 700
    assert truncated is True
    assert scan["incomplete"] is True
    assert scan["unscanned_ranges"] == [
        {"start_ms": NOW - 300 * 60_000, "end_ms": NOW - 120 * 60_000}
    ]
    assert route.call_count == 2  # global cap reached in the newest slice
    bodies = [body_of(route, i) for i in range(2)]
    assert all(b["timestampTo"] == NOW for b in bodies)
    assert all(b["timestampFrom"] == NOW - 120 * 60_000 for b in bodies)
    assert [b["pageNumber"] for b in bodies] == [0, 1]
    assert [b["pageSize"] for b in bodies] == [500, 200]


@respx.mock
@pytest.mark.asyncio
async def test_scan_partial_slice_later_page_error_discards_slice_and_excludes_total(mock_client):
    route = respx.post(URL).mock(side_effect=[
        httpx.Response(200, json={
            "data": [{"id": "partial-1", "flow_start_time": 1},
                     {"id": "partial-2", "flow_start_time": 2}],
            "total_element_count": 10, "has_next": True}),
        httpx.Response(500, text="boom"),
        httpx.Response(200, json=fixture()),
    ])
    flows, total, truncated, scan = await tf._scan(mock_client, 240, {}, 2000)
    # Partial slice is all-or-nothing: its two collected flows and its
    # advertised total of 10 are discarded, only the older slice counts.
    assert [f["id"] for f in flows] == [f["id"] for f in fixture()["data"]]
    assert total == 6
    assert scan["incomplete"] is True
    assert scan["failed_ranges"] == [
        {"start_ms": NOW - 120 * 60_000, "end_ms": NOW, "error": "CONNECTION_ERROR"}
    ]
    assert scan["unscanned_ranges"] == []
    assert route.call_count == 3
    assert body_of(route, 1)["pageNumber"] == 1
    assert body_of(route, 2)["timestampFrom"] == NOW - 240 * 60_000


@respx.mock
@pytest.mark.asyncio
async def test_scan_failed_newest_slice_continues_to_older_slice(mock_client):
    route = respx.post(URL).mock(side_effect=[
        httpx.Response(500, text="boom"),
        httpx.Response(200, json=fixture()),
    ])
    flows, total, truncated, scan = await tf._scan(mock_client, 240, {}, 2000)
    assert len(flows) == 6
    assert scan["incomplete"] is True
    assert scan["failed_ranges"] == [
        {"start_ms": NOW - 120 * 60_000, "end_ms": NOW, "error": "CONNECTION_ERROR"}
    ]
    assert scan["unscanned_ranges"] == []
    assert route.call_count == 2
    assert body_of(route, 1)["timestampFrom"] == NOW - 240 * 60_000


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_all_slices_failing_reports_incomplete_not_no_flows(mock_client):
    respx.post(URL).mock(return_value=httpx.Response(500, text="boom"))
    result = await tf.list_traffic_flows(mock_client, minutes=240, limit=50)
    assert result["flows"] == []
    assert result["incomplete"] is True
    assert len(result["failed_ranges"]) == 2
    assert "No flows matched" not in result.get("message", "")


@respx.mock
@pytest.mark.asyncio
async def test_scan_seven_day_request_capped_and_reports_unscanned(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(
        200, json={"data": [], "total_element_count": 0, "has_next": False}))
    flows, total, truncated, scan = await tf._scan(mock_client, 10080, {}, 2000)
    assert flows == []
    assert route.call_count == 24
    bodies = [body_of(route, i) for i in range(route.call_count)]
    assert all(b["timestampTo"] - b["timestampFrom"] == 120 * 60_000 for b in bodies)
    assert bodies[0]["timestampTo"] == NOW
    assert bodies[-1]["timestampFrom"] == NOW - 24 * 120 * 60_000
    assert scan["incomplete"] is True
    assert scan["unscanned_ranges"] == [
        {"start_ms": NOW - 10080 * 60_000, "end_ms": NOW - 24 * 120 * 60_000}
    ]


@respx.mock
@pytest.mark.asyncio
async def test_scan_non_recoverable_error_propagates(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(401, text="unauthorized"))
    with pytest.raises(Exception) as excinfo:
        await tf._scan(mock_client, 240, {}, 2000)
    assert "AUTH_ERROR" in str(excinfo.value)
    assert route.call_count == 1


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_short_window_incomplete_false(mock_client):
    respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    result = await tf.list_traffic_flows(mock_client, minutes=60, limit=50)
    assert result["incomplete"] is False
    assert result["failed_ranges"] == []
    assert result["unscanned_ranges"] == []


# --- destination_ip / region filters (CLAUD-1353) ---------------------------

@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_destination_ip_and_regions_sent(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(
        mock_client,
        destination_ip="203.0.113.10",
        destination_region=["US", " US ", "DE"],
        source_region=["NL"],
    )
    body = body_of(route)
    assert body["destination_ip"] == ["203.0.113.10"]
    assert body["destination_region"] == ["US", "DE"]
    assert body["source_region"] == ["NL"]


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_destination_ip_list_normalized(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(
        mock_client,
        destination_ip=["2001:0DB8:0000:0000:0000:0000:0000:0001", "203.0.113.10", "203.0.113.10"],
    )
    assert body_of(route)["destination_ip"] == ["2001:db8::1", "203.0.113.10"]


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_destination_region_single_string(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(mock_client, destination_region="US")
    assert body_of(route)["destination_region"] == ["US"]


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_combined_with_existing_filters(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(
        mock_client, direction="outgoing", destination_ip="203.0.113.10",
        source_region=["US"],
    )
    body = body_of(route)
    assert body["direction"] == ["outgoing"]
    assert body["destination_ip"] == ["203.0.113.10"]
    assert body["source_region"] == ["US"]


@respx.mock
@pytest.mark.asyncio
async def test_list_traffic_flows_no_destination_or_region_keys_by_default(mock_client):
    route = respx.post(URL).mock(return_value=httpx.Response(200, json=fixture()))
    await tf.list_traffic_flows(mock_client)
    assert not {"destination_ip", "destination_region", "source_region"} & set(body_of(route))


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"destination_ip": "not-an-ip"},
    {"destination_ip": ""},
    {"destination_ip": "  "},
    {"destination_ip": ["203.0.113.10", "nope"]},
    {"destination_ip": []},
    {"destination_ip": 123},
    {"destination_ip": ["203.0.113.10"] * 21},
    {"destination_region": []},
    {"destination_region": [""]},
    {"destination_region": ["   "]},
    {"destination_region": ["US", 42]},
    {"destination_region": ["US"] * 21},
    {"destination_region": ["x" * 65]},
    {"source_region": []},
    {"source_region": [""]},
    {"source_region": ["US"] * 21},
    {"source_region": 42},
])
async def test_list_traffic_flows_destination_region_validation(mock_client, kwargs):
    # No route is registered: a validation error must return before any request.
    result = await tf.list_traffic_flows(mock_client, **kwargs)
    assert result["error"] is True
    assert result["category"] == "VALIDATION_ERROR"
