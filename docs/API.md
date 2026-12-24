# API Reference

Complete tool reference for chris2ao-unifi-mcp. All tools are async and accept a `UnifiClient` instance as their first parameter (injected automatically by the server).

Tools marked with **(Tier 2)** use the preview-confirm pattern: call with `confirm=False` (default) to preview, then `confirm=True` to execute.

---

## Utility Tools (Always Available)

These 8 tools are registered at server startup, before any product loader is called.

### load_network_tools

Load UniFi Network tools, optionally only some groups.

- **Parameters:** `groups: list[str] | None = None`
- **Groups:** `core` (system, devices, clients, networks, WiFi, topology, backups, hotspot, port profiles, lookups), `security` (firewall, zone-based firewall, DNS policies, traffic matching lists, MAC ACL, RADIUS, port forwarding, traffic rules, QoS, VPN, webhooks) and `insights` (DPI, traffic flows, dashboard summary, speed tests, WAN status, routing, site insights).
- **Group syntax:** names may be passed bare (`"core"`), with the product prefix (`"network:core"`), or as `"all"`. Omit `groups` to use `UNIFI_TOOL_GROUPS`, or to load every group when that is unset.
- **Incremental:** calling again with more groups registers only the new tools; reloading a loaded group is a no-op. An unknown group returns an `Unknown ... Available: ...` message and registers nothing.
- **Returns:** `str` (summary of registered tools, or message if product not detected)

### load_protect_tools

Load UniFi Protect tools, optionally only some groups.

- **Parameters:** `groups: list[str] | None = None`
- **Groups:** `cameras` (cameras, camera controls, live views and viewers, live events), `devices` (NVRs, accessories) and `security` (Alarm Manager).
- **Behavior:** same group syntax and incremental loading as `load_network_tools`.
- **Returns:** `str`

### load_access_tools

Load UniFi Access tools (door control, NFC/PIN credentials, visitor passes, access policies).

- **Parameters:** None
- **Returns:** `str`

### load_cloud_tools

Register the optional read-only UniFi Site Manager (cloud) tools. See [Site Manager (cloud)](#site-manager-cloud-9-tools).

- **Parameters:** None
- **Requires:** `UNIFI_CLOUD_API_KEY` (a unifi.ui.com cloud key, separate from `UNIFI_API_KEY`); optional `UNIFI_CLOUD_BASE_URL` (https on `ui.com` only). Without the key it returns setup instructions and registers nothing.
- **Behavior:** idempotent; a second call reports the tools are already loaded. Cloud tools are not part of `list_tool_groups`.
- **Returns:** `str`

### list_tool_groups

List the tool groups each product loader can register: group name, modules, tool count, and whether it is loaded. Does not contact the console.

- **Parameters:** None
- **Returns:** `dict` with the per-product group report, `default_groups` (the `UNIFI_TOOL_GROUPS` value, or `"all"`), and a `usage` hint

### get_auth_report

Get the auth discovery report showing API key success/failure per endpoint.

- **Parameters:** None
- **Returns:** `dict` with keys: `summary`, `auth_failures`, `full_log`

### get_server_info

Get server status: package version, console, site, preview TTL, loaded products and groups, and console firmware drift.

- **Parameters:** None
- **Returns:** `dict` with keys: `server`, `version` (the installed package version), `console`, `site`, `preview_ttl_seconds`, `products` (loaded tools and groups per product), `console_versions` (Network and Protect versions the console reports, `null` when unknown), `verified_versions` (the versions this server was tested against: Network 11.0.99, Protect 7.3.74), `drift` (products whose major.minor differs from the verified version) and `drift_hint`. Version lookups are best effort and never fail the call.

### get_mutation_log

Get the audit log of confirmed Tier 2 changes made in this server session, oldest first.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: `tool`, `params` (secret-looking values masked as `***`), result summary, UTC timestamp. In memory only; resets when the server restarts.

---

## Devices (16 tools)

Module: `tools/network/devices.py`

### list_devices

List all network devices (APs, switches, gateways) with status and stats.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, mac, name, model, type, ip, version, upgradable, state, adopted, uptime, uptime_human, clients, tx_bytes, tx_human, rx_bytes, rx_human

### get_device

Get detailed information for a specific device by MAC address.

- **Parameters:** `mac: str`
- **Returns:** `dict` (same fields as list_devices)

### restart_device **(Tier 2)**

Restart a network device.

- **Parameters:** `mac: str`, `confirm: bool = False`
- **Returns:** `dict` (preview or execution result)

### adopt_device **(Tier 2)**

Adopt a new device into the network.

- **Parameters:** `mac: str`, `confirm: bool = False`
- **Returns:** `dict`

### forget_device **(Tier 2)**

Remove a device from the network.

- **Parameters:** `mac: str`, `confirm: bool = False`
- **Returns:** `dict`

### locate_device

Toggle the locate LED on a device.

- **Parameters:** `mac: str`, `enabled: bool = True`
- **Returns:** `dict`

### rf_scan **(Tier 2)**

Trigger an RF environment scan on an AP. Briefly disrupts wireless service.

- **Parameters:** `mac: str`, `confirm: bool = False`
- **Returns:** `dict`

### upgrade_firmware **(Tier 2)**

Upgrade device firmware to the latest version. Device will restart.

- **Parameters:** `mac: str`, `confirm: bool = False`
- **Returns:** `dict`

### rename_device

Rename a device (cosmetic change).

- **Parameters:** `device_id: str`, `name: str`
- **Returns:** `dict`

### get_device_stats

Get detailed statistics for a device (CPU, memory, throughput).

- **Parameters:** `mac: str`
- **Returns:** `dict` with keys: mac, name, cpu_usage, mem_usage, uptime, uptime_human, clients, tx_bytes, tx_human, rx_bytes, rx_human

### get_device_ports

Get port status for a switch device.

- **Parameters:** `mac: str`
- **Returns:** `list[dict]` with keys: port, name, enabled, speed, is_uplink, poe_mode, poe_power

### get_device_uplinks

Get uplink information for a device.

- **Parameters:** `mac: str`
- **Returns:** `dict` with keys: mac, name, uplink_mac, uplink_device_name, type, speed

Module: `tools/network/device_ops.py`

The official Integration API device tools. Device arguments accept the Integration API device UUID or a MAC address.

### get_device_statistics

Get latest live statistics for one adopted device (Integration API).

Use for health checks: uptime, CPU %, memory %, load averages, uplink tx/rx rate (bits per second) and per-radio retry %. `device` is the Integration device id or the MAC address.

- **Parameters:** `device: str`
- **Returns:** `dict`

### get_device_details_v1

Get Integration API details for one adopted device.

Returns features (switching, accessPoint), ports (state, speed, PoE), radios, firmware version and update flag, and provisioning timestamps. `device` is the Integration device id or the MAC address. Each radio has `wlan_standard`, `frequency_ghz`, `channel`, `channel_width_mhz` and, on Network 11+, `tx_power_mode` (`AUTO`, `CUSTOM`, `DISABLED`, `HIGH`, `LOW` or `MEDIUM`; `null` on 10.x). Network 11 also reports 802.11ah radios at 0.9 GHz.

- **Parameters:** `device: str`
- **Returns:** `dict`

### list_pending_devices

List devices waiting to be adopted (Integration API, console-wide).

- **Parameters:** None
- **Returns:** `list[dict]`

### power_cycle_port **(Tier 2)**

Power cycle (PoE off then on) one switch port to reboot the device on it.

Use to recover a hung camera, AP or other PoE device. `device` is the switch's Integration id or MAC; `port_idx` is the 1-based port number. The powered device loses power and reboots. Requires confirm=True after previewing.

- **Parameters:** `device: str`, `port_idx: int`, `confirm: bool = False`
- **Returns:** `dict`

---

## Clients (15 tools)

Modules: `tools/network/clients.py`; the reservation and forget tools are in `tools/network/client_reservations.py`

### list_clients

List all currently connected (active) clients.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, mac, hostname, ip, name, network, is_wired, is_guest, essid, ap_mac, uptime, uptime_human, tx_bytes, tx_human, rx_bytes, rx_human, wired_tx_bytes, wired_rx_bytes, signal, satisfaction, blocked. `essid` (SSID) and `ap_mac` are empty strings for wired clients.

### get_client

Get details for a specific client by MAC address.

- **Parameters:** `mac: str`
- **Returns:** `dict` (same fields as list_clients)

### block_client **(Tier 2)**

Block a client from the network.

- **Parameters:** `mac: str`, `confirm: bool = False`
- **Returns:** `dict`

### unblock_client **(Tier 2)**

Unblock a previously blocked client.

- **Parameters:** `mac: str`, `confirm: bool = False`
- **Returns:** `dict`

### reconnect_client

Force a client to reconnect (kick and rejoin). Non-destructive.

- **Parameters:** `mac: str`
- **Returns:** `dict`

### set_client_alias

Set a friendly name (alias) for a client. Cosmetic change.

- **Parameters:** `client_id: str`, `name: str`
- **Returns:** `dict`

### list_all_clients

List all known clients (historical, including offline).

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, mac, hostname, name

### get_client_history

Get hourly usage history for a client.

- **Parameters:** `mac: str`
- **Returns:** `list[dict]` (raw hourly report data with rx_bytes, tx_bytes)

### list_recent_clients

List known clients seen recently, including offline ones, newest first (legacy `clients/history`).

- **Parameters:** `limit: int = 100` (1 to 1000, applied client-side), `hours: int | None = None` (1 to 8760; omit for every known client, sent as `withinHours=0`)
- **Returns:** `list[dict]` with keys: id (legacy user id), mac, name, hostname, type, is_wired, is_guest, blocked, first_seen, last_seen (epoch seconds), last_ip, last_network, last_network_id, last_uplink_mac, last_uplink_name. A validation problem returns a single error dict.

### get_client_v1

Get a client from the official Integration API.

- **Parameters:** `client_ref: str` (Integration UUID or MAC)
- **Returns:** `dict` with id, name, type (WIRED, WIRELESS, VPN, TELEPORT), mac, ip, connected_at, uplink_device_id, access_type (GUEST or DEFAULT), authorized, authorization, and `details` for extra fields. A MAC lookup is verified against the returned `macAddress`. Unknown clients return `NOT_FOUND`.

### authorize_guest **(Tier 2)**

Authorize a guest client (guest portal bypass).

- **Parameters:** `client_ref: str`, `minutes: int | None` (1 to 1,000,000), `data_limit_mb: int | None` (1 to 1,048,576), `rx_kbps: int | None` and `tx_kbps: int | None` (2 to 100,000), `confirm: bool = False`
- **Behavior:** the client must be a guest. Re-authorizing replaces the active authorization and resets traffic counters; the preview adds an `impact` line when the guest is already authorized.
- **Returns:** `dict` (`executed`, `action`, `client_id`, `response`)

### unauthorize_guest **(Tier 2)**

Revoke a guest's access and disconnect the client.

- **Parameters:** `client_ref: str`, `confirm: bool = False`
- **Behavior:** when the guest is not authorized it returns `executed: false` with an explanatory message instead of a preview.
- **Returns:** `dict`

### list_fixed_ip_clients

List clients with an active fixed-IP (DHCP) reservation, sorted by address.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, mac, hostname, name, fixed_ip, network (the LAN whose subnet holds the address), online, local_dns_record (empty unless enabled), last_seen
- **Behavior:** only records with `use_fixedip` true are listed. The controller keeps the old `fixed_ip` after a reservation is turned off, so those records are left out.

### set_client_fixed_ip **(Tier 2)**

Set or clear a client's fixed-IP reservation.

- **Parameters:** `mac: str` (online or offline client), `fixed_ip: str | None` (IPv4 address, or null to clear), `confirm: bool = False`
- **Behavior:** the address must be inside the LAN the client last connected on, and not its network, broadcast or gateway address. An address held by another active reservation is refused. Sends a partial `PUT rest/user/{id}` with `use_fixedip` (and `fixed_ip` when setting). The client must have a last-connected network on record. The preview shows `before`, `after`, `network` and an `impact` line (lease timing for online clients, and any local DNS record that points at a released address). Returns `executed: false` when there is nothing to change. Confirm returns `CONFLICT` if the record changed after the preview.
- **Returns:** `dict` (`executed`, `action`, `mac`, `response`, `saved`, `verified`, and `mismatches` when the console saved something else)

### forget_client **(Tier 2)**

Forget offline clients: delete their known-client records.

- **Parameters:** `macs: list[str] | str` (1 to 20 MACs), `include_blocked: bool = False`, `confirm: bool = False`
- **Behavior:** every MAC must be a known client and none may be online; otherwise nothing is sent. Forgetting also removes a block, so blocked clients are refused unless `include_blocked=True`, and the preview lists the blocks it removes. Sends one `cmd/stamgr` request `{"cmd": "forget-sta", "macs": [...]}`. Forgetting removes the client's name, notes, fixed-IP reservation, block and history, and cannot be undone. The console answers `rc: ok` whether or not it removed anything, so the records are read back, with a short settle wait while the console purges them. Confirm returns `CONFLICT` if a record changed after the preview.
- **Returns:** `dict` (`executed`, `action`, `macs`, `response`, `remaining`, `verified`). Both write tools return `verified: null` when the write was accepted but the read-back failed, and an error with `executed: null` when the write itself failed in a way that may still have reached the console.

---

## Networks/VLANs (7 tools)

Module: `tools/network/networks.py`

### list_networks

List all configured networks/VLANs.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, purpose, subnet, vlan_enabled, vlan, dhcpd_enabled, dhcpd_start, dhcpd_stop, domain_name, networkgroup

### get_network

Get details for a specific network by ID.

- **Parameters:** `network_id: str`
- **Returns:** `dict` (same fields as list_networks)

### create_network **(Tier 2)**

Create a new network/VLAN.

- **Parameters:** `name: str`, `purpose: str = "corporate"`, `subnet: str = ""`, `vlan: int | None = None`, `dhcpd_enabled: bool = True`, `dhcpd_start: str = ""`, `dhcpd_stop: str = ""`, `domain_name: str = ""`, `confirm: bool = False`
- **Returns:** `dict`

### update_network **(Tier 2)**

Update an existing network.

- **Parameters:** `network_id: str`, `updates: dict`, `confirm: bool = False`
- **Returns:** `dict`

### delete_network **(Tier 2)**

Delete a network. Requires confirm=True after previewing.

The preview lists resources that still reference the network.

- **Parameters:** `network_id: str`, `confirm: bool = False`
- **Returns:** `dict`


### get_dhcp_leases

Get active DHCP leases for a specific network.

- **Parameters:** `network_id: str`
- **Returns:** `list[dict]` with keys: mac, hostname, ip, name

### get_network_references

List what still references a network (devices, clients, WiFi, routes, NAT).

Use before deleting or changing a network. Accepts the Integration network id (UUID) or the legacy network id from list_networks. Output is grouped by resource type with counts and (up to 20) referencing ids.

- **Parameters:** `network_id: str`
- **Returns:** `dict`

---

## Legacy Firewall (8 tools)

Module: `tools/network/firewall.py`

### list_firewall_rules

List all legacy firewall rules.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, enabled, action, protocol, src_address, dst_address, dst_port, rule_index, ruleset

### create_firewall_rule **(Tier 2)**

Create a new firewall rule.

- **Parameters:** `name: str`, `action: str`, `protocol: str = "all"`, `ruleset: str = "LAN_IN"`, `src_address: str = ""`, `dst_address: str = ""`, `src_port: str = ""`, `dst_port: str = ""`, `rule_index: int = 2000`, `enabled: bool = True`, `confirm: bool = False`
- **Returns:** `dict`

### update_firewall_rule **(Tier 2)**

Update an existing firewall rule.

- **Parameters:** `rule_id: str`, `updates: dict`, `confirm: bool = False`
- **Returns:** `dict`

### delete_firewall_rule **(Tier 2)**

Delete a firewall rule.

- **Parameters:** `rule_id: str`, `confirm: bool = False`
- **Returns:** `dict`

### reorder_firewall_rules **(Tier 2)**

Change a firewall rule's position by updating its rule_index.

- **Parameters:** `rule_id: str`, `new_index: int`, `confirm: bool = False`
- **Returns:** `dict`

### list_firewall_groups

List all firewall groups (address groups and port groups).

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, group_type, group_members

### create_firewall_group **(Tier 2)**

Create a new firewall group.

- **Parameters:** `name: str`, `group_type: str`, `members: list[str]`, `confirm: bool = False`
- **Returns:** `dict`

### delete_firewall_group **(Tier 2)**

Delete a firewall group.

- **Parameters:** `group_id: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## Zone-Based Firewall (18 tools)

Module: `tools/network/zbf.py`

Requires UniFi Network Application 9.0+. Reference: enuno/unifi-mcp-server.

### list_zbf_zones

List all ZBF firewall zones.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, description, networks

### get_zbf_zone

Get details for a specific ZBF zone.

- **Parameters:** `zone_id: str`
- **Returns:** `dict` (same fields as list_zbf_zones)

### list_zbf_policies

List all ZBF firewall policies (v2 ids) with zones and hit counters.

`hits` and `last_hit` (epoch ms, `null` if never matched) count matches whether or not syslog logging is on, so they are the way to observe a rule before enforcing it. Match a policy created with `create_zbf_policy_v1` by name: no field links v2 ids to Integration UUIDs. Zone ids are v2 ids (read from the nested `source.zone_id` and `destination.zone_id`), not the Integration UUIDs from `list_zbf_zones`.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, source_zone_id, destination_zone_id, action, protocol, enabled, index, predefined, logging, hits, last_hit

### create_zbf_policy **(Tier 2)**

Create a new ZBF firewall policy.

- **Parameters:** `name: str`, `source_zone_id: str`, `destination_zone_id: str`, `action: str = "ALLOW"`, `protocol: str = "all"`, `enabled: bool = True`, `confirm: bool = False`
- **Returns:** `dict`

### update_zbf_policy **(Tier 2)**

Update an existing ZBF policy.

- **Parameters:** `policy_id: str`, `updates: dict`, `confirm: bool = False`
- **Returns:** `dict`

### delete_zbf_policy **(Tier 2)**

Delete a ZBF firewall policy.

- **Parameters:** `policy_id: str`, `confirm: bool = False`
- **Returns:** `dict`

### Official API tools and id types

Modules: `tools/network/zbf_official.py` and `tools/network/zbf_zones_official.py`.

The tools below use the official Integration API (`/firewall/policies`, `/firewall/zones`, spec 11.0.99; first verified on 10.6.106). Policy ids from the Integration API are UUIDs and are **not** the same as the v2 `_id` values returned by `list_zbf_policies` (verified on Network 10.6.106: no overlap across 88 policies). Use `list_zbf_policies_v1` to get Integration ids; every tool below validates ids as UUIDs and returns a `VALIDATION_ERROR` naming the id type needed. Zone ids come from `list_zbf_zones`. Network ids passed to the zone tools may be Integration UUIDs or the legacy ids from `list_networks` (mapped by network name).

### get_zbf_policy

Get one zone-based firewall policy by Integration API id (UUID from list_zbf_policies_v1).

Returns action, source/destination zone and traffic filters, logging, schedule and origin. Do not pass v2 '_id' values from list_zbf_policies; they are a different id type.

- **Parameters:** `policy_id: str`
- **Returns:** `dict`

### list_zbf_policies_v1

List ZBF policies via the official API (all pages), with Integration UUID ids.

Use this to get the policy ids needed by get_zbf_policy, toggle_zbf_policy, set_zbf_policy_logging and reorder_zbf_policies. Optional source_zone_id and destination_zone_id (zone UUIDs from list_zbf_zones) narrow the result; filter is the official API filter expression passed through unchanged. Each policy includes `report_flow_enabled` (Network 11+, whether its traffic feeds flow insights; `null` on 10.x).

- **Parameters:** `source_zone_id: str | None = None`, `destination_zone_id: str | None = None`, `filter: str | None = None`
- **Returns:** `list[dict]`

### toggle_zbf_policy **(Tier 2)**

Enable or disable a ZBF policy by Integration UUID. Requires confirm=True after previewing.

The PATCH endpoint only accepts loggingEnabled, so this reads the policy and sends the merged body with PUT. Every writable field, including Network 11's `reportFlowEnabled`, is carried through unchanged. Disabling a policy can open or close traffic paths between zones immediately. The confirm returns `CONFLICT` if the policy changed after the preview.

- **Parameters:** `policy_id: str`, `enabled: bool`, `confirm: bool = False`
- **Returns:** `dict`

### set_zbf_policy_logging **(Tier 2)**

Turn syslog logging on or off for a ZBF policy (PATCH loggingEnabled). Requires confirm=True after previewing.

policy_id is the Integration UUID from list_zbf_policies_v1. Logging only affects syslog output, not which traffic is allowed.

- **Parameters:** `policy_id: str`, `logging_enabled: bool`, `confirm: bool = False`
- **Returns:** `dict`

### get_zbf_policy_order

Get the user-defined policy order for one source/destination zone pair.

Both ids are zone UUIDs from list_zbf_zones. Returns policy ids (UUIDs) in evaluation order, split into before_system_defined (evaluated ahead of the built-in policies) and after_system_defined.

- **Parameters:** `source_zone_id: str`, `destination_zone_id: str`
- **Returns:** `dict`

### reorder_zbf_policies **(Tier 2)**

Reorder user-defined ZBF policies for a zone pair. Requires confirm=True after previewing.

ordered_policy_ids is the complete desired order of policy UUIDs (from get_zbf_policy_order); it must contain exactly the current set. Without after_system_defined_ids the before/after-system-defined section sizes are kept; pass after_system_defined_ids to set that section explicitly (then ordered_policy_ids is the before-system-defined section).

- **Parameters:** `source_zone_id: str`, `destination_zone_id: str`, `ordered_policy_ids: list[str]`, `after_system_defined_ids: list[str] | None = None`, `confirm: bool = False`
- **Returns:** `dict`

### create_zbf_policy_v1 **(Tier 2)**

Module: `tools/network/zbf_policies_official.py` (bodies built in `zbf_policy_filters.py`).

Create a ZBF policy with IP, network, port, protocol and state matching. Requires confirm=True after previewing. The preview returns the exact request `body`.

- `*_ips` entries are addresses (`192.0.2.10`), subnets with no host bits set (`192.0.2.0/24`) or ranges (`192.0.2.10-192.0.2.20`). Use `*_ips` or `*_network_ids` on a side, not both. Omitting all matchers on a side matches the whole zone.
- `*_ports` entries are numbers or `"start-stop"` ranges and need `protocol` `tcp`, `udp` or `tcp_udp`.
- `protocol`: `all` (default), `tcp_udp`, `tcp`, `udp`, `icmp` (`icmp` needs `ip_version="IPV4"`). `ip_version`: `IPV4`, `IPV4_AND_IPV6` (default), `IPV6`.
- `connection_states`: any of `NEW`, `INVALID`, `ESTABLISHED`, `RELATED`; omit to match all. Use `["NEW", "INVALID"]` on blocks so replies to allowed traffic still flow.
- `allow_return_traffic` only applies to `ALLOW` (passing it with `BLOCK` or `REJECT` is an error). IP entries must match `ip_version` when it is `IPV4` or `IPV6`. Duplicate entries are rejected. The preview adds a `warning` when an `ALLOW` rule matches all traffic between the two zones.
- `logging_enabled` only feeds a remote syslog server; read `hits` from `list_zbf_policies` instead (match the policy by name, since v2 ids differ from Integration UUIDs).
- `report_flow` (Network 11+) sets `reportFlowEnabled`. It is sent only when passed, so the console default applies otherwise.

- **Parameters:** `name: str`, `source_zone_id: str`, `destination_zone_id: str`, `action: str = "ALLOW"`, `allow_return_traffic: bool = False`, `source_ips: list[str] | None = None`, `source_network_ids: list[str] | None = None`, `source_ports: list[int | str] | None = None`, `destination_ips: list[str] | None = None`, `destination_network_ids: list[str] | None = None`, `destination_ports: list[int | str] | None = None`, `protocol: str = "all"`, `ip_version: str = "IPV4_AND_IPV6"`, `connection_states: list[str] | None = None`, `logging_enabled: bool = False`, `enabled: bool = True`, `description: str | None = None`, `report_flow: bool | None = None`, `confirm: bool = False`
- **Returns:** `dict` (preview with `body`, or `executed` with the console response)

### update_zbf_policy_v1 **(Tier 2)**

Change a user-defined ZBF policy by Integration UUID (GET, merge, PUT). Requires confirm=True after previewing.

Only the arguments passed change. Each side merges by part: `*_ips` or `*_network_ids` replace the IP or network matcher, `*_ports` replace the port filter, and parts not passed are kept, so narrowing a rule never drops an existing filter. `*_zone_id` moves a side and keeps its filters. `clear_source_filters` / `clear_destination_filters` start that side from no filters (needed to replace filter types these tools cannot rebuild, such as MAC, region or exclusion lists). `protocol` must be passed when `ip_version` is. The observe-then-enforce flip is `action="BLOCK", connection_states=["NEW", "INVALID"]` (switching to BLOCK drops `allowReturnTraffic`); `clear_connection_states=True` matches all states again. `report_flow` (Network 11+) sets `reportFlowEnabled`; when omitted the current value is kept, and passing it to a console whose policies have no such field returns `VALIDATION_ERROR`. The preview returns `changed_fields`, `before` and `after`; the confirm returns `CONFLICT` if the policy changed after the preview. Only policies with origin `USER_DEFINED` are changed.

- **Parameters:** `policy_id: str`, `name`, `description`, `enabled`, `action`, `allow_return_traffic`, `source_zone_id`, `source_ips`, `source_network_ids`, `source_ports`, `destination_zone_id`, `destination_ips`, `destination_network_ids`, `destination_ports`, `protocol`, `ip_version`, `connection_states` (all optional, default `None`), `clear_source_filters: bool = False`, `clear_destination_filters: bool = False`, `clear_connection_states: bool = False`, `logging_enabled: bool | None = None`, `report_flow: bool | None = None`, `confirm: bool = False`
- **Returns:** `dict`

### delete_zbf_policy_v1 **(Tier 2)**

Delete a user-defined ZBF policy by Integration UUID. Requires confirm=True after previewing. The preview names the policy; system-defined policies are refused.

- **Parameters:** `policy_id: str`, `confirm: bool = False`
- **Returns:** `dict`

### create_zbf_zone **(Tier 2)**

Create a custom firewall zone with name and network_ids (network UUIDs or list_networks ids; may be empty). Requires confirm=True after previewing.

- **Parameters:** `name: str`, `network_ids: list[str]`, `confirm: bool = False`
- **Returns:** `dict`

### update_zbf_zone **(Tier 2)**

Rename a zone and/or replace its network_ids (GET-merge-PUT). Requires confirm=True after previewing.

Omitted fields keep their current value. network_ids replaces the whole list. System-defined zones accept network changes only, not renames.

- **Parameters:** `zone_id: str`, `name: str | None = None`, `network_ids: list[str] | None = None`, `confirm: bool = False`
- **Returns:** `dict`

### delete_zbf_zone **(Tier 2)**

Delete a custom (user-defined) firewall zone by UUID. Requires confirm=True after previewing.

System-defined zones (Internal, External, Gateway, Vpn, Hotspot, Dmz) cannot be deleted. Policies and networks that reference the zone may be affected.

- **Parameters:** `zone_id: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## DNS Policies (5 tools)

Module: `tools/network/dns_policies.py`

Local DNS records and conditional forwarding through the official Integration API (`/dns/policies`). Supported types: A, AAAA, CNAME, MX, TXT, SRV and FORWARD_DOMAIN. Cache category: `dns`.

### list_dns_policies

List DNS policies (local DNS records and domain forwarders) on the gateway.

Optional ``type`` is one of A_RECORD, AAAA_RECORD, CNAME_RECORD, MX_RECORD, TXT_RECORD, SRV_RECORD, FORWARD_DOMAIN. Optional ``filter`` is an official filter expression such as ``domain.like('*.example.com')``; filterable properties: type, id, enabled, domain, ipv4Address, ipv6Address, targetDomain, mailServerDomain, text, serverDomain, ipAddress, ttlSeconds, priority, service, protocol, port, weight. Follows pagination.

- **Parameters:** `type: str | None = None`, `filter: str | None = None`
- **Returns:** `list[dict] | dict`

### get_dns_policy

Get one DNS policy by its UUID, including all type-specific fields and ttl.

- **Parameters:** `policy_id: str`
- **Returns:** `dict`

### create_dns_policy **(Tier 2)**

Create a DNS policy (local record or domain forwarder). Requires confirm=True after previewing.

Pass ``type`` plus only the fields for that type. A_RECORD: ipv4_address, ttl_seconds. AAAA_RECORD: ipv6_address, ttl_seconds. CNAME_RECORD: target_domain, ttl_seconds. MX_RECORD: mail_server_domain, priority. TXT_RECORD: text. SRV_RECORD: server_domain, service (e.g. '_ldap'), protocol (e.g. '_tcp'), port, priority, weight. FORWARD_DOMAIN: ip_address of the DNS server queries for the domain are forwarded to. ttl_seconds (A/AAAA up to 86400, CNAME up to 604800) defaults to 14400.

- **Parameters:** `type: str`, `domain: str`, `ipv4_address: str | None = None`, `ipv6_address: str | None = None`, `target_domain: str | None = None`, `mail_server_domain: str | None = None`, `text: str | None = None`, `server_domain: str | None = None`, `service: str | None = None`, `protocol: str | None = None`, `port: int | None = None`, `priority: int | None = None`, `weight: int | None = None`, `ip_address: str | None = None`, `ttl_seconds: int | None = None`, `enabled: bool = True`, `confirm: bool = False`
- **Returns:** `dict`

### update_dns_policy **(Tier 2)**

Update fields of an existing DNS policy. Requires confirm=True after previewing.

``updates`` holds only the fields to change, using API names (domain, ipv4Address, ttlSeconds, enabled, ...); snake_case such as ttl_seconds is accepted. The policy type cannot be changed. The current policy is read, merged with ``updates`` and the full body is sent, because PUT replaces the policy.

- **Parameters:** `policy_id: str`, `updates: dict`, `confirm: bool = False`
- **Returns:** `dict`

### delete_dns_policy **(Tier 2)**

Delete a DNS policy by UUID. Requires confirm=True after previewing.

- **Parameters:** `policy_id: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## Traffic Matching Lists (5 tools)

Module: `tools/network/traffic_matching_lists.py`

Reusable IP address and port lists for firewall policies, through the official Integration API (`/traffic-matching-lists`). Cache category: `zbf`.

### list_traffic_matching_lists

List traffic matching lists (reusable port or IP sets referenced by firewall policies).

Optional ``type`` filters to PORTS, IPV4_ADDRESSES or IPV6_ADDRESSES. Each result has id, name, type and items. Follows pagination.

- **Parameters:** `type: str | None = None`
- **Returns:** `list[dict] | dict`

### get_traffic_matching_list

Get one traffic matching list by UUID, including all its port or IP items.

- **Parameters:** `list_id: str`
- **Returns:** `dict`

### create_traffic_matching_list **(Tier 2)**

Create a traffic matching list. Requires confirm=True after previewing.

``type`` is PORTS, IPV4_ADDRESSES or IPV6_ADDRESSES. ``items`` is a non-empty list. Ports: 443, "8000-8100" (1-65535) or spec objects. IPv4: "192.0.2.5", "198.51.100.0/24", "10.0.0.10-10.0.0.20". IPv6: "2001:db8::1", "2001:db8:1::/64" (no ranges). Spec objects like {"type": "SUBNET", "value": "..."} are also accepted.

- **Parameters:** `name: str`, `type: str`, `items: list`, `confirm: bool = False`
- **Returns:** `dict`

### update_traffic_matching_list **(Tier 2)**

Update a traffic matching list's name and/or items. Requires confirm=True after previewing.

Pass ``name``, ``items`` or both. ``items`` REPLACES the whole item set (same shorthand as create_traffic_matching_list). The list type cannot be changed. The current list is read and the full body is sent, because PUT replaces the list.

- **Parameters:** `list_id: str`, `name: str | None = None`, `items: list | None = None`, `confirm: bool = False`
- **Returns:** `dict`

### delete_traffic_matching_list **(Tier 2)**

Delete a traffic matching list by UUID. Requires confirm=True after previewing.

- **Parameters:** `list_id: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## WiFi/SSID (8 tools)

Modules: `tools/network/wifi.py` (legacy `wlanconf`), `tools/network/wifi_official.py` (official Integration API, group `core`, Tier 1).

### list_wifi_broadcasts_v1

List WiFi broadcasts (SSIDs) from the official API (all pages).

- **Parameters:** None
- **Returns:** `list[dict]` with `id`, `name`, `type` (`STANDARD` or `IOT_OPTIMIZED`), `enabled`, `origin`, `network` (`type`, `network_id`), `security_type`, `ppsk_networks`, `frequencies_ghz`, `hotspot_type`, `broadcasting_devices` (`type`, `device_ids`, `device_tag_ids`); an error dict on failure. Never includes passphrases.

### get_wifi_broadcast_v1

Get one WiFi broadcast by Integration UUID, without secrets.

- **Parameters:** `broadcast_id: str`
- **Returns:** the list fields (without `ppsk_networks`) plus `security` (`type`, `has_passphrase`, `ppsk_count`, `ppsk_network_ids`, `pmf_mode`, `fast_roaming_enabled`, `wpa3_fast_roaming_enabled`, `group_rekey_interval_seconds`, `encryption`, `security_mode`, `coa_enabled`, `radius_profile_id`), `hide_name`, `client_isolation_enabled`, `multicast_to_unicast_enabled`, `uapsd_enabled`, `arp_proxy_enabled`, `bss_transition_enabled`, `advertise_device_name`, `channel_2g_locked_to_6`, `dtim_period_2g_locked_to_3`, `client_filtering_action`, `multicast_filtering_action`, `mdns_proxy_mode`, `blackout_schedule_days`, `basic_data_rates_kbps`.
- **Security:** the console returns WPA and PPSK passphrases in clear text on this endpoint. The tool builds its output from an allow-list, so no passphrase (and no MAC filter list) is ever returned. Create, update and delete on this endpoint are not exposed.

### list_wlans

List all configured wireless networks (SSIDs).

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, enabled, security, wlan_band, networkconf_id, hide_ssid, is_guest, num_sta

### create_wlan **(Tier 2)**

Create a new wireless network.

- **Parameters:** `name: str`, `security: str = "wpapsk"`, `passphrase: str = ""`, `wlan_band: str = "both"`, `networkconf_id: str = ""`, `hide_ssid: bool = False`, `guest_mode: bool = False`, `confirm: bool = False`
- **Returns:** `dict` (passphrase is excluded from preview for security)

### update_wlan **(Tier 2)**

Update an existing wireless network.

- **Parameters:** `wlan_id: str`, `updates: dict`, `confirm: bool = False`
- **Returns:** `dict`

### delete_wlan **(Tier 2)**

Delete a wireless network. Irreversible.

- **Parameters:** `wlan_id: str`, `confirm: bool = False`
- **Returns:** `dict`

### get_wlan_stats

Get per-SSID client statistics (aggregated from active clients).

- **Parameters:** None
- **Returns:** `dict` keyed by SSID name, each with: client_count, tx_bytes, rx_bytes

### toggle_wlan **(Tier 2)**

Enable or disable a wireless network.

- **Parameters:** `wlan_id: str`, `enabled: bool`, `confirm: bool = False`
- **Returns:** `dict`

---

## VPN (2 tools)

Module: `tools/network/vpn.py`

### list_vpn_servers

List all VPN server configurations.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, purpose, enabled

### list_vpn_clients

List all VPN client configurations.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, purpose, enabled

---

## Port Forwarding (4 tools)

Module: `tools/network/port_forwarding.py`

### list_port_forwards

List all port forwarding rules.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, fwd_ip, fwd_port, dst_port, proto, enabled

### create_port_forward **(Tier 2)**

Create a new port forwarding rule.

- **Parameters:** `name: str`, `fwd_ip: str`, `fwd_port: str`, `dst_port: str`, `proto: str = "tcp"`, `enabled: bool = True`, `confirm: bool = False`
- **Returns:** `dict`

### update_port_forward **(Tier 2)**

Update an existing port forwarding rule.

- **Parameters:** `rule_id: str`, `updates: dict`, `confirm: bool = False`
- **Returns:** `dict`

### delete_port_forward **(Tier 2)**

Delete a port forwarding rule.

- **Parameters:** `rule_id: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## DPI (2 tools)

Module: `tools/network/dpi.py`

### get_dpi_stats

Get site-wide Deep Packet Inspection statistics (application and category breakdown).

- **Parameters:** None
- **Returns:** `list[dict]` (raw DPI data)

### get_dpi_by_app

Get DPI traffic breakdown for a specific client by MAC address.

- **Parameters:** `mac: str`
- **Returns:** `list[dict]` (per-app traffic data)

---

## Hotspot (6 tools)

Module: `tools/network/hotspot.py`

### list_vouchers

List all guest network vouchers.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, code, quota, duration, used, note

### create_voucher

Create guest network vouchers. Non-destructive (Tier 1).

- **Parameters:** `expire_minutes: int = 1440`, `quota: int = 1`, `count: int = 1`, `note: str = ""`
- **Returns:** `dict`

### list_vouchers_v1

List hotspot vouchers from the official API.

- **Parameters:** `filter: str | None = None` (official filter, for example `expired.eq(false)`)
- **Returns:** `list[dict]` of vouchers (id, code, name, limits, usage, expiry). Every match is returned (paginated automatically). An invalid filter returns a single error dict.

### get_voucher

Get one voucher by id.

- **Parameters:** `voucher_id: str`
- **Returns:** `dict` (code, limits, guest usage, expiry)

### delete_voucher **(Tier 2)**

Delete one voucher. Guests authorized with it lose access.

- **Parameters:** `voucher_id: str`, `confirm: bool = False`
- **Behavior:** the preview reads the voucher live (not cached) and states whether it is active.
- **Returns:** `dict` (`executed`, `vouchers_deleted`)

### delete_vouchers **(Tier 2)**

Delete every voucher matching a filter.

- **Parameters:** `filter: str` (required; an empty filter is rejected), `confirm: bool = False`
- **Behavior:** the preview returns `match_count`, a 20 item sample and the number of active vouchers. Counting stops at 5000 and sets `count_capped: true`. A filter with no matches returns `matched: 0` instead of a preview.
- **Returns:** `dict` (`executed`, `vouchers_deleted`)

---

## MAC ACL (7 tools)

Modules: `tools/network/mac_acl.py` (v2 MAC filters), `tools/network/acl_official.py` (official Integration API, group `security`, Tier 1).

### list_acl_rules_v1

List switch ACL rules from the official API (`IPV4` and `MAC` types, all pages).

- **Parameters:** None
- **Returns:** `list[dict]` with `id`, `name`, `type`, `enabled`, `action` (`ALLOW` or `BLOCK`), `index`, `description`, `origin`, `enforcing_device_ids`, `protocols`, `network_id` (MAC rules), `source` and `destination` (`type`, `ip_addresses_or_subnets`, `network_ids`, `mac_addresses`, `ports`, `prefix_length`, or `null`); an error dict on failure. Order comes from `get_acl_rule_order`.

### get_acl_rule_v1

- **Parameters:** `rule_id: str` (Integration UUID)
- **Returns:** one rule in the list shape, or `NOT_FOUND`.

### list_mac_filter

List all MAC ACL filter rules.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, action, mac_addresses

### add_mac_filter

Add a new MAC ACL filter rule.

- **Parameters:** `name: str`, `action: str`, `mac_addresses: list[str]`
- **Returns:** `dict`

### delete_mac_filter

Delete a MAC ACL filter rule.

- **Parameters:** `rule_id: str`
- **Returns:** `dict`

### get_acl_rule_order

Get the evaluation order of user-defined ACL rules.

- **Parameters:** None
- **Returns:** `dict` with `ordered_rule_ids` (first id is evaluated first)

### reorder_acl_rules **(Tier 2)**

Set the ACL rule evaluation order. The list must contain every current rule id exactly once.

- **Parameters:** `ordered_rule_ids: list[str]`, `confirm: bool = False`
- **Returns:** `dict`

---

## QoS (2 tools)

Module: `tools/network/qos.py`

Reference: enuno/unifi-mcp-server (ProAV QoS).

### list_qos_rules

List all QoS (Quality of Service) rules.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, enabled, action, rate_limit_up, rate_limit_down

### get_bandwidth_profiles

Get bandwidth/QoS profiles with full details.

- **Parameters:** None
- **Returns:** `list[dict]` (raw QoS rule data)

---

## Topology (3 tools)

Module: `tools/network/topology.py`

Reference: enuno/unifi-mcp-server.

### get_topology

Build a network topology graph from device uplink relationships.

- **Parameters:** None
- **Returns:** `dict` with keys: `nodes` (list of devices), `edges` (list of uplink connections with from_mac, to_mac, type, speed)

### get_uplink_tree

Build a hierarchical uplink tree with the gateway as root.

- **Parameters:** None
- **Returns:** `dict` (recursive tree with mac, name, type, model, children)

### get_port_table

Get the port table for a specific device (switches, gateways).

- **Parameters:** `mac: str`
- **Returns:** `list[dict]` with keys: port, name, speed, is_uplink

---

## Traffic Flows (6 tools)

Module: `tools/network/traffic_flows.py`

Uses the v2 query endpoint `POST /proxy/network/v2/api/site/{site}/traffic-flows` (verified on Network 10.6.106; GET is 405). Flows are large (10,000+ per hour) and come back unordered, so tools cap the window at 7 days, the page size at 500 and the scan at 5,000 flows, and report `truncated` when more existed. The console caps `total_matching` at 10,000. Long windows are scanned in consecutive, non-overlapping slices of at most 120 minutes, newest first, from one captured end time, with a 150-second per-request timeout and at most 24 slices (so a 7-day request scans at most the newest 48 hours). A slice that times out or returns a connection or rate-limit error does not fail the call: the scan continues with the next slice and the result reports `incomplete: true` with `failed_ranges` (epoch-ms `start_ms`/`end_ms` plus an error category) and `unscanned_ranges` for older intervals past the slice cap. An incomplete scan never reports "No flows matched". Every tool returns a dict envelope (`window_minutes`, `total_matching`, `returned`, `flows`), not a bare list. Group: `insights`.

### list_traffic_flows

List recent network traffic flows (per-connection records), sorted newest first.

The console returns flows unordered, so on a busy network this is the newest of a sample of up to `limit` matching flows, not guaranteed the newest overall.

Use to inspect what connections happened in the last `minutes` (1 to 10080, default 60). `limit` caps flows returned (1 to 500, default 50). Optional filters: direction (local|outgoing|incoming), protocol (TCP, UDP, ICMP...), action (allowed|blocked), risk (low|medium|high), search (free text over IPs, device names and domains; it does not match service names), source_port / destination_port (a port or a list of up to 20, matched as any of them; no ranges), service (a console service name such as NTP, DNS or HTTPS), destination_ip (an IP address or up to 20 IP addresses, IPv4 or IPv6), destination_region and source_region (a region or up to 20 regions, matched as any of them). Each flow is compact with bytes_*, source and destination.

The console can write flows to its log well after they happen, so an empty recent window does not prove no traffic: widen `minutes` to check.

Ports are sent as `source_port` / `destination_port` lists of strings; the console rejects ranges such as `"120-125"` with a 400. `service` is upper-cased and sent as a one-item list; the console only knows its own upper-case service names (NTP, DNS, HTTPS, ...) and returns a 400 for any other (verified on Network 11.0.99). `destination_ip` accepts one IP address or up to 20 and is normalized to canonical form (for example, an expanded IPv6 address is compressed) and deduplicated; `destination_region` and `source_region` accept one region or up to 20, are stripped and deduplicated, and are sent as lists under those exact console keys. Invalid IPs and empty, oversized or non-string region lists are rejected before any request is sent.

- **Parameters:** `minutes: int = 60`, `limit: int = 50`, `direction: str | None = None`, `protocol: str | None = None`, `action: str | None = None`, `risk: str | None = None`, `search: str | None = None`, `source_port: int | list[int] | None = None`, `destination_port: int | list[int] | None = None`, `service: str | None = None`, `destination_ip: str | list[str] | None = None`, `destination_region: str | list[str] | None = None`, `source_region: str | list[str] | None = None`
- **Returns:** `dict`

### get_top_talkers

Rank top traffic talkers by bytes over the last `minutes` (default 60).

`by` groups by source (client IP), destination (remote IP), service (HTTPS, DNS...) or domain. Aggregates bytes_total client-side over up to `max_flows` sampled flows (100 to 5000, default 2000); the result reports flows_scanned and truncated so totals are a sample when truncated is true. `limit` is how many rows to return (1 to 100).

- **Parameters:** `minutes: int = 60`, `limit: int = 10`, `by: str = 'source'`, `max_flows: int = 2000`
- **Returns:** `dict`

### filter_flows_by_app

Find traffic flows for an application or domain by name.

`app_name` is a free-text search (for example "google", "netflix", "youtube.com") matched by the console against domains, IPs and device names. It does not match service names such as DNS or NTP; use list_traffic_flows(service=...) for those. Window `minutes` (1 to 10080, default 60); `limit` 1 to 500.

- **Parameters:** `app_name: str`, `minutes: int = 60`, `limit: int = 50`
- **Returns:** `dict`

### filter_flows_by_client

Find traffic flows to or from one client, by IP address or MAC address.

Provide `client_ip` (for example 10.0.0.11) and/or `client_mac`. Matches the client as source or destination, sorted newest first (a sample, since the console returns flows unordered). Window `minutes` (1 to 10080, default 60); `limit` 1 to 500.

- **Parameters:** `client_ip: str | None = None`, `client_mac: str | None = None`, `minutes: int = 60`, `limit: int = 50`
- **Returns:** `dict`

### get_blocked_flows

List flows the firewall or threat engine blocked, sorted newest first (a sample).

Use to see what was denied (policy blocks, IPS, ad blocking, content filtering). Window `minutes` (1 to 10080, default 60); `limit` 1 to 500.

- **Parameters:** `minutes: int = 60`, `limit: int = 50`
- **Returns:** `dict`

### get_flow_summary

Summarize traffic over the last `minutes` (1 to 10080, default 60).

Returns counts by action, risk, direction and protocol, the top services by flow count and bytes, and total bytes, computed over up to 2000 sampled flows (see flows_scanned and truncated). Use as a first look before drilling in with list_traffic_flows or get_top_talkers.

- **Parameters:** `minutes: int = 60`
- **Returns:** `dict`

---

## Insights (3 tools)

Module: `tools/network/insights.py`

Read-only health views built on the aggregated dashboard, speed test and load-balancing endpoints. Group: `insights`.

### get_dashboard_summary

Get a one-call health overview of the network (the UniFi dashboard, summarized).

Use for "how is my network doing". Covers the last ~24h by default, or the last `hours`: WiFi Doctor optimization status, ISP metrics, CyberSecure (IPS threats), most active clients and APs, top app ids, WAN latency/loss/throughput per uplink, upgradable device count, WiFi connection success per radio (Network 10.x), channel utilization per band (Network 11+), and internet downtime plus latest speed test.

- **Parameters:** `hours: int | None = None` (1 to 720; sent as `start` and `end` epoch ms, verified on Network 11.0.99)
- **Returns:** `dict` with `period_start`, `period_end`, `wifi_doctor`, `isp_metrics`, `cybersecure`, `most_active_clients`, `most_active_aps`, `top_apps`, `traffic_bytes`, `wan_activity`, `upgradable_device_count`, `wifi_connectivity` (empty on Network 11), `radio_activity` (per band: `band`, `avg_total_cu_pct`, `avg_self_cu_pct`, `avg_interf_cu_pct`, `mcast_bcast_total_pct`), `radio_access_points` and `internet`.
- **Network 11:** AP usage moved from `most_active_aps.usage_by_ap` to the combined `most_active_apps_aps_clients.usage_by` (rows typed `ap`, `client`, `app`). The tool reads either layout. Names are cleaned of control characters; treat them as data.

### get_speedtest_history

Get WAN speed test history, newest first, with an average summary.

`limit` caps results (1 to 200, default 20). `wan` filters to one uplink by network group name (WAN, WAN2; case-insensitive). `since_days` (1 to 3650) only returns tests from the last N days (server-side timestampFrom). A download of 0 Mbps means the test failed.

- **Parameters:** `limit: int = 20`, `wan: str | None = None`, `since_days: int | None = None`
- **Returns:** `dict`

### get_wan_status

Get the live state of each WAN uplink (ACTIVE, BACKUP, ...) with names and ids.

Combines load-balancing status (state per WAN network group) with the Integration API WAN list (name and id). Use to see which uplink carries traffic and which are standby or in another state.

- **Parameters:** None
- **Returns:** `dict`

## Routing (4 tools)

Module: `tools/network/routing.py` (group `insights`, all Tier 1). These read internal or legacy endpoints without a public contract and fail soft: on a 404, auth error or unexpected shape they return an error dict naming the endpoint.

### get_routing_table

- **Parameters:** None
- **Returns:** `dict` with `routes`, `count`, `truncated`

### list_static_routes

- **Parameters:** None
- **Returns:** `list[dict]` with id, name, enabled, network, next_hop, interface, distance, type, route_type (nexthop-route, interface-route or blackhole), or an error dict

### list_traffic_routes

- **Parameters:** None
- **Returns:** `list[dict]` of policy-based routes, or an error dict

### list_nat_rules

- **Parameters:** None
- **Returns:** `list[dict]` with id, description, enabled, exclude, logging, rule_index, is_predefined, type, protocol, ip_address, port, in_interface, out_interface, source_filter, destination_filter, ip_version, or an error dict. Write tools for these rules are under [NAT Rules](#nat-rules-5-tools).

---

## NAT Rules (5 tools)

Module: `tools/network/nat_rules.py` (group `security`; bodies built and validated in `nat_body.py`). Internal v2 endpoint `/proxy/network/v2/api/site/{site}/nat` (Network 9.0+, no public contract; there is no GET by id). List rules with `list_nat_rules` (group `insights`), which returns `id`, `exclude`, `logging`, `rule_index` and `is_predefined` for each rule.

Rules apply in `rule_index` order. An `exclude=True` rule takes matching traffic out of translation, so an exclude rule placed before a broader rule carves out an exception. On a single subnet, a DNAT to a local host also needs a MASQUERADE rule on that network for the return path, or the host replies directly and the client drops the reply.

Every confirmed write reads the rule list back. The result has `verified: true`, or `verified: false` with `mismatches` (`{field: {"intended", "saved"}}`) when the console saved something else, including a field the new body leaves out that the console still holds. An HTTP 200 with an empty body is reported as `executed: false`. Predefined rules (`is_predefined: true`) cannot be updated, toggled or deleted. Each write must be confirmed with exactly the arguments of a live preview (else `PREVIEW_REQUIRED`), and the confirm must be about to send exactly what that preview showed; if the rules changed in between so that the request would differ (including the `rule_index` a create appends at), it returns `CONFLICT`. Results carry the formatted rule, never the raw controller response, and controller strings are stripped of control characters and capped. Addresses must be plain ASCII IPs or CIDRs; IPv6 zone ids (`%eth0`) are rejected.

### get_nat_rule

Get one NAT rule by id, read fresh (uncached).

- **Parameters:** `rule_id: str`
- **Returns:** `dict` (the rule, as `list_nat_rules` formats it), or a `NOT_FOUND` error

### create_nat_rule **(Tier 2)**

Create a NAT rule. Requires confirm=True after previewing. The preview returns the exact request `body`.

- `nat_type`: `DNAT` matches traffic arriving on `in_interface` and rewrites its destination to `translated_ip` (and `translated_port`). `SNAT` matches traffic leaving on `out_interface` and rewrites its source to `translated_ip`. `MASQUERADE` matches traffic leaving on `out_interface` and rewrites its source to that interface's address (no `translated_ip` or `translated_port`). Interfaces are network ids from `list_networks`; every interface, network and firewall group id is checked to exist.
- `protocol`: `all` (default), `tcp`, `udp`, `tcp_udp`. Matching or translating a port needs one of the last three. `ip_version`: `IPV4` (default) or `IPV6`; every address must match it.
- `source` / `destination`: `{"address": "192.0.2.10" or "192.0.2.0/24", "port": "123" or "8000-8010", "invert_address": bool, "invert_port": bool}`, or `{"network_id": id}`, or `{"firewall_group_ids": [ids]}`. One family per side; omit to match everything. Subnets with host bits set are rejected.
- `translated_port` is a single port (the console rejects ranges there).
- `exclude=True`: matching traffic is not translated. DNAT and SNAT rules still need `translated_ip`: the console rejects them without one (`NatRuleInvalidParameters`) and does not apply it to excluded traffic.
- `rule_index`: omit to append after the existing rules; a taken index is rejected.

- **Parameters:** `description: str`, `nat_type: str`, `protocol: str = "all"`, `ip_version: str = "IPV4"`, `in_interface: str | None = None`, `out_interface: str | None = None`, `translated_ip: str | None = None`, `translated_port: str | int | None = None`, `source: dict | None = None`, `destination: dict | None = None`, `exclude: bool = False`, `enabled: bool = True`, `logging: bool = False`, `rule_index: int | None = None`, `confirm: bool = False`
- **Returns:** `dict` (preview with `body`, or `executed`, `verified`, `rule` and any `mismatches`)

### update_nat_rule **(Tier 2)**

Update a user-defined NAT rule. Only the fields you pass change; the merged rule is validated like `create_nat_rule`, and the stored record is sent back with the new values. The preview returns `before`, `after` and `changes` (`{field: {"from", "to"}}`, including removed fields).

- A given `source` or `destination` replaces that whole filter. `clear_source` / `clear_destination` match everything again; `clear_translated_port` drops the port rewrite. Passing a side and its clear flag together is an error.
- Changing `nat_type` drops the old interface and translation, so pass the new ones. Setting `exclude=True` keeps the translation (the console requires one).
- `rule_index` moves the rule; an index used by another rule is rejected.

- **Parameters:** `rule_id: str`, `description: str | None = None`, `nat_type: str | None = None`, `protocol: str | None = None`, `ip_version: str | None = None`, `in_interface: str | None = None`, `out_interface: str | None = None`, `translated_ip: str | None = None`, `translated_port: str | int | None = None`, `source: dict | None = None`, `destination: dict | None = None`, `clear_source: bool = False`, `clear_destination: bool = False`, `clear_translated_port: bool = False`, `exclude: bool | None = None`, `enabled: bool | None = None`, `logging: bool | None = None`, `rule_index: int | None = None`, `confirm: bool = False`
- **Returns:** `dict` (preview with `before`, `after`, `changes`, or `executed`, `verified`, `rule` and any `mismatches`)

### toggle_nat_rule **(Tier 2)**

Enable or disable a user-defined NAT rule without changing anything else.

- **Parameters:** `rule_id: str`, `enabled: bool`, `confirm: bool = False`
- **Returns:** `dict` (preview, or `executed`, `verified`, `rule`)

### delete_nat_rule **(Tier 2)**

Delete a user-defined NAT rule. Irreversible. The preview shows the rule; after confirm the list is read back to check the rule is gone.

- **Parameters:** `rule_id: str`, `confirm: bool = False`
- **Returns:** `dict` (preview with `rule`, or `executed` and `verified`)

---

## Site Insights (7 tools)

Module: `tools/network/site_insights.py` (group `insights`, all Tier 1, fail soft). Secret-looking fields are masked as `***` in every response.

### list_content_filters

- **Parameters:** None
- **Returns:** `list[dict]` of content filtering profiles, or an error dict

### list_neighbor_aps

- **Parameters:** `limit: int = 50` (1 to 1000), `band: str | None` (2.4, 5, 6), `min_rssi: int | None` (dBm), `include_own: bool = False`
- **Returns:** `dict` with `neighbors`, `returned`, `matched`, `total_seen`. Sorted by signal (dBm). SSIDs are sanitized (control characters removed, 64 characters max) and are untrusted text.

### get_site_traffic_history

- **Parameters:** `interval: str = "hourly"` (`5minutes`, `hourly`, `daily`), `hours: int = 24` (1 to 8760)
- **Returns:** `dict` with `interval`, `hours`, `count`, `rows` (time, wan_tx_bytes, wan_rx_bytes, num_sta), plus `note` when there are no rows. Issues a read-only report query by POST.
- **Network 11:** on 11.0.99 this legacy report answers `rc: ok` with no rows for every interval, while the dashboard has history. The `note` points to `get_dashboard_summary(hours=...)`.

### list_vpn_connections

- **Parameters:** None
- **Returns:** `dict` with `connections`, `wireguard_users`, `errors` (an endpoint that failed is listed in `errors` while the other still returns)

### list_scheduled_tasks

- **Parameters:** None
- **Returns:** `list[dict]` with id, name, action, cron_expr, timezone, execute_only_once, or an error dict

### list_dynamic_dns

- **Parameters:** None
- **Returns:** `list[dict]` of DDNS entries with passwords masked, or an error dict

### get_site_settings

- **Parameters:** `section: str | None = None`
- **Returns:** without `section`, `{sections, count}`; with it, `{section, settings}`. Fields whose names contain pass, secret, key, token, psk, community, signature, private, certificate or configuration, or start with `x_`, are masked. The section identity field `key` is not masked.

---

## Lookups (16 tools)

Module: `tools/network/lookups.py` (group `core`, all Tier 1, official Integration API).

| Tool | Parameters | Returns |
|---|---|---|
| `list_sites_v1` | none | `list[dict]` id (site UUID), name, internal_reference (the legacy site name, such as `default`) |
| `get_network_v1` | `network_id: str` | `dict` id, name, management, enabled, default, vlan_id, zone_id, origin, isolation_enabled, internet_access_enabled, mdns_forwarding_enabled, cellular_backup_enabled, ipv4, ipv6 (addressing and DHCP config as returned) |
| `list_wans` | none | `list[dict]` id, name |
| `list_site_to_site_tunnels` | none | `list[dict]` id, name, type, origin |
| `list_device_tags` | none | `list[dict]` tags with device ids |
| `search_dpi_applications` | `query: str`, `limit: int = 25` (1 to 200) | `list[dict]` id, name; case-insensitive substring match, prefix matches first |
| `list_dpi_categories` | none | `list[dict]` id, name |
| `list_countries` | `query: str | None` | `list[dict]` code, name; substring match on code or name |
| `list_switch_stacks` | none | `list[dict]` id, name, units, lag ids |
| `get_switch_stack` | `stack_id: str` | `dict` |
| `list_lags` | none | `list[dict]` type LOCAL, SWITCH_STACK or MULTI_CHASSIS, member ports |
| `get_lag` | `lag_id: str` | `dict` |
| `list_mc_lag_domains` | none | `list[dict]` peers (TOP, BOTTOM) and LAGs |
| `get_mc_lag_domain` | `domain_id: str` | `dict` |
| `list_radius_profiles_v1` | none | `list[dict]` id, name, origin (no secrets) |
| `list_vpn_servers_v1` | none | `list[dict]` id, name, type, enabled, origin |

`search_dpi_applications` and `list_countries` return a single error dict (not a list) when `query` or `limit` is invalid. The official filter `name.like()` is case-sensitive and prefix-only, so these tools page through the catalog (cached for an hour) and match client-side.

---

## RADIUS (4 tools)

Module: `tools/network/radius.py`

Reference: enuno/unifi-mcp-server.

### list_radius_profiles

List all RADIUS server profiles.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, auth_servers, acct_servers

### create_radius_profile **(Tier 2)**

Create a new RADIUS profile.

- **Parameters:** `name: str`, `auth_servers: list[dict]`, `acct_servers: list[dict] | None = None`, `confirm: bool = False`
- **Returns:** `dict`

### update_radius_profile **(Tier 2)**

Update an existing RADIUS profile.

- **Parameters:** `profile_id: str`, `updates: dict`, `confirm: bool = False`
- **Returns:** `dict`

### delete_radius_profile **(Tier 2)**

Delete a RADIUS profile.

- **Parameters:** `profile_id: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## Port Profiles (4 tools)

Module: `tools/network/port_profiles.py`

Reference: enuno/unifi-mcp-server. Includes PoE mode support.

### list_port_profiles

List all switch port profiles.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: id, name, native_networkconf_id, poe_mode, forward

### create_port_profile **(Tier 2)**

Create a new port profile.

- **Parameters:** `name: str`, `native_networkconf_id: str = ""`, `poe_mode: str = "auto"`, `forward: str = "all"`, `confirm: bool = False`
- **Returns:** `dict`

### update_port_profile **(Tier 2)**

Update an existing port profile.

- **Parameters:** `profile_id: str`, `updates: dict`, `confirm: bool = False`
- **Returns:** `dict`

### delete_port_profile **(Tier 2)**

Delete a port profile.

- **Parameters:** `profile_id: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## Backups (3 tools)

Module: `tools/network/backups.py`

Reference: enuno/unifi-mcp-server.

### list_backups

List all available controller backups.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: filename, time, size

### create_backup

Create a new controller backup. Non-destructive (Tier 1).

- **Parameters:** None
- **Returns:** `dict`

### restore_backup **(Tier 2)**

Restore a controller backup. Replaces ALL settings and restarts the controller.

- **Parameters:** `filename: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## Webhooks (3 tools, PRODUCT_UNAVAILABLE stubs)

Module: `tools/network/webhooks.py`

Network 9.x moved webhook recipients to `/v2/api/site/{site}/notifications`, and on Network 10.6.106 that path returns 404 as well. The three tools stay registered and return the `PRODUCT_UNAVAILABLE` envelope without calling the console. `create_webhook` and `delete_webhook` accept `confirm` for signature compatibility and are marked `never_previews`, so `confirm=True` returns the explanation instead of a preview loop. Manage webhook recipients in the Network web UI.

### list_webhooks

List webhook recipients. Currently unavailable via the API.

- **Parameters:** None
- **Returns:** `dict`

### create_webhook **(Tier 2)**

Create a webhook recipient. Currently unavailable via the API.

- **Parameters:** `name: str`, `url: str`, `confirm: bool = False`
- **Returns:** `dict`

### delete_webhook **(Tier 2)**

Delete a webhook recipient. Currently unavailable via the API.

- **Parameters:** `webhook_id: str`, `confirm: bool = False`
- **Returns:** `dict`

---

## System (5 tools)

Module: `tools/network/system.py`

Network 10.6 serves events from the System Log (`POST /v2/api/site/{site}/system-log/all` and `/count`). The older `stat/event` and `stat/alarm` paths return 404 on 10.6.106, so events and alarms are both built on `system-log/all`.

### get_system_info

Get UniFi controller system information including version, hostname, and uptime.

- **Parameters:** None
- **Returns:** `dict`

### get_health

Get health status for all subsystems (WAN, WLAN, LAN, VPN).

- **Parameters:** None
- **Returns:** `list[dict]`

### get_alarms

Get recent alarms: HIGH and VERY_HIGH severity System Log events (threats blocked, WAN failover, outages).

Network 10.6 removed the legacy alarm list, so alarms are the high-severity System Log entries. hours: look-back window in hours (1 to 2160, default 168 = 7 days). limit: max alarms returned (1 to 1000), newest first. Each item has the same compact shape as get_events.

- **Parameters:** `hours: float = 168`, `limit: int = 50`
- **Returns:** `list[dict]`

### get_events

Get UniFi Network System Log events (client connects, threats, admin access, WAN, updates), newest first.

hours: look-back window in hours (1 to 2160). limit: page size and max events returned (1 to 1000). page: 0-based page for older events. categories: any of AUDIT, CLIENT_DEVICES, INTERNET_AND_WAN, POWER, SECURITY, SOFTWARE_UPDATES, UNIFI_DEVICES, UNIFI_ETHERNET_PORTS, UNKNOWN, VPN. severities: any of INFO, LOW, MEDIUM, WARNING, HIGH, VERY_HIGH. category: deprecated, "threats" equals categories=["SECURITY"] and "triggers" means all; ignored when categories is given. Returns a list of compact events: id, time (ISO 8601 UTC), category, subcategory, severity, key, event, type, title, message (rendered text) and target ({type, id, name, ip}). Use get_event_counts for totals in a window.

- **Parameters:** `limit: int = 50`, `hours: float = 24`, `categories: list[str] | None = None`, `severities: list[str] | None = None`, `page: int = 0`, `category: str | None = None`
- **Returns:** `list[dict]`

### get_event_counts

Count System Log events in a time window, grouped by category, event name and coarse type.

Use for a quick overview before paging through get_events. hours: look-back window (1 to 2160). Optional categories / severities filters take the same values as get_events. Returns {hours, time_from, time_to, total, by_category, by_event, by_type}, each map sorted by count descending. by_event keys match each event's `event` field in get_events (for example CLIENT_CONNECTED_WIRELESS), not its `key` field. by_type is a coarse AUDIT/GENERAL split and does not match the per-event `type` field.

- **Parameters:** `hours: float = 24`, `categories: list[str] | None = None`, `severities: list[str] | None = None`
- **Returns:** `dict`

---

## UniFi Protect (40 tools)

Module: `tools/protect/`. Register with `load_protect_tools`.

Protect tools run against the Integration API at `/proxy/protect/integration/v1/`, which accepts the same `X-API-Key` header as the Network surface. This is a different API than the legacy `/proxy/protect/api/` surface (which requires cookie auth and is out of scope).

Tested firmware: **Protect 7.2.105** (published spec 7.3.70). The Integration API on this firmware exposes cameras, PTZ, RTSPS streams, live views, viewers, accessories, Alarm Manager and two WebSocket event channels. It does not expose per-event queries (history), recording-mode control or camera reboot. The two tools that cannot execute (`set_camera_recording_mode`, `reboot_camera`) register as PRODUCT_UNAVAILABLE stubs so callers can discover them and route around them deliberately.

Protect groups: `cameras` (23 tools: cameras, camera controls, views, events), `devices` (8: NVRs, accessories) and `security` (9: Alarm Manager). Tier 2 tools use the preview-confirm flow described at the top of this file; Tier 1 tools run immediately.

### Error envelope: `PRODUCT_UNAVAILABLE`

Two tools in this surface return the following envelope when the required endpoint is not available on the connected firmware. Callers can branch on `result.get("error") is True` and `result.get("category") == "PRODUCT_UNAVAILABLE"` to handle these stubs without tripping over the actual error handlers used for network failures.

```json
{
  "error": true,
  "category": "PRODUCT_UNAVAILABLE",
  "message": "<specific probe results and pointer to the Protect UI>"
}
```

---

## Cameras (6 tools)

Module: `tools/protect/cameras.py`

### list_cameras

List all cameras registered in Protect.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: `id`, `name`, `mac`, `modelKey`, `state`, `isMicEnabled`, `videoMode`, `hdrType`, `smart_detect_types` (list from featureFlags), `has_hdr`, `has_mic`, `has_speaker`
- **Cache:** `protect_cameras`, TTL 15s
- **Endpoint:** GET /proxy/protect/integration/v1/cameras

### get_camera

Get the full Protect record for a single camera.

- **Parameters:** `camera_id: str`
- **Returns:** `dict` (full Protect camera record, including full featureFlags and smartDetectSettings)
- **Cache:** `protect_cameras`, TTL 15s
- **Endpoint:** GET /proxy/protect/integration/v1/cameras/{id}

### get_camera_snapshot

Fetch a live JPEG snapshot from a camera. The image is base64-encoded in the response.

- **Parameters:** `camera_id: str`
- **Returns:** `dict` with keys: `camera_id`, `content_type`, `size_bytes`, `image_base64`
- **Note:** Decoded images are typically 500 KB to 2 MB; base64 encoding adds roughly 33%, so responses can reach 2.5 MB. Use this tool only when image inspection is required, as large responses consume context window.
- **Endpoint:** GET /proxy/protect/integration/v1/cameras/{id}/snapshot (returns `image/jpeg` binary, wrapped by `UnifiClient.get_binary`)

### list_liveviews

List all configured Protect liveviews.

- **Parameters:** None
- **Returns:** `list[dict]` with keys: `id`, `name`, `is_default`, `is_global`, `layout`, `slot_count`
- **Cache:** `protect_liveviews`, TTL 60s
- **Endpoint:** GET /proxy/protect/integration/v1/liveviews

### update_camera_name **(Tier 1)**

Rename a camera. Cosmetic change, no service disruption.

- **Parameters:** `camera_id: str`, `name: str`
- **Returns:** `dict` with keys: `executed: True`, `action: "update_camera_name"`, `camera_id`, `name` (the updated name as returned by the API)
- **Side effect:** Invalidates the `protect_cameras` cache.
- **Endpoint:** PATCH /proxy/protect/integration/v1/cameras/{id} with body `{"name": "..."}`
- **Note:** No confirm flag required (Tier 1). Live-verified against the G5 PTZ on Protect 7.2.105. See Camera controls below for the other camera writes.

### set_camera_recording_mode **(PRODUCT_UNAVAILABLE stub)**

Attempt to change a camera's recording mode.

- **Parameters:** `camera_id: str`, `mode: str` (`"always"` | `"motion"` | `"never"`), `confirm: bool = False`
- **Returns:** PRODUCT_UNAVAILABLE envelope
- **Why stubbed:** PATCH /cameras/{id} on Protect 7.2.105 has no recording-mode field. The spec (7.3.70) accepts only `name`, `osdSettings`, `ledSettings`, `lcdMessage`, `micVolume`, `videoMode`, `hdrType` and `smartDetectSettings`.
- **Future behavior:** When UniFi ships recording mode in the Integration API, the "no network call" unit test will fail and force a proper implementation with a Tier 2 confirm flow.
- **Future endpoint:** likely PATCH /cameras/{id} with `{"recordingSettings": {"mode": "..."}}` once the schema accepts it.

---

## NVRs and Devices (3 tools)

Module: `tools/protect/devices.py`

### list_nvrs

List all NVRs registered in Protect.

- **Parameters:** None
- **Returns:** `list[dict]` (always a list, even when Protect returns a single NVR object). Keys: `id`, `name`, `model_key`, `version`, `doorbell_settings`
- **Cache:** `protect_nvrs`, TTL 60s
- **Endpoint:** GET /proxy/protect/integration/v1/nvrs

### get_nvr_stats

Get the full NVR record including storage and system stats.

- **Parameters:** None
- **Returns:** `dict` (full raw NVR record including storage, system stats, doorbell settings)
- **Cache:** `protect_nvrs`, TTL 15s
- **Endpoint:** GET /proxy/protect/integration/v1/nvrs

### reboot_camera **(PRODUCT_UNAVAILABLE stub)**

Attempt to reboot a camera via the Integration API.

- **Parameters:** `camera_id: str`, `confirm: bool = False`
- **Returns:** PRODUCT_UNAVAILABLE envelope
- **Why stubbed:** POST /cameras/{id}/reboot, POST /cameras/{id}/restart, PUT /cameras/{id}/reboot, and POST /nvrs/reboot all return 404 on Protect 7.2.105, and the spec 7.3.70 has no reboot endpoint for cameras or NVRs.

---

## Camera controls (7 tools)

Module: `tools/protect/camera_controls.py` (group `cameras`). Settings validation lives in `camera_settings_validation.py`. Cache category `protect_cameras`.

### ptz_camera **(Tier 1)**

Move a PTZ camera to a saved preset or start and stop a saved patrol. Free pan, tilt and zoom is not offered by the API.

- **Parameters:** `camera_id: str`, `action: str` (`"goto"` | `"patrol_start"` | `"patrol_stop"`), `slot: int | None = None`
- **Slots:** `goto` takes -1 (home) to 99; `patrol_start` takes 0-4; `patrol_stop` takes none.
- **Returns:** `dict` with `executed`, `action`, `camera_id`, `ptz_action`, `slot`, `response`. A camera whose model name does not contain "PTZ" returns a `VALIDATION_ERROR`. When the model is unknown the call is attempted and a console rejection is reported as not PTZ-capable. An unknown camera returns `NOT_FOUND`.
- **Endpoint:** POST /proxy/protect/integration/v1/cameras/{id}/ptz/goto/{slot}, /ptz/patrol/start/{slot}, /ptz/patrol/stop

### update_camera_settings **(Tier 2)**

Change camera settings. Pass only the keys to change.

- **Parameters:** `camera_id: str`, `settings: dict`, `confirm: bool = False`
- **Allowed keys:** `osdSettings`, `ledSettings`, `lcdMessage`, `micVolume` (1-100), `videoMode` (limited to the camera's feature flags, `homekit` excluded), `hdrType` (`auto` | `on` | `off`), `smartDetectSettings`. `name` is rejected (use `update_camera_name`). Unknown keys are rejected locally to avoid `AJV_PARSE_ERROR`.
- **Returns:** preview `dict` with `changes` (`current` and `proposed` per key); on confirm `{executed, action, camera_id, settings, response}`. An empty 200 body is reported as `executed: False`.
- **Endpoint:** PATCH /proxy/protect/integration/v1/cameras/{id}

### set_camera_led **(Tier 1)**

Turn the status LED on or off.

- **Parameters:** `camera_id: str`, `enabled: bool`
- **Returns:** `dict` with `executed`, `action`, `camera_id`, `enabled`, `response`
- **Endpoint:** PATCH /proxy/protect/integration/v1/cameras/{id} with `{"ledSettings": {"isEnabled": ...}}`

### disable_camera_mic_permanently **(Tier 2)**

PERMANENTLY disable a camera's microphone. Irreversible until the camera is factory reset.

- **Parameters:** `camera_id: str`, `confirm: bool = False`
- **Returns:** preview `dict`, then `{executed, action, camera_id, response}`
- **Endpoint:** POST /proxy/protect/integration/v1/cameras/{id}/disable-mic-permanently

### get_rtsps_streams **(Tier 1)**

List a camera's existing RTSPS stream URLs by quality.

- **Parameters:** `camera_id: str`, `reveal_urls: bool = False`
- **Returns:** `dict` with `camera_id`, `revealed`, `streams` (quality to URL, null when no stream exists). The token in each URL is masked at any depth unless `reveal_urls=True`. Revealed URLs are bearer credentials: anyone who can reach the console on port 7441 can watch the camera.
- **Endpoint:** GET /proxy/protect/integration/v1/cameras/{id}/rtsps-stream

### create_rtsps_stream **(Tier 2)**

Create RTSPS stream URLs.

- **Parameters:** `camera_id: str`, `qualities: list` (`high`, `medium`, `low`, `package`), `confirm: bool = False`
- **Returns:** preview `dict`, then `{executed, action, camera_id, qualities, response}` with masked URLs. The `package` quality requires a camera with a package camera.
- **Endpoint:** POST /proxy/protect/integration/v1/cameras/{id}/rtsps-stream with `{"qualities": [...]}`

### delete_rtsps_stream **(Tier 2)**

Delete RTSPS streams. Anything using the removed URLs stops working.

- **Parameters:** `camera_id: str`, `qualities: list`, `confirm: bool = False`
- **Returns:** preview `dict` with `impact`, then `{executed, action, camera_id, qualities, response}`
- **Endpoint:** DELETE /proxy/protect/integration/v1/cameras/{id}/rtsps-stream?qualities=a&qualities=b (repeated parameter, unverified against a console)

---

## Live views and viewers (6 tools)

Module: `tools/protect/views.py` (group `cameras`, all Tier 1). Cache categories `protect_liveviews` (shared with `list_liveviews`) and `protect_viewers`.

### get_liveview

- **Parameters:** `liveview_id: str`
- **Returns:** `dict` (id, name, layout, slots with cameras and cycle settings, flags), or `NOT_FOUND`
- **Endpoint:** GET /proxy/protect/integration/v1/liveviews/{id}

### create_liveview

- **Parameters:** `name: str`, `layout: int` (1-26, must equal `len(slots)`), `slots: list[dict]`, `is_global: bool = False`
- **Slots:** `{"cameras": [ids], "cycleMode": "time" | "motion", "cycleInterval": seconds}`; cycle mode defaults to `time` and interval to 10.
- **Returns:** `dict` with `executed`, `action`, `liveview`
- **Endpoint:** POST /proxy/protect/integration/v1/liveviews

### update_liveview

- **Parameters:** `liveview_id: str`, `updates: dict` (`name`, `isDefault`, `isGlobal`, `layout`, `slots`; snake_case aliases accepted)
- **Behavior:** changing `slots` alone sets `layout` to the new slot count; `layout` without `slots` is rejected. An empty 200 response is reported as `executed: False`.
- **Endpoint:** PATCH /proxy/protect/integration/v1/liveviews/{id}

### list_viewers

- **Parameters:** None
- **Returns:** `list[dict]` (id, name, state, MAC, stream limit, assigned live view id)
- **Endpoint:** GET /proxy/protect/integration/v1/viewers

### get_viewer

- **Parameters:** `viewer_id: str`
- **Returns:** `dict`, or `NOT_FOUND`
- **Endpoint:** GET /proxy/protect/integration/v1/viewers/{id}

### set_viewer_liveview

Assign a live view to a viewer (wall display). Pass `liveview_id=None` to clear the assignment.

- **Parameters:** `viewer_id: str`, `liveview_id: str | None`
- **Endpoint:** PATCH /proxy/protect/integration/v1/viewers/{id} with `{"liveview": ...}`

---

## Accessories (5 tools)

Module: `tools/protect/accessories.py` (group `devices`). Cache category `protect_devices`. One generic tool set covers `lights`, `sensors`, `chimes`, `sirens`, `relays`, `speakers`, `bridges`, `link-stations`, `alarm-hubs` and `fobs`. Secret-looking fields (tokens, passwords, PSKs, RTSPS URLs) are removed from output.

### list_protect_devices **(Tier 1)**

- **Parameters:** `kind: str`
- **Returns:** `list[dict]` of device records
- **Endpoint:** GET /proxy/protect/integration/v1/{kind}

### get_protect_device **(Tier 1)**

- **Parameters:** `kind: str`, `device_id: str`
- **Returns:** `dict`, or `NOT_FOUND`
- **Endpoint:** GET /proxy/protect/integration/v1/{kind}/{id}

### update_protect_device **(Tier 2)**

Update settings from a per-kind allow-list built from each kind's PATCH schema.

- **Parameters:** `kind: str`, `device_id: str`, `settings: dict`, `confirm: bool = False`
- **Returns:** preview `dict` with `current`, `proposed` and an optional `impact`; on confirm `{executed, action, response}`. An empty 200 is reported as `executed: False`.
- **Endpoint:** PATCH /proxy/protect/integration/v1/{kind}/{id}

### run_protect_device_action **(Tier 2)**

Run a physical action. Sirens are loud and relays can open gates or doors.

- **Parameters:** `kind: str`, `device_id: str`, `action: str`, `output_id: int | str | None = None`, `options: dict | None = None`, `confirm: bool = False`
- **Actions:** sirens `play` (`options.duration` 5, 10, 20 or 30 seconds), `stop`, `test-sound` (`options.volume` 1-100); speakers `test-sound` (`options.volume` 0-100); relays `activate` (needs `output_id`; `options.state` `on`/`off` is required, `options.pulseDuration` ms); alarm-hubs `trigger` (needs `output_id`; `options.enable` is required, `options.delay` and `options.duration` ms).
- **Toggle:** the console toggles a relay or alarm hub output when state or enable is omitted. Pass `options={"toggle": True}` to do that deliberately; it is removed from the request body.
- **output_id:** a non-negative integer (0 or 1) or numeric string, taken from relay `outputs[].id` or the alarm hub output keys.
- **Returns:** preview `dict` with `impact` and, for relays and alarm hubs, an `effect` line; on confirm `{executed, action, kind, device_id, device_action, response}`
- **Endpoint:** POST /proxy/protect/integration/v1/{kind}/{id}/{action}, or .../{kind}/{id}/outputs/{output_id}/{action}

### list_protect_users **(Tier 1)**

- **Parameters:** None
- **Returns:** `dict` with `users`, `ulp_users` (id, name, email, status, source) and `errors`. No tokens or credentials are returned.
- **Endpoint:** GET /proxy/protect/integration/v1/users and /ulp-users

---

## Alarm Manager (9 tools)

Module: `tools/protect/alarm.py` (group `security`). Cache category `protect_alarm`. Alarm endpoints are only available when the alarm manager is local.

### list_arm_profiles **(Tier 1)**

- **Parameters:** None
- **Returns:** `list[dict]` (id, name, automations, schedules, record_everything, activation_delay_ms, creator, created_at, updated_at)
- **Endpoint:** GET /proxy/protect/integration/v1/arm-profiles

### get_alarm_status **(Tier 1)**

- **Parameters:** None
- **Returns:** `dict` with `nvr_id`, `status` (`disabled` | `arming` | `armed` | `breach`), `arm_profile_id` (null on firmware that does not expose it, such as Protect 7.2.105), `armed_at`, `will_be_armed_at`, `breach_detected_at`, `breach_event_count`, `breach_trigger_event_id`, `breach_event_id`. Timestamps are epoch milliseconds. Returns `PRODUCT_UNAVAILABLE` when the NVR has no `armMode`.
- **Endpoint:** GET /proxy/protect/integration/v1/nvrs

### arm_alarm **(Tier 2)**

Arm using the active profile.

- **Parameters:** `confirm: bool = False`
- **Returns:** preview `dict` with `impact`, `current_status`, `active_profile_id`, `active_profile_name` and `available_profiles`; on confirm `{executed, action, response}`. When already armed or arming, `{executed: False, current_status, message}`.
- **Endpoint:** POST /proxy/protect/integration/v1/arm-profiles/enable

### disarm_alarm **(Tier 2)**

- **Parameters:** `confirm: bool = False`
- **Returns:** preview `dict` with `impact` and `current_status`; no-op `{executed: False}` when already disabled
- **Endpoint:** POST /proxy/protect/integration/v1/arm-profiles/disable

### set_active_arm_profile **(Tier 2)**

Select the active profile without arming.

- **Parameters:** `profile_id: str`, `confirm: bool = False`
- **Endpoint:** PATCH /proxy/protect/integration/v1/arm-profiles/settings with `{"armProfileId": ...}`

### create_arm_profile **(Tier 2)**

- **Parameters:** `name: str`, `automations: list[str] | None`, `schedules: list[dict] | None` (`{"start": cron, "end": cron}`), `record_everything: bool | None`, `activation_delay: int | None` (0, 60000, 300000 or 600000 ms), `confirm: bool = False`
- **Defaults:** no automations, no schedules, `record_everything=False`, `activation_delay=0` (the spec requires all five fields).
- **Endpoint:** POST /proxy/protect/integration/v1/arm-profiles

### update_arm_profile **(Tier 2)**

- **Parameters:** `profile_id: str`, `updates: dict` (`name`, `automations`, `schedules`, `recordEverything`, `activationDelay`; snake_case aliases accepted), `confirm: bool = False`
- **Returns:** an empty 200 is reported as `executed: False`
- **Endpoint:** PATCH /proxy/protect/integration/v1/arm-profiles/{id}

### delete_arm_profile **(Tier 2)**

Irreversible.

- **Parameters:** `profile_id: str`, `confirm: bool = False`
- **Endpoint:** DELETE /proxy/protect/integration/v1/arm-profiles/{id}

### trigger_alarm_webhook **(Tier 2)**

Fire an Alarm Manager webhook trigger. The id is a user-defined trigger string.

- **Parameters:** `webhook_id: str`, `confirm: bool = False`
- **Returns:** `{executed, action, webhook_id, response, note}`. The console answers 204 whether or not any alarm uses the id, so success means only that the trigger was sent.
- **Endpoint:** POST /proxy/protect/integration/v1/alarm-manager/webhook/{id}

---

## Events (4 tools)

Module: `tools/protect/events.py` (group `cameras`, all Tier 1). Protect has no REST event history, so these tools connect to the Protect Integration WebSocket (`/proxy/protect/integration/v1/subscribe/events` or `/subscribe/devices`) with the `X-API-Key` header, collect messages for a window, and close. TLS verification follows `UNIFI_VERIFY_SSL`. A connection failure returns a `CONNECTION_ERROR` dict that never contains the key. Camera names are looked up with GET /cameras; if that fails the result carries a `warning` and the stream continues.

### watch_protect_events

- **Parameters:** `seconds: int = 30` (cap 120), `event_types: list[str] | None` (for example `motion`, `smartDetectZone`, `smartDetectLine`, `ring`, `sensorMotion`), `camera_id: str | None`, `max_events: int = 100` (cap 500, counts messages)
- **Returns:** `dict` with `tool`, `window_seconds`, `messages_seen`, `count` (distinct events; add and update messages for one event id are merged), `events` (message_type, event_id, event_type, camera_id, camera_name, smart_detect_types, score, ISO start and end), `note`, and `capped` or `warning` when relevant

### list_motion_events

Live-window motion events.

- **Parameters:** `seconds: int = 30` (cap 120), `camera_id: str | None`
- **Returns:** same shape as `watch_protect_events`. The previous `limit` argument and `PRODUCT_UNAVAILABLE` stub behavior are gone.

### list_smart_detections

Live-window smart detections (person, vehicle, animal, package, face, licensePlate; audio detections such as `alrmSpeak` are passed through).

- **Parameters:** `seconds: int = 30` (cap 120), `detect_types: list[str] | None`, `camera_id: str | None`
- **Returns:** same shape as `watch_protect_events`

### watch_protect_device_updates

- **Parameters:** `seconds: int = 15` (cap 120), `max_messages: int = 100` (cap 500)
- **Returns:** `dict` with `tool`, `window_seconds`, `messages_seen`, `count`, `messages` (message_type `add` | `update` | `remove`, model_key, device_ids, name, state, changed_fields), `note`

---

---

## Site Manager (cloud) (9 tools)

Module: `tools/cloud/` (all Tier 1, read-only). Loaded by `load_cloud_tools` when `UNIFI_CLOUD_API_KEY` is set. They call the Site Manager API v1 on `api.ui.com`, were built from the vendored spec, and are verified with mocked tests only. Ids must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`. List tools follow `nextToken` pagination (at most 20 pages; a warning is logged if the result is truncated). Errors: 400 `VALIDATION_ERROR`, 401 and 403 `AUTH_ERROR`, 404 `NOT_FOUND`, 429 `CONNECTION_ERROR` with `rate_limited: true` and `retry_after_seconds`, 502 to 504 `PRODUCT_UNAVAILABLE`.

| Tool | Parameters | Returns |
|---|---|---|
| `list_cloud_hosts` | none | `list[dict]` consoles and servers on the account |
| `get_cloud_host` | `host_id: str` | `dict`; `NOT_FOUND` when the id does not match a host |
| `list_cloud_sites` | none | `list[dict]` hostId, siteId, metadata, statistics, permission |
| `list_cloud_devices` | `host_ids: list[str] | None` | `list[dict]` devices grouped by host |
| `get_isp_metrics` | `metric_type: str = "5m"` (`5m` or `1h`), `duration: str | None` (`24h` for 5m; `7d` or `30d` for 1h), `begin`, `end` (RFC3339 with offset) | `list[dict]` periods per site. `duration` excludes `begin` and `end`. Large windows return many rows |
| `query_isp_metrics` | `metric_type: str`, `sites: list[dict]` of `{hostId, siteId, beginTimestamp?, endTimestamp?}` | `dict` with data and a top-level `status` (`partialSuccess` when some sites were not accessible). Read-only POST |
| `list_sdwan_configs` | none | `list[dict]` id, name, type |
| `get_sdwan_config` | `config_id: str` | `dict` hubs, spokes, connections |
| `get_sdwan_status` | `config_id: str` | `dict` live hub and spoke status |
