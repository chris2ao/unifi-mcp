"""Client fixed-IP (DHCP) reservations and forgetting known clients.

Legacy controller endpoints (verified on Network 11.0.99):
- GET  /proxy/network/api/s/{site}/rest/user          known clients, online and offline
- PUT  /proxy/network/api/s/{site}/rest/user/{id}     partial update (use_fixedip, fixed_ip)
- GET  /proxy/network/api/s/{site}/stat/sta           clients connected now
- GET  /proxy/network/api/s/{site}/rest/networkconf   networks and their subnets
- POST /proxy/network/api/s/{site}/cmd/stamgr         {"cmd": "forget-sta", "macs": [...]}

A reservation is active only while ``use_fixedip`` is true. The controller keeps
the old ``fixed_ip`` value after a reservation is turned off, so ``fixed_ip`` on
its own means nothing. Network 11 stores no network id on a reservation: the
network is the one whose subnet holds the address.

``forget-sta`` answers ``rc: ok`` whether or not it removed anything, and the
purge can lag, so every confirmed write reads the records back and reports
``verified``.
"""

import asyncio
import hashlib
import ipaddress
import json
import time

from unifi_mcp.auth.client import UnifiClient
from unifi_mcp.errors import ErrorCategory, UnifiError
from unifi_mcp.safety import params_hash
from unifi_mcp.validation import check_id, check_mac, clean_text, normalize_mac, validation_error

GROUP = "core"

TIER2_TOOLS = {
    "set_client_fixed_ip": "clients",
    "forget_client": "clients",
}

_USERS = "/proxy/network/api/s/{site}/rest/user"
_ONLINE = "/proxy/network/api/s/{site}/stat/sta"
_NETWORKS = "/proxy/network/api/s/{site}/rest/networkconf"
_STAMGR = "/proxy/network/api/s/{site}/cmd/stamgr"
_CACHE = "clients"

_MAX_FORGET = 20
# Network purposes whose subnet can hold a client reservation (not WAN or VPN).
_LAN_PURPOSES = ("corporate", "guest")
# Seconds to wait between read-backs while the controller purges forgotten clients.
_SETTLE_DELAYS: tuple[float, ...] = (1.0, 2.0, 3.0)
_DEFAULT_PREVIEW_TTL_SECONDS = 600.0

# (tool, params hash) -> (fingerprint of the state the preview was based on, monotonic time)
_previewed: dict[tuple[str, str], tuple[str, float]] = {}


# --- reads -------------------------------------------------------------------

def _items(response, endpoint: str) -> list[dict]:
    """The rows of a list response. Raises UNEXPECTED_RESPONSE for any other shape.

    These reads guard irreversible writes (an empty online list would make every
    client look offline), so a malformed answer must fail closed, not read as empty.
    """
    rows = response.get("data") if isinstance(response, dict) else response
    if not isinstance(rows, list):
        raise UnifiError(ErrorCategory.UNEXPECTED_RESPONSE,
                         "The console returned no client list, so nothing was changed.", endpoint)
    return [r for r in rows if isinstance(r, dict)]


async def _fetch_users(client: UnifiClient) -> list[dict]:
    client.invalidate_cache(_CACHE)
    return _items(await client.get(_USERS), _USERS)


async def _online_macs(client: UnifiClient) -> set[str]:
    return {str(r.get("mac", "")).lower() for r in _items(await client.get(_ONLINE), _ONLINE)}


async def _lan_networks(client: UnifiClient) -> list[dict]:
    out = []
    for net in _items(await client.get(_NETWORKS, cache_category="networks", cache_ttl=30.0), _NETWORKS):
        if net.get("purpose") not in _LAN_PURPOSES or net.get("enabled") is False:
            continue
        try:
            iface = ipaddress.ip_interface(str(net.get("ip_subnet", "")))
        except ValueError:
            continue
        if iface.version == 4:
            out.append({"id": net.get("_id", ""), "name": clean_text(net.get("name")), "iface": iface})
    return out


def _network_for(ip: ipaddress.IPv4Address, networks: list[dict]) -> dict | None:
    return next((n for n in networks if ip in n["iface"].network), None)


def _find_user(rows: list[dict], mac: str) -> dict | None:
    return next((r for r in rows if str(r.get("mac", "")).lower() == mac), None)


def _is_reserved(row: dict) -> bool:
    return row.get("use_fixedip") is True and bool(row.get("fixed_ip"))


def _dns_record(row: dict) -> str:
    return clean_text(row.get("local_dns_record")) if row.get("local_dns_record_enabled") else ""


def _summary(row: dict) -> dict:
    return {
        "id": row.get("_id", ""),
        "mac": str(row.get("mac", "")).lower(),
        "hostname": clean_text(row.get("hostname")),
        "name": clean_text(row.get("name")),
        "fixed_ip": row.get("fixed_ip") if _is_reserved(row) else None,
        "local_dns_record": _dns_record(row),
        "blocked": row.get("blocked") is True,
        "last_seen": row.get("last_seen"),
    }


def _ip_key(value) -> tuple[int, int]:
    try:
        return (0, int(ipaddress.ip_address(str(value))))
    except ValueError:
        return (1, 0)


async def list_fixed_ip_clients(client: UnifiClient) -> list[dict] | dict:
    """List every client with an active fixed-IP (DHCP) reservation, sorted by address.

    Returns mac, id, hostname, name, fixed_ip, network (the LAN whose subnet holds
    the address), online, local_dns_record (empty unless enabled) and last_seen.
    Records whose reservation was turned off still carry their old fixed_ip; they
    are not listed.
    """
    try:
        rows = await _fetch_users(client)
        online = await _online_macs(client)
        networks = await _lan_networks(client)
    except UnifiError as e:
        return e.to_dict()
    out = []
    for row in rows:
        if not _is_reserved(row):
            continue
        summary = _summary(row)
        try:
            net = _network_for(ipaddress.IPv4Address(str(row["fixed_ip"])), networks)
        except ValueError:
            net = None
        out.append({**summary, "network": net["name"] if net else "", "online": summary["mac"] in online})
    return sorted(out, key=lambda r: _ip_key(r["fixed_ip"]))


# --- preview bookkeeping -----------------------------------------------------

def _fingerprint(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _ttl(client: UnifiClient) -> float:
    config = getattr(client, "config", None)
    return float(getattr(config, "unifi_preview_ttl_seconds", _DEFAULT_PREVIEW_TTL_SECONDS))


def _remember_preview(client: UnifiClient, tool: str, params: dict, payload) -> None:
    now, ttl = time.monotonic(), _ttl(client)
    for key in [k for k, (_, seen) in _previewed.items() if now - seen > ttl]:
        del _previewed[key]
    _previewed[(tool, params_hash(params))] = (_fingerprint(payload), now)


def _check_preview(client: UnifiClient, tool: str, params: dict, payload) -> dict | None:
    """PREVIEW_REQUIRED without a live preview of this exact call; CONFLICT if the records changed since."""
    entry = _previewed.pop((tool, params_hash(params)), None)
    if entry is None or time.monotonic() - entry[1] > _ttl(client):
        return {
            "error": True, "category": "PREVIEW_REQUIRED",
            "message": f"No current preview of this exact {tool} call. Call it with confirm=False, "
                       "check the result, then repeat the same arguments with confirm=True.",
        }
    if entry[0] != _fingerprint(payload):
        return {
            "error": True, "category": "CONFLICT",
            "message": "The client records changed after the preview, so this call would act on "
                       "something different from what was previewed. Preview again before confirming.",
        }
    return None


def _not_found(message: str) -> dict:
    return {"error": True, "category": str(ErrorCategory.NOT_FOUND), "message": message, "endpoint": _USERS}


def _state(row: dict) -> dict:
    """The fields a reservation change depends on, used for the preview fingerprint."""
    keys = ("_id", "mac", "use_fixedip", "fixed_ip", "local_dns_record_enabled", "local_dns_record",
            "last_connection_network_id", "blocked")
    return {k: row.get(k) for k in keys}


# --- set_client_fixed_ip -----------------------------------------------------

def _parse_ip(value) -> tuple[ipaddress.IPv4Address | None, dict | None]:
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, validation_error("fixed_ip must be an IPv4 address string like 192.168.1.50, or null to clear.")
    try:
        return ipaddress.IPv4Address(value.strip()), None
    except ValueError:
        return None, validation_error(f"fixed_ip must be a single IPv4 address like 192.168.1.50. Got: {value!r}.")


def _check_address(ip: ipaddress.IPv4Address, row: dict, rows: list[dict], networks: list[dict]) -> tuple[dict | None, dict | None]:
    """Return (network, error) for a new reservation of ip on the client in row."""
    net = _network_for(ip, networks)
    if net is None:
        return None, validation_error(f"{ip} is not inside any LAN subnet on this site. Use list_networks.")
    iface = net["iface"]
    if ip in (iface.network.network_address, iface.network.broadcast_address, iface.ip):
        return None, validation_error(
            f"{ip} is the network, broadcast or gateway address of {net['name']} ({iface.network}).")
    holder = next((r for r in rows if _is_reserved(r) and str(r.get("fixed_ip")) == str(ip)
                   and str(r.get("mac", "")).lower() != str(row.get("mac", "")).lower()), None)
    if holder:
        return None, validation_error(
            f"{ip} is already reserved for {str(holder.get('mac', '')).lower()} "
            f"({clean_text(holder.get('hostname')) or 'no hostname'}). Clear that reservation first.")
    last_net = row.get("last_connection_network_id")
    if not last_net:
        return None, validation_error(
            "The console has no record of which network this client last connected on, so the "
            "reservation cannot be checked against it. Set it in the UniFi UI instead.")
    if last_net != net["id"]:
        current = next((n["name"] for n in networks if n["id"] == last_net), last_net)
        return None, validation_error(
            f"{ip} is in {net['name']}, but this client last connected on {current}. Reserving an address "
            "on another network needs a network override, which this tool does not set.")
    return net, None


def _reservation_change(row: dict, ip: ipaddress.IPv4Address | None) -> tuple[dict | None, str | None]:
    """Return (body, nothing_to_do_message)."""
    if ip is None:
        if row.get("use_fixedip") is not True:
            return None, "The client has no fixed IP reservation, so there is nothing to clear."
        return {"use_fixedip": False}, None
    if _is_reserved(row) and str(row.get("fixed_ip")) == str(ip):
        return None, f"The client is already reserved at {ip}."
    return {"use_fixedip": True, "fixed_ip": str(ip)}, None


def _impact(row: dict, body: dict, online: bool) -> str:
    parts = []
    if body.get("use_fixedip") is False:
        parts.append(f"The address {row.get('fixed_ip')} is released; the client gets a pool address at its next DHCP request.")
        if _dns_record(row):
            parts.append(f"The client has a local DNS record ({_dns_record(row)}) that points at the reserved address.")
    else:
        parts.append(f"The client gets {body['fixed_ip']} at its next DHCP request.")
    if online:
        parts.append("It is online now, so the change takes effect when its lease renews or it reconnects.")
    return " ".join(parts)


async def _verify_fields(client: UnifiClient, mac: str, intended: dict) -> dict:
    saved_row = _find_user(await _fetch_users(client), mac) or {}
    saved = {k: (saved_row.get(k) is True) if k == "use_fixedip" else saved_row.get(k) for k in intended}
    mismatches = {k: {"intended": v, "saved": saved[k]} for k, v in intended.items() if saved[k] != v}
    return {"saved": saved, "verified": not mismatches, **({"mismatches": mismatches} if mismatches else {})}


_UNKNOWN_OUTCOME = ("The request may have reached the console. Check the client with "
                    "list_fixed_ip_clients or list_all_clients before retrying.")


def _write_failed(e: UnifiError) -> dict:
    return {**e.to_dict(), "executed": None, "message": f"{e.message} {_UNKNOWN_OUTCOME}"}


def _readback_failed(result: dict, e: UnifiError) -> dict:
    return {**result, "verified": None,
            "message": f"The write was accepted but reading it back failed ({e.message}). {_UNKNOWN_OUTCOME}"}


async def _apply_fixed_ip(client: UnifiClient, row: dict, mac: str, body: dict) -> dict:
    err = check_id(row.get("_id"), "_id")
    if err:
        return err
    try:
        response = await client.put(f"/proxy/network/api/s/{{site}}/rest/user/{row['_id']}", json=body)
    except UnifiError as e:
        return _write_failed(e)
    client.invalidate_cache(_CACHE)
    result = {"executed": True, "action": "set_client_fixed_ip", "mac": mac, "response": response}
    try:
        check = await _verify_fields(client, mac, body)
    except UnifiError as e:
        return _readback_failed(result, e)
    if not check["verified"]:
        check["message"] = ("The console accepted the request but the record does not show the change. "
                            "Check it with list_fixed_ip_clients.")
    return {**result, **check}


async def set_client_fixed_ip(
    client: UnifiClient, mac: str, fixed_ip: str | None = None, confirm: bool = False,
) -> dict:
    """Set or clear a client's fixed-IP (DHCP) reservation. Requires confirm=True after previewing.

    `mac` is the client MAC (online or offline). `fixed_ip` is an IPv4 address in
    the LAN the client last connected on, or null to clear the reservation.
    Refuses an address held by another client's active reservation, and the
    network, broadcast or gateway address. The confirmed write is read back and
    reported as `verified`, with `mismatches` when the console saved something else.
    """
    err = check_mac(mac)
    ip, ip_err = _parse_ip(fixed_ip)
    if err or ip_err:
        return err or ip_err
    norm = normalize_mac(mac)
    params = {"mac": norm, "fixed_ip": str(ip) if ip is not None else None}
    try:
        rows = await _fetch_users(client)
        row = _find_user(rows, norm)
        if row is None:
            return _not_found(f"No known client with MAC {norm}.")
        body, nothing = _reservation_change(row, ip)
        if nothing:
            return {"executed": False, "action": "set_client_fixed_ip", "mac": norm, "message": nothing}
        net = None
        if ip is not None:
            net, err = _check_address(ip, row, rows, await _lan_networks(client))
            if err:
                return err
        online = norm in await _online_macs(client)
    except UnifiError as e:
        return e.to_dict()
    state = {"row": _state(row), "body": body}
    if confirm:
        return (_check_preview(client, "set_client_fixed_ip", params, state)
                or await _apply_fixed_ip(client, row, norm, body))
    _remember_preview(client, "set_client_fixed_ip", params, state)
    target = f"reserve {body['fixed_ip']} for" if ip is not None else "clear the fixed IP of"
    return {
        "preview": True, "action": "set_client_fixed_ip", "mac": norm,
        "client": _summary(row), "online": online,
        "before": {"use_fixedip": row.get("use_fixedip") is True, "fixed_ip": row.get("fixed_ip")},
        "after": body, **({"network": net["name"]} if net else {}),
        "impact": _impact(row, body, online),
        "message": f"Will {target} {norm}. Call again with confirm=True to execute.",
    }


# --- forget_client -----------------------------------------------------------

def _parse_macs(macs) -> tuple[list[str], dict | None]:
    values = [macs] if isinstance(macs, str) else macs
    if not isinstance(values, list) or not values:
        return [], validation_error("macs must be a MAC address or a non-empty list of them.")
    for value in values:
        err = check_mac(value, "macs")
        if err:
            return [], err
    unique = list(dict.fromkeys(normalize_mac(v) for v in values))
    if len(unique) > _MAX_FORGET:
        return [], validation_error(f"At most {_MAX_FORGET} clients can be forgotten in one call.")
    return unique, None


async def _settle_remaining(client: UnifiClient, macs: list[str]) -> list[str]:
    remaining = macs
    for delay in (None, *_SETTLE_DELAYS):
        if delay:
            await asyncio.sleep(delay)
        rows = await _fetch_users(client)
        remaining = [m for m in macs if _find_user(rows, m) is not None]
        if not remaining:
            break
    return remaining


async def _apply_forget(client: UnifiClient, wanted: list[str]) -> dict:
    try:
        response = await client.post(_STAMGR, json={"cmd": "forget-sta", "macs": wanted})
    except UnifiError as e:
        return _write_failed(e)
    client.invalidate_cache(_CACHE)
    result = {"executed": True, "action": "forget_client", "macs": wanted, "response": response}
    try:
        remaining = await _settle_remaining(client, wanted)
    except UnifiError as e:
        return _readback_failed(result, e)
    result = {**result, "remaining": remaining, "verified": not remaining}
    if remaining:
        result["message"] = ("The console accepted the request but still lists "
                             f"{', '.join(remaining)}. It may still be purging; check list_all_clients "
                             "in a minute before retrying.")
    return result


async def forget_client(
    client: UnifiClient, macs: list[str] | str, include_blocked: bool = False, confirm: bool = False,
) -> dict:
    """Forget offline clients: delete their known-client records. Irreversible; requires confirm=True after previewing.

    `macs` is one MAC or a list of up to 20. Every MAC must be a known client
    (nothing is sent otherwise) and none may be online. Forgetting removes the
    client's name, notes, fixed-IP reservation, block and history; a forgotten
    device that comes back shows up as a new, unblocked client. Blocked clients
    are refused unless `include_blocked=True`. The records are read back
    afterwards and any still listed are reported in `remaining`.
    """
    wanted, err = _parse_macs(macs)
    if err:
        return err
    if not isinstance(include_blocked, bool):
        return validation_error("include_blocked must be a boolean.")
    params = {"macs": wanted, "include_blocked": include_blocked}
    try:
        rows = await _fetch_users(client)
        found = [_find_user(rows, m) for m in wanted]
        unknown = [m for m, r in zip(wanted, found) if r is None]
        if unknown:
            return _not_found(f"No known client for {', '.join(unknown)}. Nothing was sent.")
        online = sorted(set(wanted) & await _online_macs(client))
    except UnifiError as e:
        return e.to_dict()
    if online:
        return validation_error(f"{', '.join(online)} is online. Only offline clients can be forgotten.")
    blocked = [m for m, r in zip(wanted, found) if r.get("blocked") is True]
    if blocked and not include_blocked:
        return validation_error(
            f"{', '.join(blocked)} is blocked. Forgetting a client also removes its block, so a blocked "
            "device that returns can connect. Pass include_blocked=True to forget it anyway.")
    state = [_state(r) for r in found]
    if not confirm:
        _remember_preview(client, "forget_client", params, state)
        summaries = [_summary(r) for r in found]
        reserved = [f"{s['mac']} ({s['fixed_ip']})" for s in summaries if s["fixed_ip"]]
        impact = ("Removes each client's record: name, notes, fixed-IP reservation and history. "
                  "This cannot be undone; a forgotten device that returns appears as a new client.")
        if reserved:
            impact += f" Reservations released: {', '.join(reserved)}."
        if blocked:
            impact += f" Blocks removed: {', '.join(blocked)}."
        return {
            "preview": True, "action": "forget_client", "clients": summaries, "impact": impact,
            "message": f"Will forget {len(wanted)} client(s). Call again with confirm=True to execute.",
        }
    return _check_preview(client, "forget_client", params, state) or await _apply_forget(client, wanted)


TOOLS = [list_fixed_ip_clients, set_client_fixed_ip, forget_client]
