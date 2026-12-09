# Monitoring

The `moav` package ships no Grafana and no Prometheus. It is monitored through DappNode's **DMS** package: the package ships four scrape targets and four dashboards as release files, and DMS picks them up. DMS is optional; without it the package runs the same.

## From a daemon to a panel

```
sing-box --Clash API, localhost--> exporter in `moav-singbox`  :9102 --+
Xray --snapshots on `metrics`----> exporter in `moav-exporters` :9103 --+--> DMS Prometheus --> DMS Grafana
awg --state on `awgmetrics`------> exporter in `moav-exporters` :9587 --+
telemt --API, localhost----------> exporter in `moav-telemt`    :9104 --+
```

Each exporter sits where it can read its data without a control API crossing the network.

| Protocol service | Where the numbers come from | Exporter runs in | Scrape target | `job` label |
|---|---|---|---|---|
| `moav-singbox` (Reality, Shadowsocks-2022, Snell) | sing-box's Clash API on `127.0.0.1:9090`, polled every 15 seconds; user names from the scrubbed log | `moav-singbox`, beside sing-box | `moav-singbox.moav.public.dappnode:9102` | `singbox-users` |
| `moav-xray` (XHTTP) | Xray's stats API, read inside `moav-xray` every 15 seconds and written as snapshot files to the `metrics` volume; the access log on the same volume | `moav-exporters` | `moav-exporters.moav.public.dappnode:9103` | `xray-users` |
| `moav-awg` (AmneziaWG) | `awg show`, read inside `moav-awg` every 5 seconds and written, filtered, to the `awgmetrics` volume | `moav-exporters` | `moav-exporters.moav.public.dappnode:9587` | `amneziawg` |
| `moav-wstunnel` (AmneziaWG over wstunnel) | **None, on purpose.** The tunnel carries AmneziaWG, so a user's traffic and last handshake show in the `moav-awg` series above, whichever way they connect. wstunnel's server has no metrics endpoint, and logs warnings only | | | |
| `moav-telemt` (Telegram MTProxy) | telemt's API on `127.0.0.1:9091` (read-only), polled every 15 seconds | `moav-telemt`, beside telemt | `moav-telemt.moav.public.dappnode:9104` | `telemt-api` |

The targets are in [moav/prometheus-targets.json](../moav/prometheus-targets.json). Every series also carries `package="moav.public.dappnode.eth"`. DMS scrapes every 10 seconds.

The exporters answer while the protocol services idle, so a target is up whenever its container is. The exporters are MoaV's own, unmodified; why each one sits where it does is in [moav/README.md, "Metrics"](../moav/README.md#metrics).

## Counters

The traffic and connection series are cumulative counters, and they live inside the containers. Nothing persists them.

- **sing-box and Xray:** the exporter counts in memory. The count starts again at 0 when the container restarts, and so on every reinstall.
- **AmneziaWG:** the counters belong to the tunnel interface. They start again at 0 when `moav-awg` restarts.

The dashboards use range queries (`increase()` over the selected time), which ride over a reset. So a panel's total covers the time range you select, within DMS's history: 15 days by default, set node-wide in DMS. There are no lifetime totals ([Known limitations](../README.md#known-limitations)).

## Series

Per protocol:

| Series | Labels | What it counts |
|---|---|---|
| `singbox_protocol_bytes_up`, `singbox_protocol_bytes_down` | `protocol` | Bytes per sing-box inbound |
| `singbox_protocol_connections` | `protocol` | Connections per sing-box inbound |
| `xray_inbound_upload_bytes`, `xray_inbound_download_bytes` | `inbound` | Bytes per Xray inbound |
| `amneziawg_peer_transfer_rx_bytes`, `amneziawg_peer_transfer_tx_bytes` | `name`, `public_key`, `country` | Bytes from a peer (`rx`) and to a peer (`tx`) |
| `telemt_api_octets_total` | none | Bytes relayed for all Telegram proxy clients, both directions. One figure for everyone: MoaV's exporter leaves the user names out |
| `telemt_api_connections_current`, `telemt_api_up`, `telemt_api_gate_accepting` | none | Open client connections; whether the exporter reaches telemt's API; whether telemt takes connections |

The label values that exist:

- sing-box: `protocol="<type>/<tag>"`. `vless/vless-reality-in` is Reality and `shadowsocks/shadowsocks-in` is Shadowsocks-2022.
- Xray: `inbound="<tag>"`. `vless-xhttp-reality` is XHTTP.
- AmneziaWG has no inbounds. Its series are per peer, and `name` is the user.
- Telegram MTProxy has one inbound and no per-user series. Its panels cover traffic, connections and the health of the links to Telegram. In MoaV's default direct mode (`use_middle_proxy = false`, as rendered) the middle-proxy pool panels read 0 and the data-centre round-trip series are empty.

For example:

```promql
singbox_protocol_bytes_down{package="moav.public.dappnode.eth", protocol="vless/vless-reality-in"}
xray_inbound_download_bytes{package="moav.public.dappnode.eth", inbound="vless-xhttp-reality"}
increase(amneziawg_peer_transfer_tx_bytes{package="moav.public.dappnode.eth"}[5m])
```

Per user and overall:

| Series | Labels | What it is |
|---|---|---|
| `singbox_user_connections`, `singbox_user_active` | `user` | Connections per user; whether the user is active |
| `singbox_active_connections`, `singbox_active_users`, `singbox_total_users` | | Open connections, active users, users seen |
| `xray_user_connections`, `xray_user_upload_bytes`, `xray_user_download_bytes`, `xray_user_active` | `user` | Per user, through XHTTP |
| `xray_total_connections`, `xray_active_users`, `xray_total_users` | | Overall, through XHTTP |
| `amneziawg_peer_active`, `amneziawg_peer_latest_handshake_seconds` | `name`, `public_key`, `country` | Whether a peer has a recent handshake, and when |
| `amneziawg_peers_total` | | Configured peers. 0 when the interface is down |

Things to know when reading them:

- **Country comes from a local GeoIP database, and AmneziaWG has none.** sing-box and Xray series (`singbox_connections_by_country`, `xray_connections_by_country` and the `*_active_users_by_country` gauges) carry the country of the client's address, from DB-IP's free country database. The `moav-exporters` container downloads it from `download.db-ip.com` when it starts with none and once a month after that, and the exporters load the new file by restarting (their country totals restart at 0, which Prometheus reads as a counter reset). Nothing about users is sent: it is a download of a public file. The AmneziaWG exporter reports `XX`, because the state `moav-awg` publishes leaves the client address out on purpose ([PRIVACY.md](PRIVACY.md)). If the download has never worked, every country is `XX`.
- **The AmneziaWG byte counters move in steps.** The exporter reads them from `awg show`, which prints three significant digits.
- **sing-box traffic is sampled.** The exporter polls open connections every 15 seconds, so a connection that opens and closes between two polls is missing from the per-protocol series.
- **A multiplexed client counts as sessions.** MoaV's Shadowsocks-2022 client config turns multiplexing on, and sing-box logs a stream without the user name. `singbox_user_connections` then counts sessions, not requests.
- **`singbox_version_info` is missing for the first three hours** after `moav-singbox` starts.
- **`singbox_user_connections` can lag.** With the MoaV release this package pins, the scrubbed log is written in 4 kB blocks, so a few connections may not show until more follow. The fix is MoaV#403, not released yet.

## Dashboards

Four dashboards, in the package root because DappNode only looks there:

| File | Title in Grafana | uid in the file | uid after DMS imports it |
|---|---|---|---|
| [singbox-grafana-dashboard.json](../moav/singbox-grafana-dashboard.json) | MoaV - sing-box | `moav.public-singbox` | `moav-public-singbox` |
| [xray-grafana-dashboard.json](../moav/xray-grafana-dashboard.json) | MoaV - Xray (XHTTP) | `moav.public-xray` | `moav-public-xray` |
| [amneziawg-grafana-dashboard.json](../moav/amneziawg-grafana-dashboard.json) | MoaV - AmneziaWG | `moav.public-amneziawg` | `moav-public-amneziawg` |
| [telemt-grafana-dashboard.json](../moav/telemt-grafana-dashboard.json) | MoaV - Telegram MTProxy | `moav.public-telemt` | `moav-public-telemt` |

To open them: Grafana at `http://dms.dappnode`, folder **moav.public dashboards**.

They are MoaV's own dashboards with two changes: the datasource points at DMS's Prometheus, and the uid carries the package's short name. **Do not edit them by hand.** `moav/scripts/gen-dms-dashboards.py` generates them from MoaV at the pinned release, and `--check` fails when a committed file differs.

What the panels mean is described for MoaV's own stack in [MoaV Monitoring Stack](https://moav.sh/docs/MONITORING/). That page is about a MoaV server that runs its own Grafana and Prometheus; its setup, ports and commands do not apply here. Two panel groups stay empty or flat in this package: the AmneziaWG country panels (always `XX`) and the sing-box site-analytics row (not shipped).

## DMS reads targets again only on a version change

DMS keeps one record per package, with the version it last imported. It reads `prometheus-targets.json` and the dashboards again **only when the package's version changes**.

- A reinstall at the same version leaves Prometheus scraping the old targets. A target that moved shows as down.
- So whenever a target or a dashboard changes, raise the version: `dappnode_package.json` and the image tags in `docker-compose.yml`.
- A real release always has a new version. This matters in the development loop.

Seen on the test node: the sing-box target moved from `moav-exporters` to `moav-singbox`, and it stayed down until the version went from 0.1.0 to 0.1.1. The bump to 0.1.3 added the AmneziaWG target and dashboard, and DMS picked both up, as it did for the telemt target and dashboard at 0.1.8. At 0.2.0 the service keys changed (`moav-` prefix) and DMS picked up the new target names and dashboards.

## Looking at Prometheus on the node

On the test node, DMS's Prometheus answers at `172.33.0.13`, on Prometheus' default port 9090, from the node's own shell:

```bash
curl -s http://172.33.0.13:9090/api/v1/query \
  --data-urlencode 'query=up{package="moav.public.dappnode.eth"}'
```

All four targets should report `1`.

**Do not confuse it with `172.33.1.7`.** That is DAPPMANAGER: the service `dev-install.sh` talks to, and not a Prometheus.

`172.33.0.13` is the address that container has on the test node. On another node, read it from the container:

```bash
docker ps --format '{{.Names}}' | grep -i prometheus
docker inspect <that name> \
  --format '{{(index .NetworkSettings.Networks "dncore_network").IPAddress}}'
```

## Who can see the metrics

Every package on the node shares DappNode's network, so any of them can read these exporters. What the metrics hold, and what they do not, is in [PRIVACY.md](PRIVACY.md).
