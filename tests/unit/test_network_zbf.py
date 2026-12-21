import json
import pytest
import httpx
import respx
from pathlib import Path

from unifi_mcp.auth.client import UnifiClient
from unifi_mcp.config import UnifiConfig
from unifi_mcp.cache import TTLCache
from unifi_mcp.auth.discovery import DiscoveryRegistry

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setenv("UNIFI_HOST", "https://192.168.1.1")
    monkeypatch.setenv("UNIFI_API_KEY", "test-key")
    return UnifiConfig()


SITE_UUID = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def mock_client(config):
    client = UnifiClient(config, TTLCache(), DiscoveryRegistry())
    client._site_id = SITE_UUID
    return client


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


@respx.mock
@pytest.mark.asyncio
async def test_list_zbf_zones(mock_client):
    from unifi_mcp.tools.network.zbf import list_zbf_zones

    fixture = load_fixture("zbf_zones.json")
    respx.get(f"https://192.168.1.1/proxy/network/integration/v1/sites/{SITE_UUID}/firewall/zones").mock(
        return_value=httpx.Response(200, json=fixture)
    )
    result = await list_zbf_zones(mock_client)
    assert len(result) == 3
    assert result[0]["name"] == "Internal"


@respx.mock
@pytest.mark.asyncio
async def test_get_zbf_zone(mock_client):
    from unifi_mcp.tools.network.zbf import get_zbf_zone

    fixture = load_fixture("zbf_zones.json")
    respx.get(f"https://192.168.1.1/proxy/network/integration/v1/sites/{SITE_UUID}/firewall/zones/zone001").mock(
        return_value=httpx.Response(200, json={"data": fixture["data"][0]})
    )
    result = await get_zbf_zone(mock_client, zone_id="zone001")
    assert result["name"] == "Internal"
    assert len(result["networks"]) == 2


@respx.mock
@pytest.mark.asyncio
async def test_list_zbf_policies(mock_client):
    from unifi_mcp.tools.network.zbf import list_zbf_policies

    fixture = load_fixture("zbf_policies.json")
    respx.get("https://192.168.1.1/proxy/network/v2/api/site/default/firewall-policies").mock(
        return_value=httpx.Response(200, json=fixture)
    )
    result = await list_zbf_policies(mock_client)
    assert len(result) == 2
    assert result[0]["name"] == "Allow Internal to External"


@respx.mock
@pytest.mark.asyncio
async def test_list_zbf_policies_reads_nested_v2_shape(mock_client):
    """Live 10.6.106 v2 policies nest zone ids under source/destination and carry
    hit counters; the flat source_zone_id keys do not exist."""
    from unifi_mcp.tools.network.zbf import list_zbf_policies

    respx.get("https://192.168.1.1/proxy/network/v2/api/site/default/firewall-policies").mock(
        return_value=httpx.Response(200, json=load_fixture("zbf_policies_v2_live.json"))
    )
    result = await list_zbf_policies(mock_client)
    block, allow_all = result
    assert block["source_zone_id"] == "bbbbbbbbbbbbbbbbbbbb0001"
    assert block["destination_zone_id"] == "bbbbbbbbbbbbbbbbbbbb0002"
    assert block["hits"] == 305
    assert block["last_hit"] == 1792664816604
    assert block["logging"] is True
    assert block["predefined"] is False
    assert allow_all["hits"] == 0
    assert allow_all["last_hit"] is None
    assert allow_all["predefined"] is True


@respx.mock
@pytest.mark.asyncio
async def test_list_zbf_policies_tolerates_malformed_side(mock_client):
    from unifi_mcp.tools.network.zbf import list_zbf_policies

    respx.get("https://192.168.1.1/proxy/network/v2/api/site/default/firewall-policies").mock(
        return_value=httpx.Response(200, json=[{"_id": "x", "name": "odd", "source": "ANY", "destination": None}])
    )
    result = await list_zbf_policies(mock_client)
    assert result[0]["source_zone_id"] == ""
    assert result[0]["destination_zone_id"] == ""


@respx.mock
@pytest.mark.asyncio
async def test_create_zbf_policy_preview(mock_client):
    from unifi_mcp.tools.network.zbf import create_zbf_policy

    result = await create_zbf_policy(
        mock_client,
        name="Test Policy",
        source_zone_id="zone001",
        destination_zone_id="zone002",
        action="ALLOW",
        confirm=False,
    )
    assert result["preview"] is True
    assert result["action"] == "create_zbf_policy"


@respx.mock
@pytest.mark.asyncio
async def test_create_zbf_policy_confirmed(mock_client):
    from unifi_mcp.tools.network.zbf import create_zbf_policy

    respx.post("https://192.168.1.1/proxy/network/v2/api/site/default/firewall-policies").mock(
        return_value=httpx.Response(200, json={"data": {"_id": "pol_new", "name": "Test Policy"}})
    )
    result = await create_zbf_policy(
        mock_client,
        name="Test Policy",
        source_zone_id="zone001",
        destination_zone_id="zone002",
        action="ALLOW",
        confirm=True,
    )
    assert result["executed"] is True


@respx.mock
@pytest.mark.asyncio
async def test_update_zbf_policy_preview(mock_client):
    """Preview reports the pending update and performs no network write."""
    from unifi_mcp.tools.network.zbf import update_zbf_policy

    policy_id = "64b7f3c2e4a6b8c0d2e4f6a8"
    updates = {"action": "BLOCK", "enabled": False, "logging": True}
    route = respx.put(
        f"https://192.168.1.1/proxy/network/v2/api/site/default/firewall-policies/{policy_id}"
    ).mock(return_value=httpx.Response(200, json={"data": {"_id": policy_id}}))

    result = await update_zbf_policy(
        mock_client, policy_id=policy_id, updates=updates, confirm=False
    )

    assert result["preview"] is True
    assert result["action"] == "update_zbf_policy"
    assert result["policy_id"] == policy_id
    assert result["updates"] == updates
    assert "confirm=True" in result["message"]
    assert route.called is False


@respx.mock
@pytest.mark.asyncio
async def test_update_zbf_policy_confirmed(mock_client, monkeypatch):
    """Confirm PUTs the updates to the v2 policy endpoint and invalidates the zbf cache."""
    from unifi_mcp.tools.network.zbf import update_zbf_policy

    invalidated = []
    monkeypatch.setattr(mock_client, "invalidate_cache", invalidated.append)
    policy_id = "64b7f3c2e4a6b8c0d2e4f6a8"
    updates = {"action": "BLOCK", "enabled": False, "logging": True}
    expected_url = (
        f"https://192.168.1.1/proxy/network/v2/api/site/default/firewall-policies/{policy_id}"
    )
    seen = {}

    def on_put(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"data": {"_id": policy_id, **updates}})

    route = respx.put(expected_url).mock(side_effect=on_put)
    result = await update_zbf_policy(
        mock_client, policy_id=policy_id, updates=updates, confirm=True
    )

    assert result["executed"] is True
    assert result["action"] == "update_zbf_policy"
    assert result["response"]["data"]["_id"] == policy_id
    assert route.called is True
    assert seen["url"] == expected_url
    assert seen["body"] == updates
    assert invalidated == ["zbf"]


@respx.mock
@pytest.mark.asyncio
async def test_delete_zbf_policy_preview(mock_client):
    from unifi_mcp.tools.network.zbf import delete_zbf_policy

    result = await delete_zbf_policy(mock_client, policy_id="pol001", confirm=False)
    assert result["preview"] is True
    assert result["action"] == "delete_zbf_policy"


@respx.mock
@pytest.mark.asyncio
async def test_delete_zbf_policy_confirmed(mock_client, monkeypatch):
    """Confirm DELETEs the v2 policy endpoint and invalidates the zbf cache."""
    from unifi_mcp.tools.network.zbf import delete_zbf_policy

    invalidated = []
    monkeypatch.setattr(mock_client, "invalidate_cache", invalidated.append)
    policy_id = "64b7f3c2e4a6b8c0d2e4f6a8"
    expected_url = (
        f"https://192.168.1.1/proxy/network/v2/api/site/default/firewall-policies/{policy_id}"
    )
    seen = {}

    def on_delete(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"data": {"_id": policy_id, "deleted": True}})

    route = respx.delete(expected_url).mock(side_effect=on_delete)
    result = await delete_zbf_policy(mock_client, policy_id=policy_id, confirm=True)

    assert result["executed"] is True
    assert result["action"] == "delete_zbf_policy"
    assert result["response"]["data"]["deleted"] is True
    assert route.called is True
    assert seen["url"] == expected_url
    assert invalidated == ["zbf"]


def test_zbf_tools_list():
    from unifi_mcp.tools.network.zbf import TOOLS
    assert len(TOOLS) == 6
