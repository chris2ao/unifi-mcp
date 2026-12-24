# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.14.0] - 2026-12-24

`list_traffic_flows` can now be narrowed by destination IP and by region, so a flow search for one host or one region no longer needs free-text matching. Tool count is unchanged (231 in total with everything loaded).

### Added

- `list_traffic_flows` accepts `destination_ip` (one IP address or up to 20, IPv4 or IPv6, normalized to canonical form and deduplicated), `destination_region` and `source_region` (one region or up to 20, stripped and deduplicated), sent under those exact console keys. Invalid IPs and empty, oversized or non-string region values are rejected before any request, so an invalid filter makes no console call. Existing filters, the default request body, pagination and incomplete-scan reporting are unchanged.

### Notes

- Migration: none. The new parameters are optional; calls without them behave as before.
- Tested with mocked console replies (offline `respx` harness): valid destination IP and region values alone and combined with existing filters, IPv6 normalization and deduplication, single-string region, absence of the new keys by default, and invalid IP, empty, oversized and non-string region inputs making no request. No live console was called for this release.

## [0.13.2] - 2026-12-23

Long traffic-flow windows no longer time out as one request: the scan is split into bounded slices and a failed slice no longer loses the whole window. Tool count is unchanged (231 in total with everything loaded).

### Fixed

- Traffic-flow reads (`list_traffic_flows`, `get_top_talkers`, `filter_flows_by_app`, `filter_flows_by_client`, `get_blocked_flows`, `get_flow_summary`) now query consecutive, non-overlapping slices of at most 120 minutes, newest first, from a single captured end time, with a 150-second per-request timeout. Slices are capped at 24, so a 7-day request scans at most the newest 48 hours and reports the older interval in `unscanned_ranges`. A slice that times out or returns a connection or rate-limit error is recorded in `failed_ranges` (with an error category) and the scan continues; other errors still propagate. Results now always include `incomplete`, `failed_ranges` and `unscanned_ranges`, and an incomplete scan never reports "No flows matched". `total_matching` / `total_flows_in_window` sums the per-slice totals, so it is a lower bound when a slice failed or was not scanned.

### Notes

- Migration: none. Short windows (120 minutes or less) behave as before, with one request. A long-window result may be a sample of the newest slices only, and `incomplete: true` means part of the window was not seen.
- Tested with mocked console replies (offline `respx` harness), including non-overlapping slices, the 24-slice cap on a 7-day request, a failed slice with later successful data, and all slices failing.

## [0.13.1] - 2026-12-19

A change that meets the console's rate limit is sent once and no longer repeated automatically. Tool count is unchanged (231 in total with everything loaded).

### Changed

- HTTP 429 retries in the Integration API client now apply to GET requests and to the read-only POST query endpoints (`system-log/all`, `system-log/count`, listed in `client.READ_ONLY_POST_PATHS`) only. A mutating request (any other POST, PUT, PATCH or DELETE) that meets a 429 is sent once and not replayed automatically: the console may have applied the change before answering 429, so the `RATE_LIMITED` error says the write was not repeated and to check the console state before retrying. Previously every method was retried, which could repeat a mutation whose outcome was not known. No duplicate write is claimed to have occurred; this is a precaution.

### Notes

- Migration: none for reads. A script or prompt that relied on a write being repeated after HTTP 429 now gets `RATE_LIMITED` at once: check on the console whether the change was applied, then repeat it if it was not.
- Tested with mocked console replies. No live console was rate limited for this release.

## [0.13.0] - 2026-11-28

Fixed-IP (DHCP) reservations and forgetting clients, so a retired or rebuilt device can be cleaned off the console through MCP instead of the UniFi UI or raw REST calls. Network goes from 171 tools to 174 (231 in total with everything loaded).

### Added

- `list_fixed_ip_clients` (group `core`, module `client_reservations`, Tier 1): every client with an active reservation, sorted by address, with the LAN whose subnet holds the address, whether the client is online, and any enabled local DNS record. Client reads did not show reservations before.
- `set_client_fixed_ip` (Tier 2): set or clear a client's reservation by MAC, online or offline. The address must be inside the LAN (corporate or guest network) the client last connected on and not its network, broadcast or gateway address, and an address held by another active reservation is refused. The preview shows before and after and warns when a local DNS record points at a released address. The write is a partial `PUT rest/user/{id}`, read back and reported as `verified` with any `mismatches`; confirm returns `CONFLICT` if the record changed after the preview.
- `forget_client` (Tier 2): forget up to 20 offline clients in one `cmd/stamgr` `forget-sta` request. Every MAC must be a known client and none may be online, or nothing is sent. Forgetting also removes a block, so blocked clients are refused unless `include_blocked=True`. The records are read back with a short settle wait, and any still listed come back in `remaining`.
- The reads that guard these writes fail closed: a client or network list in an unexpected shape returns `UNEXPECTED_RESPONSE` instead of reading as empty, which would otherwise make every client look offline. A write the console accepted but whose read-back failed returns `executed: true, verified: null`.

### Notes

- Migration: none. The new tools are additive.
- The controller keeps a client's old `fixed_ip` after its reservation is turned off, so only records with `use_fixedip` true count as reserved, both in the list and in the "address already held" check.
- `forget-sta` answers `rc: ok` whether or not it removed anything, which is why the tool checks the MACs against the known-client list first and judges success by reading the records back.
- Network 11.0.99 stores no network id on a reservation; the network is the one whose subnet holds the address. Reserving an address on another network than the client's own needs a network override, which `set_client_fixed_ip` refuses rather than sets.
- Verified live on Network 11.0.99 before release, read-only: `list_fixed_ip_clients` matched the console's reservations; previews of clearing a reservation and of forgetting two offline clients returned the expected before, after and impact; `forget_client` refused an online client and `set_client_fixed_ip` refused an address reserved for another client. After release, the confirmed writes were run live on Network 11.0.99 to retire a decommissioned computer: `set_client_fixed_ip` cleared its reservation with a partial PUT (read back as saved; the console kept the old `fixed_ip` with `use_fixedip` false, as described above), and `forget_client` forgot its wired and Wi-Fi records in one request (both gone on the first read-back). The other reservations were unchanged.

## [0.12.0] - 2026-11-15

Port and service filters for traffic flows, so a check like "is NTP reaching the local server" can be answered from the flow log. Tool count is unchanged (171 network tools, 228 in total with everything loaded).

### Added

- `list_traffic_flows` takes `source_port` and `destination_port` (a port or a list of up to 20, matched as any of them) and `service` (a console service name such as NTP, DNS or HTTPS, upper-cased before sending). The console filters on them server-side. It rejects port ranges and unknown service names with a 400, so ranges are refused before the request.

### Fixed

- The `list_traffic_flows` and `filter_flows_by_app` docstrings said free-text search matches service names. It does not ("NTP", "ntp" and "HTTPS" all return nothing on Network 11.0.99), so a search for a service looked like no traffic. The docstrings now point to the `service` filter, and `list_traffic_flows` notes that the console can write flows to its log long after they happen, so an empty recent window does not prove there was no traffic.

### Notes

- Migration: none. The new parameters are optional and default to no filter.
- Verified live on Network 11.0.99: `destination_port=123` and `service="ntp"` both returned the same 77 flows over five hours; `destination_port=[123, 53]` with `protocol="UDP"` returned their union; a port range is refused before the request, and an unknown service name comes back as `VALIDATION_ERROR` from the console's 400.
- On that console the flow log ran more than two hours behind real time under heavy load, which is why the docstring warns that an empty recent window is not proof of no traffic.

## [0.11.1] - 2026-11-14

### Fixed

- `create_nat_rule` and `update_nat_rule` could not make exclude rules. They refused a translated address on `exclude=True`, but Network 11.0.99 rejects a DNAT or SNAT without one, even when excluded (`NatRuleInvalidParameters`: "SNAT/DNAT must have an address/port translation"); the console stores it and does not apply it. DNAT and SNAT now always need `translated_ip`, `update_nat_rule(exclude=True)` keeps the translation, and stored exclude rules keep theirs when rebuilt. Found when creating the first exclude rule on a live console.

### Notes

- Migration: none. Calls that passed before still pass, except an exclude rule without `translated_ip`, which the console never accepted.
- Verified live on Network 11.0.99: two DNAT exclude rules, a DNAT and a masquerade were created, enabled and read back `verified: true`, and traffic behaved as intended (redirected NTP answered through the hairpin; the excluded hosts still reached their upstream). Exclude rules with a lower `rule_index` are applied before the broader DNAT.

## [0.11.0] - 2026-11-14

NAT rule tools: create, update, toggle and delete gateway NAT rules (DNAT, SNAT, masquerade and exclude rules), enough to redirect hard-coded NTP or DNS to a local server. Network goes from 166 tools to 171 (228 in total with everything loaded).

### Added

- `get_nat_rule`, `create_nat_rule`, `update_nat_rule`, `toggle_nat_rule`, `delete_nat_rule` (group `security`, new module `nat_rules`; the four writes are Tier 2) on the internal v2 endpoint `/proxy/network/v2/api/site/{site}/nat`. Arguments are typed and validated in the new `nat_body.py`: interfaces per rule type, address family against `ip_version`, subnets with host bits set rejected, single translated ports and filter port ranges, one filter family per side, and no port matching with protocol `all`. Every interface, network and firewall group id is checked to exist. Create appends at the next free `rule_index` unless one is given.
- Every confirmed NAT write reads the rule list back and returns `verified`, with `mismatches` when the console saved different values or still holds a field the new body leaves out. An HTTP 200 with an empty body is reported as `executed: false`.
- Each NAT write must be confirmed with the exact arguments of a live preview (`PREVIEW_REQUIRED` otherwise) and returns `CONFLICT` when it would now send something other than what the preview showed. Results never include the raw controller response; controller strings in NAT output are stripped of control characters and capped. Addresses must be plain ASCII (IPv6 zone ids are rejected, since `ipaddress` keeps any text after `%`).
- Update merges only the fields passed into the stored rule and sends the stored record back with the new values. Its preview lists `changes`, including removed fields. Changing `nat_type` drops the old interface and translation; `exclude=True` drops the translation. Update, toggle and delete refuse predefined rules and return `CONFLICT` when the rule changed after its preview.

### Changed

- `list_nat_rules` also returns `exclude`, `logging`, `rule_index` and `is_predefined`, and passes every string field (descriptions, addresses, interfaces, filter values) through `clean_text`.

### Notes

- Migration: no breaking changes. Tools and fields are only added.
- Verified live on a UDM Pro (UniFi OS 6.0.17, Network 11.0.99) with a throwaway rule: create (disabled), update, toggle on and off, and delete, each read back with `verified: true`, and the NAT list empty afterwards. The console accepts the full stored record on PUT and fills in its own filter defaults (`firewall_group_ids: []`, false invert flags), `pppoe_use_base_interface` and `setting_preference: manual`; it omits `out_interface` on DNAT rules. Rule ids are UUIDs. The captured shape is pinned in `tests/fixtures/nat_rules_live.json`.
- The update preview's `changes` treats those console-filled filter defaults as unchanged, so only real edits are listed (found during the live run).
- Upgrade: pull or update the plugin, then reconnect the `unifi` MCP server. Rollback: check out or reinstall tag `v0.10.0`. Nothing is stored on disk, so rolling back needs no data step. NAT rules created with these tools stay on the console after a rollback; manage them in the UniFi UI.

## [0.10.0] - 2026-11-12

UniFi Network 11 support. Tested against UniFi OS 6.0.17, Network 11.0.99 and Protect 7.3.74 on a UDM Pro with read-only live checks (77 of 79 no-argument read tools, and every new or changed tool, ran against the console with writes blocked). Network goes from 160 tools to 166 (223 in total with everything loaded). Coverage is now counted by HTTP method and path: Network 82.2% (60 of 73), Protect 91.9% (68 of 74), Site Manager 64.3% (9 of 14). See [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) for the feature matrix, sources and gaps.

### Added

- Official Integration API reads (all Tier 1): `list_sites_v1` and `get_network_v1` (group `core`, module `lookups`), `list_wifi_broadcasts_v1` and `get_wifi_broadcast_v1` (group `core`, new module `wifi_official`), `list_acl_rules_v1` and `get_acl_rule_v1` (group `security`, new module `acl_official`).
- `create_zbf_policy_v1` and `update_zbf_policy_v1` take `report_flow` (Network 11+) to set `reportFlowEnabled`. Update refuses it with `VALIDATION_ERROR` on a console whose policies have no such field.
- `list_zbf_policies_v1` and `get_zbf_policy` return `report_flow_enabled` (`null` on Network 10.x).
- `get_dashboard_summary(hours=...)` reads the last 1 to 720 hours (sent as `start` and `end`) and returns `radio_activity` (channel utilization per band) and `radio_access_points` on Network 11.
- `get_device_details_v1` returns `tx_power_mode` for each radio.
- `validation.clean_text` strips control characters from untrusted display text and caps its length. The new tools and the dashboard use it.
- Vendored Network spec `docs/specs/network-11.0.99.json`, served by the console; it lists the same operations as the published 11.0.97. The Protect spec stays at 7.3.70, matching the installed 7.3 line.

### Changed

- `VERIFIED_VERSIONS` is now Network 11.0.99 and Protect 7.3.74, so `get_server_info` reports no drift on that firmware and reports drift on 10.x.
- `scripts/spec_coverage.py` counts an operation only when the code calls its path with its HTTP method. It follows paths through local helpers, local variables, constants imported from other tool modules, module-level path maps and `websockets.connect`. It expands `{kind}`-style segments from module constants, and reports operationIds and the old path-only percentage. `src/unifi_mcp/server.py` is scanned too.
- Protect stub messages (`set_camera_recording_mode`, `reboot_camera`) cite Protect 7.3.74 and the published spec 7.4.96, which still has no such endpoints.
- Protect event subscriptions accept only the `events` and `devices` channels.

### Fixed

- `toggle_zbf_policy` and `update_zbf_policy_v1` rebuild the policy and send it with PUT. On Network 11 that body left out the new `reportFlowEnabled` field, so a toggle or edit could reset a policy's flow reporting. The field is now carried through, and it is part of the preview fingerprint, so a change after the preview is refused with `CONFLICT`.
- `get_dashboard_summary` returned no APs on Network 11, because AP usage moved into the combined `most_active_apps_aps_clients` section. The tool now reads both layouts.
- `get_site_traffic_history` returned an empty result with no explanation on Network 11. The legacy `stat/report` endpoint answers ok with no rows there, so the tool now adds a `note` that points to the dashboard.

### Notes

- Migration: no breaking changes. Tools and parameters are only added. The always-loaded tool count stays at 8.
- Deferred, documented in the compatibility doc: official writes for networks, WiFi broadcasts, ACL rules, device restart, adoption and vouchers. These change live connectivity, could not be verified without changing the network, and existing legacy tools cover them. Also deferred are the Protect 7.4 additions (external arm profiles with arm and disarm, `subscribe/updates`, speaker `stop-siren`, the `antiFlicker` video mode), which need Protect 7.4.x.
- Not verified live: every write tool, `report_flow` on create and update, and ACL rule detail (the test console has no ACL rules).
- Upgrade: pull or update the plugin, then reconnect the `unifi` MCP server. Rollback: check out or reinstall tag `v0.9.0`. Nothing is stored on disk, so rolling back needs no data step.

## [0.9.0] - 2026-10-26

Zone-based firewall policies with real matching: create, update and delete policies that match IPs, subnets, ranges, networks, ports, protocol and connection state, enough to build a segmented home network (IoT, cameras, services, guest) through MCP. Network goes from 157 tools to 160 (217 in total with everything loaded). Tested against UniFi Network 10.6.106; the new policy tools were verified live by creating, updating and deleting a disabled test policy.

### Added

- `create_zbf_policy_v1`, `update_zbf_policy_v1`, `delete_zbf_policy_v1` (group `security`, module `zbf_policies_official`, all Tier 2) on the official Integration API. Policies can match source and destination IPs, subnets, ranges, networks and ports, the protocol (all, TCP/UDP, TCP, UDP, ICMP), the IP version and the connection state. Update is GET-merge-PUT with a before/after preview and merges each side by part (IP or network matcher, ports), so narrowing a rule never drops a filter; `clear_*_filters` replaces a side explicitly. Confirm is refused with `CONFLICT` if the policy changed after its preview. Only `USER_DEFINED` policies are changed or deleted. Address family must match `ip_version`, duplicates are rejected, and the preview warns when an ALLOW rule matches all traffic between two zones. Bodies are built and validated in `zbf_policy_filters.py`, with shapes checked against live policies.
- `list_clients` and `get_client` return `essid` (SSID) and `ap_mac` for Wi-Fi clients (empty for wired).
- `list_zbf_policies` returns `predefined`, `logging`, `hits` and `last_hit`. Hit counters work without syslog, so they are how a rule is observed before it is enforced.
- `UnifiClient.post` takes an optional per-request `timeout`.

### Fixed

- `create_backup`: the console takes about 40 s to build a backup, longer than the 30 s client timeout, so every call failed with an empty `HTTP error:` message. The command now waits up to 180 s.
- Request timeouts now report `<METHOD> <path> timed out (<exception>)` and note that the request may still have completed, instead of a bare `HTTP error: `. A longer per-request timeout keeps the 30 s connect timeout.
- `toggle_zbf_policy` re-read the policy at confirm time and could PUT a body that differed from the one previewed; it now returns `CONFLICT` when the policy changed after the preview, and no longer sends null fields.
- `list_zbf_policies` returned empty `source_zone_id` and `destination_zone_id` for every policy: live v2 records nest them under `source.zone_id` and `destination.zone_id`.

## [0.8.0] - 2026-10-04

Network insights, the remaining official Network endpoints, and an optional Site Manager (cloud) tool set. Network goes from 122 tools to 157, and 9 read-only cloud tools are added behind a new `load_cloud_tools` loader (8 always-loaded tools, 214 in total with everything loaded). Network OpenAPI coverage rises from 46.6% to 78.1% (57 of 73) and Site Manager coverage from 0% to 64.3% (9 of 14). Tested on UniFi Network 10.6.106 and UniFi Protect 7.2.105. The cloud tools were verified with mocked tests only.

### Added

- Routing (group `insights`, module `routing`, all Tier 1): `get_routing_table`, `list_static_routes` (reports `route_type`: nexthop-route, interface-route or blackhole), `list_traffic_routes`, `list_nat_rules`.
- Site insights (group `insights`, module `site_insights`, all Tier 1): `list_content_filters`, `list_neighbor_aps`, `get_site_traffic_history`, `list_vpn_connections`, `list_scheduled_tasks`, `list_dynamic_dns`, `get_site_settings`. These use internal or legacy endpoints and fail soft with an error dict naming the endpoint.
- Clients: `list_recent_clients` (timestamped client history, Tier 1), `get_client_v1` (official API, by UUID or MAC, Tier 1), `authorize_guest` and `unauthorize_guest` (Tier 2, guest portal bypass with optional time, data and rate limits).
- Hotspot: `list_vouchers_v1`, `get_voucher` (Tier 1), `delete_voucher` and `delete_vouchers` (Tier 2; `delete_vouchers` requires a filter and previews the matching vouchers).
- MAC ACL: `get_acl_rule_order` (Tier 1) and `reorder_acl_rules` (Tier 2).
- Lookups (group `core`, module `lookups`, all Tier 1, 14 tools): `list_wans`, `list_site_to_site_tunnels`, `list_device_tags`, `search_dpi_applications`, `list_dpi_categories`, `list_countries`, `list_switch_stacks`, `get_switch_stack`, `list_lags`, `get_lag`, `list_mc_lag_domains`, `get_mc_lag_domain`, `list_radius_profiles_v1`, `list_vpn_servers_v1`.
- Site Manager cloud tools (package `unifi_mcp.cloud`, tools in `tools/cloud`, all Tier 1): `list_cloud_hosts`, `get_cloud_host`, `list_cloud_sites`, `list_cloud_devices`, `get_isp_metrics`, `query_isp_metrics`, `list_sdwan_configs`, `get_sdwan_config`, `get_sdwan_status`.
- `load_cloud_tools`, the eighth always-loaded tool. It registers the cloud tools on demand and needs `UNIFI_CLOUD_API_KEY` (a unifi.ui.com key, separate from `UNIFI_API_KEY`). `UNIFI_CLOUD_BASE_URL` is optional and must be https on `ui.com`.
- Test fixtures for the new tools, including `tests/fixtures/cloud/`, and a test that calls the error path of list-returning tools through a FastMCP client.

### Changed

- `UNIFI_CLOUD_API_KEY` is read as a `SecretStr` and never appears in reprs or errors. Cloud 429 responses raise `CloudRateLimitError` (category `CONNECTION_ERROR`) with `rate_limited: true` and `retry_after_seconds`.
- `list_vouchers_v1`, `search_dpi_applications`, `list_countries`, `list_cloud_devices` and `get_isp_metrics` are annotated `list[dict] | dict` so a validation error is delivered as the error dict instead of failing output schema validation.
- Tier 2 map: `authorize_guest`, `unauthorize_guest` (cache category `clients`), `delete_voucher`, `delete_vouchers` (`hotspot`) and `reorder_acl_rules` (`mac_acl`) were added to the legacy map in `safety.py`.
- `get_cloud_host` returns `NOT_FOUND` unless the returned host id matches the requested id.
- `unauthorize_guest` returns `executed: false` with a message for a guest that is not authorized, and the `authorize_guest` preview adds an `impact` line when the guest is already authorized.
- `delete_vouchers` previews cap counting at 5000 and report `count_capped`. A filter with no matches returns `matched: 0` instead of a preview.
- Tests that used a real console address now use `192.0.2.1`.
- Tests that import `unifi_mcp.server` use a shared session fixture in `tests/conftest.py` that supplies placeholder `UNIFI_HOST` and `UNIFI_API_KEY` values, so the suite passes in CI where neither is set.

### Fixed

- HTTP 429 from the console is now retried. UniFi Protect's Integration API allows 10 requests per second and answers bursts with `429` and `Retry-After: 1` (measured on Protect 7.2.105), which made back-to-back Protect calls fail with a generic `CONNECTION_ERROR` and could make `load_protect_tools` report "not installed". `UnifiClient` now retries up to 3 times, honoring `Retry-After` capped at 5 seconds (exponential backoff when the header is missing or not numeric), then raises the new `RATE_LIMITED` error category. A rate-limited product probe now tells the caller to retry instead of claiming the product is missing.
- Cloud id validation accepted `.`, which httpx normalizes away, so `get_cloud_host(".")` returned the first console on the account. Ids must now start with a letter or digit.
- `get_client_v1`, `authorize_guest` and `unauthorize_guest` looked up a client by MAC with a filtered list and used the first row without checking it. The MAC is now verified, so a firmware that ignores the filter cannot cause the wrong guest to be authorized or disconnected.
- The `delete_voucher` preview read the voucher through a 30 second cache and could miss a redemption. It now reads live.
- Cloud timestamp validation requires an RFC3339 time with an offset (date-only and offset-less values are rejected locally).
- Cloud pagination logs a warning when it stops at the 20 page limit with more data pending.
- In-place list mutation was replaced with new objects in `list_recent_clients`, `search_dpi_applications`, `list_vpn_connections` and cloud pagination.

### Security

- `get_site_settings`, `list_dynamic_dns` and `list_vpn_connections` now also mask fields named like `community` (SNMP community strings), `signature` (for example `paypal_signature`), `private`, `certificate` and `configuration` (inline VPN configs), and `pem`, `cert` and `ca`, in addition to pass, secret, key, token, psk and `x_` names.
- Neighbor AP SSIDs are stripped of control characters and capped at 64 characters, and the docstring marks them as untrusted text from outside the network.
- `delete_vouchers` rejects an empty filter so it cannot delete every voucher, and the guest and voucher previews perform read-only lookups only.

### Notes

- Migration: no breaking changes to existing tools. `load_cloud_tools` adds one always-loaded tool, so the startup count is 8. The cloud tools do nothing unless `UNIFI_CLOUD_API_KEY` is set.
- Routing and site insight tools return empty lists on the test console for features that are not configured (static and traffic routes, NAT, DDNS, VPN, WireGuard), so their shapes come from tolerant formatting rather than live data. The legacy `rest/account` endpoint is deliberately not exposed because it holds `x_password`.
- `get_site_traffic_history` issues a read-only report query by POST. `list_neighbor_aps` sorts and filters on `signal` (dBm); the `rssi` field on the test console is a positive quality value.
- The official filter `name.like()` is case-sensitive and prefix-only, so `search_dpi_applications` and `list_countries` page the catalog (cached for an hour) and match substrings client-side. `clients/history` ignores `limit`, so `list_recent_clients` applies it client-side.
- Deferred review items: response size caps or summaries for `get_isp_metrics` and long `get_site_traffic_history` windows, moving the shared insight helpers into a common module, an allowlist for the `list_vpn_connections` `details` field, mapping cloud 429 responses to the new `RATE_LIMITED` category (the local client already uses it), and splitting `clients.py` (now over 400 lines).
- Site Manager connector proxy endpoints (`/v1/connector/consoles/{id}/*`) are not implemented.

## [0.7.0] - 2026-10-04

UniFi Protect expansion: PTZ presets and patrols, camera settings, RTSPS streams, Alarm Manager, live views and viewers, accessory devices, and live event streams. Protect goes from 11 tools to 40. Tested on UniFi Protect 7.2.105 (spec 7.3.70) and UniFi Network 10.6.106.

### Added

- Camera controls (group `cameras`, module `camera_controls`): `ptz_camera` (Tier 1; actions `goto` a preset slot with -1 as home, `patrol_start` slot 0-4, `patrol_stop`), `update_camera_settings` (Tier 2; OSD, LED, LCD message, mic volume 1-100, video mode, HDR, smart detect settings, validated against the spec allow-list and the camera's feature flags), `set_camera_led` (Tier 1), `disable_camera_mic_permanently` (Tier 2, irreversible).
- RTSPS streams: `get_rtsps_streams` (Tier 1, URLs masked unless `reveal_urls=True`), `create_rtsps_stream` (Tier 2), `delete_rtsps_stream` (Tier 2). Qualities: high, medium, low, package.
- Alarm Manager (new Protect group `security`, module `alarm`): `list_arm_profiles` and `get_alarm_status` (Tier 1); `arm_alarm`, `disarm_alarm`, `set_active_arm_profile`, `create_arm_profile`, `update_arm_profile`, `delete_arm_profile` and `trigger_alarm_webhook` (all Tier 2, cache category `protect_alarm`). Arm and disarm previews show the current status and active profile and return a no-op result when the alarm is already in the target state.
- Live views and viewers (group `cameras`, module `views`, all Tier 1): `get_liveview`, `create_liveview`, `update_liveview`, `list_viewers`, `get_viewer`, `set_viewer_liveview` (pass `liveview_id=None` to clear).
- Accessory devices (group `devices`, module `accessories`): `list_protect_devices`, `get_protect_device` and `list_protect_users` (Tier 1), `update_protect_device` and `run_protect_device_action` (Tier 2, cache category `protect_devices`). One generic tool set covers lights, sensors, chimes, sirens, relays, speakers, bridges, link stations, alarm hubs and fobs. Secret-looking fields (tokens, passwords, RTSPS URLs) are removed from device output.
- Live events over the Protect WebSocket (group `cameras`, module `events`, all Tier 1): `watch_protect_events`, `watch_protect_device_updates`, and live-window versions of `list_motion_events` and `list_smart_detections`. Connections use the `X-API-Key` header, follow `UNIFI_VERIFY_SSL`, and never include the key in error messages.
- Test fixtures for every new tool group in `tests/fixtures/protect/` (sanitized ids, MACs and hosts).

### Changed

- `ptz_camera` is no longer a `PRODUCT_UNAVAILABLE` stub. Its signature changed from `(pan, tilt, zoom, preset_id, confirm)` to `(camera_id, action, slot)`, and it is Tier 1 with no `confirm` parameter. Free pan, tilt and zoom is not offered by the API.
- `list_motion_events` and `list_smart_detections` are real but have no history. Protect has no REST event endpoint, so they listen on the live WebSocket for `seconds` (default 30, max 120) and return only events that occur in that window. The `limit` argument is gone, and both return a dict `{tool, window_seconds, messages_seen, count, events, note}` instead of a single-element stub list. `count` is distinct events: the add and update messages for one event id are merged, and `messages_seen` keeps the raw message volume.
- `run_protect_device_action` takes an extra optional `options` dict (siren duration and test volume, speaker volume, relay state and pulse duration, alarm hub enable, delay and duration) before `confirm`. `output_id` accepts an integer (0, 1) or a numeric string.
- `list_protect_users` returns a dict (`users`, `ulp_users`, `errors`).
- `get_alarm_status` reports `arm_profile_id` as null on firmware whose `armMode` has no `armProfileId` (Protect 7.2.105), and returns `PRODUCT_UNAVAILABLE` when the NVR exposes no `armMode` at all.
- `load_protect_tools` now has three groups: `cameras`, `devices` and `security`.
- `websockets` dependency range is now `>=14,<17` (the events tools use the `additional_headers` API).
- Protect OpenAPI coverage rises from 10.8% to 40.5% (30 of 74 operations).

### Fixed

- Relay `activate` and alarm hub `trigger` toggle the output when no state is given. `options.state` (relays) and `options.enable` (alarm hubs) are now required; toggling must be requested explicitly with `options={"toggle": True}`. Previews carry an `effect` line such as `turn output 0 ON for 500 ms` or `TOGGLE output 0 (current state unknown)`.
- `output_id` rejected integers copied from `list_protect_devices` (FastMCP failed validation on `0`) and accepted non-numeric ids. It is now validated as a non-negative integer.
- Siren `test-sound` now accepts `options.volume` (1-100), and siren play durations are validated in seconds rather than milliseconds.
- `get_protect_device` and the `update_protect_device` preview return a `NOT_FOUND` dict for an unknown device id instead of raising.
- `update_liveview` sets `layout` from the slot count when only `slots` is given, and rejects `layout` without `slots`.
- Camera setting validation: `micVolume` is 1-100 and `videoMode` excludes `homekit`, matching the PATCH schema. PTZ checks use the model name only and attempt the call when the model is unknown.
- Alarm helpers accept a `{"data": {...}}` wrapped NVR, and ids are matched with `fullmatch` so a trailing newline is rejected.
- RTSPS masking now covers nested and wrapped responses and the `delete_rtsps_stream` response.
- The stale legacy Tier 2 entry for `ptz_camera` was removed from `safety.py`.

### Security

- RTSPS URLs carry bearer tokens. They are masked in every response except `get_rtsps_streams(reveal_urls=True)`, whose docstring now warns that revealed URLs grant live video access.
- Arm and disarm previews expose the real alarm state so the user approves an accurate action, and `trigger_alarm_webhook` reports that a successful response does not confirm any alarm matched.

### Removed

- The `ptz_camera` stub signature `(pan, tilt, zoom, preset_id, confirm)` and the `PRODUCT_UNAVAILABLE` stub behavior of `list_motion_events` and `list_smart_detections`.

### Notes

- Still `PRODUCT_UNAVAILABLE` stubs: `set_camera_recording_mode` (no recording-mode field in the Integration API) and `reboot_camera` (no reboot endpoint).
- `get_alarm_status` is the tool name for the arm state (the plan document called it `get_arm_status`).
- Live checks on Protect 7.2.105 were read-only. Write paths (PTZ, settings, RTSPS create and delete, arm profiles, accessory actions) are covered by mocked tests only. The repeated `qualities=a&qualities=b` query format for `delete_rtsps_stream` is unverified against a console.
- Deferred review items: a short preview TTL or nonce for `arm_alarm` and `disarm_alarm`, an operator opt-in for `reveal_urls`, email redaction in `list_protect_users`, and replacing `get_all_pages` with `get` on Protect list endpoints (offset and limit are ignored on the tested console).

## [0.6.0] - 2026-10-04

Network official API tools, working traffic flows and insights on Network 10.6, server infrastructure (auto-discovered tool modules, tool groups, firmware drift), and OpenAPI spec tooling. This release also carries the Network 10.6 regression fixes and server hardening that were prepared as v0.5.1 and were never tagged separately.

### Added

- Tool groups. `load_network_tools` and `load_protect_tools` take an optional `groups` argument (network: `core`, `security`, `insights`; protect: `cameras`, `devices`). `"all"` and the `network:core` prefix form are accepted, and repeated calls are incremental: only the new tools register. Unknown groups return an `Unknown ... Available: ...` message.
- `list_tool_groups` (always loaded): groups, modules, tool counts and loaded state per product. The server now starts with 7 always-loaded tools.
- `UNIFI_TOOL_GROUPS` environment variable (for example `network:core,network:security,protect:cameras`). Unset loads every group; a product that is not mentioned loads all of its groups. Invalid entries fail at startup.
- `get_server_info` reports `console_versions`, `verified_versions`, `drift` and `drift_hint`, so a console firmware that differs from the tested versions (Network 10.6.106, Protect 7.2.105) is visible. Lookups are best effort and never fail the call.
- Traffic flows (rewritten on the 10.6 query endpoint): `get_blocked_flows` and `get_flow_summary` (counts by action, risk, direction and protocol, top services, and total bytes over a sample of up to 2000 flows).
- Insights (group `insights`): `get_dashboard_summary`, `get_speedtest_history`, `get_wan_status`.
- DNS policies (group `security`): `list_dns_policies`, `get_dns_policy`, `create_dns_policy` (Tier 2), `update_dns_policy` (Tier 2), `delete_dns_policy` (Tier 2). Types: A, AAAA, CNAME, MX, TXT, SRV, FORWARD_DOMAIN. New cache category `dns`.
- Traffic matching lists (group `security`): `list_traffic_matching_lists`, `get_traffic_matching_list`, `create_traffic_matching_list` (Tier 2), `update_traffic_matching_list` (Tier 2), `delete_traffic_matching_list` (Tier 2).
- Official zone-based firewall tools (group `security`): `get_zbf_policy`, `list_zbf_policies_v1`, `get_zbf_policy_order`, `toggle_zbf_policy` (Tier 2), `set_zbf_policy_logging` (Tier 2), `reorder_zbf_policies` (Tier 2), `create_zbf_zone` (Tier 2), `update_zbf_zone` (Tier 2), `delete_zbf_zone` (Tier 2).
- Device tools on the Integration API (group `core`): `get_device_statistics`, `get_device_details_v1`, `list_pending_devices`, `power_cycle_port` (Tier 2, category `devices`, previews the connected device and warns when PoE is down).
- `get_network_references`: what still references a network (devices, clients, WiFi, routes, NAT), accepting the legacy id or the Integration UUID.
- `get_event_counts`: System Log event totals grouped by category, event and type.
- `get_mutation_log` and an in-memory audit log of confirmed Tier 2 changes (secret-looking params masked). `UNIFI_PREVIEW_TTL_SECONDS` (default 600) sets how long a preview stays valid.
- `UnifiClient.get_all_pages` for Integration API `offset`/`limit` pagination with `filter` support.
- `scripts/spec_diff.py`, `scripts/spec_coverage.py`, vendored OpenAPI specs in `docs/specs/` (Network 10.6.106, Protect 7.3.70, Site Manager 1.0.0) and `docs/SPEC_MAINTENANCE.md`. `spec_diff.py` compares request bodies (including polymorphic subtypes), 2xx response schemas, parameters and limits; the console fetch honors `UNIFI_VERIFY_SSL`, refuses plain http and never follows redirects.
- `scripts/gen_tool_docs.py` generates `docs/TOOLS.md` (every tool with group, tier and description). CI runs it with `--check` and fails on a stale file. It refuses to run when tracked tool modules have unstaged edits.
- `websockets>=13` dependency.

### Changed

- Tool modules are auto-discovered: any module under `tools/<product>/` that exports `TOOLS` is loaded, with module-level `GROUP` and `TIER2_TOOLS` declarations. Module `TIER2_TOOLS` entries are merged into the `SafetyManager`; the legacy map in `safety.py` is kept (keyed by module) so existing tools stay Tier 2. A module that fails to import is skipped with a message on stderr instead of breaking the server.
- Preview-then-confirm is enforced by the server: a `confirm=True` call without a matching recent preview returns `PREVIEW_REQUIRED`. Previews are single use.
- `get_events` and `get_alarms` read the System Log on Network 10.6 (`system-log/all`). `get_events` gains `hours`, `categories`, `severities` and `page`; `get_alarms` gains `hours`. The legacy `category` argument still works (`threats` maps to the SECURITY category).
- Traffic flow tools return dict envelopes (`window_minutes`, `total_matching`, `returned`, `flows`) instead of the old `PRODUCT_UNAVAILABLE` list. `filter_flows_by_client` takes `client_ip` and/or `client_mac`. Results are a sample sorted newest first, because the console returns flows unordered. All pages of one scan share one time window.
- `delete_network` previews list the resources that still reference the network.
- `get_server_info` reports the installed package version (it was hardcoded).
- Protect stub messages name Protect 7.2.105 and spec 7.3.70.
- `list_webhooks`, `create_webhook` and `delete_webhook` are `PRODUCT_UNAVAILABLE` stubs: the notifications endpoint returns 404 on Network 10.6.106.
- Tested firmware is now UniFi Network 10.6.106 and UniFi Protect 7.2.105.

### Fixed

- `update_dns_policy` ignores response fields the policy type does not accept, so a field added by newer firmware cannot make every update fail.
- `delete_dns_policy` and `delete_traffic_matching_list` previews read the record, show what will be deleted, and return `NOT_FOUND` for an unknown id.
- `create_zbf_zone` and `update_zbf_zone` accept the legacy network ids from `list_networks` (mapped to Integration UUIDs by network name) and give a network-specific error for bad ids.
- `power_cycle_port` rejects ports with PoE disabled and warns when the port reports PoE state DOWN.
- Dashboard summaries skip unexpected response shapes instead of raising.

### Removed

- `ptz_camera` stub. The published Protect spec has PTZ endpoints, so a stub that claims PTZ is unavailable was wrong; PTZ support is planned for a later release.
- The README troubleshooting entry saying traffic flows are unavailable.

### Security

- `spec_diff.py` no longer sends the console API key over plain http, no longer ignores `UNIFI_VERIFY_SSL`, refuses redirects, and validates the console-reported spec version before using it in a file name.
- Vendored specs are published upstream content; example CIDRs in the Site Manager spec are not home-network data.

### Notes

- Integration API policy ids are UUIDs and are not the v2 `_id` values returned by `list_zbf_policies`. Use `list_zbf_policies_v1` for ids accepted by the official ZBF tools.
- `toggle_zbf_policy` uses GET then PUT because the PATCH schema (10.6.106) only accepts `loggingEnabled`. The write paths of the new tools were verified with previews and unit tests; confirmed writes were not run against a live console.
- Official-endpoint coverage from `scripts/spec_coverage.py`: Network 46.6% (34 of 73 operations), Protect 10.8% (8 of 74). Site Manager has no tools in this release (0 of 14). Coverage matches by path only, not HTTP method.
- Known limits: `reorder_zbf_policies` splits the list using the current before/after section sizes; if another admin moves policies between preview and confirm, preview again. `toggle_zbf_policy` does not yet refuse system-defined policies in the preview, and the console rejects the change.
- Upgrade: no configuration changes are required. Callers of `filter_flows_by_client` or the traffic flow tools must handle dict results instead of lists. Callers of `ptz_camera` get a missing-tool error.

## [0.5.0] - 2026-06-14

### Added

- Timestamped client history: `get_client_history` accepts `start` and `end` (epoch ms) and an `interval` (`hourly` or `daily`), and client records surface wired tx/rx byte counters so wired clients report real volume.

## [0.4.1] - 2026-06-13

### Fixed

- `list_port_forwards` now surfaces the forward target IP. The controller stores it in the `fwd` field (not `fwd_ip`) on UniFi Network 9.x, so a correctly-configured rule previously reported `fwd_ip: ""` and looked broken. Reads now prefer `fwd` and fall back to `fwd_ip`. (#5)
- `update_port_forward` no longer silently no-ops. The `/rest/portforward/{id}` PUT ignores a partial body (returns HTTP 200 with an empty `data` array but persists nothing). The tool now GETs the existing rule, merges the requested `updates` onto the full object, and PUTs the complete rule. (#5)
- `update_port_forward` now reports an empty `data` array as `executed: false` with an explanatory error instead of `executed: true`, so a non-persisting write is no longer indistinguishable from success. A missing rule id returns `executed: false` with a "not found" error. (#5)

### Added

- `update_port_forward` accepts the forward target as either `fwd` or `fwd_ip` in `updates`; both normalize to the controller's `fwd` field.
- `create_port_forward` gains an optional `pfwd_interface` parameter to bind a rule to a specific WAN interface on dual-WAN setups. `list_port_forwards` now includes `pfwd_interface` in its output. (#5)

## [0.4.0] - 2026-04-27

### Added

- `traffic_rules` tools (six total): `list_traffic_rules`, `get_traffic_rule`, `create_traffic_rule`, `update_traffic_rule`, `delete_traffic_rule`, `toggle_traffic_rule`. Wraps the UniFi v2 endpoint `/proxy/network/v2/api/site/{site}/trafficrules`. The create/update tools accept the full rule body as a free-form dict because the schema is rich and version-dependent; callers should fetch a similar existing rule via `list_traffic_rules` to discover the schema before constructing a new one.
- `tests/fixtures/traffic_rules.json` and `tests/unit/test_network_traffic_rules.py` covering the new tools (13 tests, all preview/confirmed paths plus the "not found" branch on `get_traffic_rule`).

### Fixed

- `auth.client._request` now tolerates an empty 2xx response body, treating it as an empty success dict. UniFi's v2 `DELETE /trafficrules/<id>` returns 200 with no Content-Type header and an empty body; previously this raised `UNEXPECTED_RESPONSE` and surfaced as a delete failure even though the rule was successfully removed.

### Changed

- Bumped `.claude-plugin/plugin.json` version from `0.3.1` to `0.4.0` to match `pyproject.toml`.

### Schema notes (UniFi v2 trafficrules)

Discovered while building these tools and worth documenting for callers:

- The rule label is `description`, not `name`. UniFi silently drops `name` on create.
- There is **no** `ports` field. Traffic Rules cannot filter by destination port: they match by `matching_target` (INTERNET / DOMAIN / IP / REGION / APP_CATEGORY / INTERNAL). For port-specific rules, use ZBF firewall policies (`/v2/api/site/{site}/firewall-policies`) instead.
- `target_devices` does not support an `exclude` flag. UniFi normalizes any `{"exclude": true}` field away on persist, so you cannot express "all devices on this network EXCEPT this client" in a single rule.
- `GET /trafficrules/{id}` returns 405. `get_traffic_rule` and `toggle_traffic_rule` fetch the collection and filter locally as a workaround.

## [0.3.1] - 2026-04-26

### Fixed

- `marketplace.json` plugin source path now uses `"./"` instead of `"."`. The bare `"."` form fails Claude Code marketplace schema validation with `Invalid schema: plugins.0.source: Invalid input`, so `/plugin marketplace add https://github.com/chris2ao/unifi-mcp.git` would refuse to load the catalog. The official Claude Code marketplace docs only document `"./"` or explicit subpaths for relative sources. Thanks to [@erikankrom](https://github.com/erikankrom) for catching this and submitting [#3](https://github.com/chris2ao/unifi-mcp/pull/3).

### Changed

- Bumped `.claude-plugin/plugin.json` version from `0.2.0` to `0.3.1` to match `pyproject.toml` (it had drifted out of sync since the v0.3.0 release).

## [0.3.0] - 2026-04-18

### Fixed

- `forget_device` now uses the correct UniFi command name `delete-device` (was `delete`, which the controller silently ignored on Network 10.x; the operation appeared to succeed and the device stayed in the controller).
- `forget_device` now succeeds against offline devices. The previous implementation always posted to `/cmd/devmgr`, which requires the device to be reachable so the controller can send it an unadopt command. Offline devices produced a `meta.rc: ok` response with empty `data: []` and the device stayed in the controller (silent no-op). The tool now:
  - Probes the device's `state` via `/stat/device/<mac>` and routes to `/cmd/sitemgr` when the device is offline (matching the Web UI's "Forget" button behavior on offline devices).
  - Defensively retries on `/cmd/sitemgr` when `/cmd/devmgr` returns the silent-no-op pattern (`meta.rc: ok` paired with empty `data`), in case the state probe was stale.
  - Defaults to `/cmd/sitemgr` when the state probe cannot resolve the device record (e.g., device already partly removed).

### Changed

- `forget_device` response now includes three additional fields so callers can confirm which path executed:
  - `endpoint`: the UniFi path actually called (`/cmd/devmgr` or `/cmd/sitemgr`)
  - `device_state`: `online`, `offline`, or `unknown` (from the pre-flight probe)
  - `retried_on_sitemgr`: `True` if the devmgr call silently no-opped and the tool fell back to sitemgr

### Added

- `_probe_device_state` and `_is_silent_noop` private helpers in `unifi_mcp.tools.network.devices`. The latter detects UniFi's "I parsed your request but did nothing" response shape (`meta.rc: ok` with empty `data`), which is a generally useful pattern for any mutation tool.
- Four new tests covering online-routing, offline-routing, devmgr-silent-fallback, and unknown-state-default cases (`tests/unit/test_network_devices.py`).

### Notes

This release was driven by a real-world incident on 2026-04-18 where an offline US8P60 switch could not be removed from a UDM Pro / Network 10.2.105 controller via the MCP. The Web UI's "Forget" button worked because it routes through the site-level endpoint; the previous REST surface did not. No user action is required beyond upgrading.

## [0.2.1] - 2026-04-17

### Fixed

- **Dynamic tool loaders now emit `notifications/tools/list_changed`.** After calling `load_network_tools`, `load_protect_tools`, or `load_access_tools`, the MCP client would report success ("Registered N tools") but the newly registered tools remained invisible to the client for the rest of the session, so calls like `list_clients` failed and restarting the session did not help. FastMCP 3.x registers tools on the server at runtime but does not automatically notify the client that the tool list has changed, so Claude Code (and any other `listChanged`-aware MCP client) kept serving its stale initial tool list. The three loader tools now accept a `Context` parameter and call `await ctx.session.send_tool_list_changed()` after registration so clients refresh immediately. No user action is required beyond upgrading.
- `get_server_info` now reports the correct version (`0.2.1`) instead of the stale `0.1.0` string that was carried forward from pre-release development.

## [0.2.0] - 2026-04-17

### Added

- Initial public release.
- UniFi Network tools covering devices, clients, firewalls, WiFi, VPN, topology, traffic flows, port forwarding, QoS, hotspot, RADIUS, MAC ACL, zone-based firewall, backups, webhooks, and more.
- UniFi Protect Phase 2 tools: read-only camera, motion event, recording, and smart detection access, plus `update_camera_name` and three control-tool stubs.
- UniFi Access tool loader with installation probe (tools to be implemented in a later release).
- Auth discovery sweep with per-endpoint success/failure reporting via `get_auth_report`.
- Site UUID resolver, TTL response cache, and safety manager with preview/confirm flow for destructive operations.
- Lazy per-product tool loading to keep the initial tool list small.
- Claude Code plugin bundle with installation guide, setup instructions, and API reference.

[0.14.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.14.0
[0.13.2]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.13.2
[0.13.1]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.13.1
[0.13.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.13.0
[0.12.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.12.0
[0.11.1]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.11.1
[0.11.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.11.0
[0.10.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.10.0
[0.9.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.9.0
[0.8.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.8.0
[0.7.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.7.0
[0.6.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.6.0
[0.5.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.5.0
[0.4.1]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.4.1
[0.4.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.4.0
[0.3.1]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.3.1
[0.3.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.3.0
[0.2.1]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.2.1
[0.2.0]: https://github.com/chris2ao/unifi-mcp/releases/tag/v0.2.0
