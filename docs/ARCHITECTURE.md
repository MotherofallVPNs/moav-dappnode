# Architecture

How the `moav` DappNode package is put together, as it is in this tree. The build record, with every check that was made, is [moav/README.md](../moav/README.md).

## One package, seven services

`moav.public.dappnode.eth` is one DappNode package, and a DappNode package is one compose project. It runs seven containers: a controller, five protocol services and one exporter service. It needs no domain and no TLS certificate ("domainless"): every protocol in it either borrows the TLS identity of an existing website (Reality) or uses none.

```
                       internet
                          |
     4443, 8388, 8389     2096        993        8080         51821/udp
        |                  |          |           |               |
        v                  v          v           v               v
   +--------------+  +-----------+ +-------------+ +---------------+ +-----------+
   | moav-singbox |  | moav-xray | | moav-telemt | | moav-wstunnel |>| moav-awg  |
   | + its        |  |           | | + its       | | (forwards to  | |           |
   |   exporter   |  |           | |   exporter  | |  moav-awg)    | |           |
   +------+-------+  +-----+-----+ +------+------+ +-------+-------+ +-----+-----+
          ^  configs (read-only; wstunnel reads only its path secret)  ^
          +----------------------------+--------------------------------+
                                       |                   metrics      awgmetrics
                                 +------------+            (xray)         (awg)
                                 | moav-admin |  stub         |              |
                                 +------------+               v              v
                                                         +-------------------------+
                                                         |     moav-exporters      |
                                                         +-------------------------+
                                       geoip volume: moav-exporters writes, moav-singbox reads

   DMS scrapes moav-singbox:9102, moav-exporters:9103, moav-exporters:9587, moav-telemt:9104
```

| Service | What it runs | Runs as | Published ports | Inside DappNode only |
|---|---|---|---|---|
| `moav-admin` (main service) | **Stub.** A static placeholder page. Meant to become the control plane: keys, users, configs, the admin page | uid 2000 | none | `:80`, as `http://moav.public.dappnode` |
| `moav-singbox` | sing-box under MoaV's entrypoint: Reality, Shadowsocks-2022, Snell. MoaV's sing-box exporter runs beside it | uid 2000 | 4443/tcp, 8388/tcp, 8388/udp, 8389/tcp | exporter on `:9102` |
| `moav-xray` | Xray under MoaV's entrypoint: VLESS over XHTTP with Reality | uid 2000 | 2096/tcp | none |
| `moav-telemt` | Telegram MTProxy (telemt, Fake-TLS) under MoaV's entrypoint. MoaV's telemt exporter runs beside it | uid 2000 | 993/tcp | exporter on `:9104` |
| `moav-wstunnel` | wstunnel's server under MoaV's entrypoint: AmneziaWG inside a WebSocket. It forwards to `moav-awg.moav.public.dappnode:51821` and to nothing else | uid 2000 | 8080/tcp | none |
| `moav-awg` | AmneziaWG, the userspace `amneziawg-go`, under MoaV's entrypoint | root, gid 2000 | 51821/udp | none |
| `moav-exporters` | MoaV's Xray exporter and its AmneziaWG exporter, and the one writer of the GeoIP database | `nobody` (65534) | none | `:9103`, `:9587` |

Each service is reachable inside DappNode's network as `<service>.moav.public.dappnode`, and every service also gets a bare name (`<service>`) on the network all packages share. That is why each service key starts with `moav-`: a bare `admin`, `xray` or `exporters` could collide with another package's service. The main service keeps the short alias `moav.public.dappnode`. The admin page is never published to the internet: every published port is forwarded by UPnP.

Every service has `cap_drop: ALL` and `no-new-privileges`. `moav-awg` is the one exception to "no capabilities": it adds `NET_ADMIN` and the device `/dev/net/tun`, which a tunnel needs. `moav-telemt` adds `NET_BIND_SERVICE` and nothing else, the allowance the roadmap gives; it binds 993 without it. `moav-wstunnel` adds nothing. The reasons, and why 4443 and 80 bind without `NET_BIND_SERVICE`, are in [moav/README.md, "Capabilities"](../moav/README.md#capabilities).

### Volumes

| Volume | Holds | Written by | Read by | In the backup |
|---|---|---|---|---|
| `state` | Keys and users (empty today) | `moav-admin` | `moav-admin` | yes |
| `configs` | The server configs: `sing-box/config.json`, `xray/config.json`, `telemt/config.toml`, `amneziawg/awg0.conf`, and the wstunnel path secret `wstunnel/path.secret` | `moav-admin` (nothing writes it today) | `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel`, `moav-awg`, read-only | yes |
| `logs` | sing-box's scrubbed log and its cache | `moav-singbox` | `moav-singbox` | no |
| `metrics` | Xray's stats snapshots and access log | `moav-xray` | `moav-exporters`, read-only | no |
| `awgmetrics` | AmneziaWG's filtered peer state and the peer names | `moav-awg` | `moav-exporters`, read-only | no |
| `geoip` | The country database (DB-IP lite), downloaded at start and monthly | `moav-exporters` | `moav-singbox`, read-only | no |

DappNode gives a package no network of its own: every package on a node shares the same two networks. So the services share data through these volumes, and every control API stays on `127.0.0.1` inside its own container.

## How a protocol service starts

MoaV renders its configs on the host and bind-mounts them. DappNode allows no bind mounts, so here a config arrives on the `configs` volume. Each protocol service has a thin `dappnode-entrypoint.sh` in front of MoaV's own, unmodified entrypoint:

1. **Wait.** With no config on the volume the service idles. It does not exit, so there is no restart loop. It checks again every 10 seconds.
2. **Pin.** When a config appears, the service makes a private runtime copy and overwrites the parts that must not be left to a rendered config (below). The copy on `configs` is not touched.
3. **Hand over.** MoaV's entrypoint starts the daemon on that copy.

A config is read once, at start. A changed config needs a restart of that service: nothing reloads yet (see [Control plane status](#control-plane-status)).

What is pinned, whatever a rendered config says:

| Service | Pinned | Why |
|---|---|---|
| `moav-singbox`, `moav-xray`, `moav-awg` | Egress isolation is on. It is not a setting | Users must not reach the owner's network |
| `moav-singbox` | The Clash API listens on `127.0.0.1:9090`, behind a secret made at every start and never stored | The API lists every client address next to its destination |
| `moav-singbox` | `/tmp` is emptied at every start | Otherwise a restart turns MoaV's log scrubbing off |
| `moav-xray` | The stats API is `StatsService` alone, on `127.0.0.1:10085` | With more services the API can add users and inbounds |
| `moav-telemt` | The listen port is 993 | The package publishes that port and no other |
| `moav-telemt` | The API listens on `127.0.0.1:9091`, read-only, and the raw metrics on `127.0.0.1:9090` | The API lists users and can change the config unless it is read-only. The exporter that polls it runs in the container |
| `moav-telemt` | `show = []`, `beobachten = false`: no `tg://proxy` link in the log, no per-address observation | telemt prints every user's link, secret included, at start, and by default keeps client addresses with TLS fingerprints for ten minutes |
| `moav-wstunnel` | The one destination a client may ask for: `moav-awg.moav.public.dappnode:51821` (`--restrict-to`). Plain `ws://` on 8080, no domain | A wstunnel server forwards where the client says. Without the pin it would be a relay into DappNode's network |
| `moav-wstunnel` | The path secret is required, 16 to 128 characters of `A-Z a-z 0-9 _ -`; the log level is `warn` | MoaV's entrypoint starts with an open path when there is no secret. At the default level wstunnel logs every client's address |
| `moav-awg` | `ListenPort = 51821`. `PostUp` and `PostDown` are never run | The package publishes that port and no other |
| `moav-awg` | The state handed to the exporter is filtered | The full state carries client addresses and the obfuscation parameters |

## Egress isolation

People who use the server reach the public internet and nothing else. Private ranges, carrier-grade NAT, link-local and loopback addresses, and DappNode's own networks (`172.33.0.0/16`, `10.20.0.0/24`) are blocked, by address and by a name that resolves to one. The rules come from MoaV's `scripts/lib/egress-isolation.sh`; the package only makes sure they cannot be switched off.

It was checked over TCP through Reality, XHTTP and AmneziaWG on the test node, and over UDP through AmneziaWG, which is also the path of AmneziaWG over wstunnel. One gap is known: UDP through sing-box ([Known limitations](../README.md#known-limitations)).

**AmneziaWG over wstunnel adds no new exit.** A wstunnel client names a destination, so the server pins it with `--restrict-to` to `moav-awg`'s UDP port; a request for anything else is refused (checked: a different host, a different port, and a wrong or missing path prefix, from outside). What the tunnelled client then reaches is filtered by AmneziaWG's own rules, checked with the same probes as a direct AmneziaWG client.

**Telegram MTProxy has no such switch, and needs none.** MoaV's telemt entrypoint has no `EGRESS_ISOLATION`, and the rules are not installed there. A telemt client cannot name a destination: an MTProto connection carries a Telegram data-centre number, not an address, and telemt maps it to Telegram's own addresses. The one other place it dials is the front site named by the owner (`dl.google.com:443`), for connections that are not MTProxy. On the test node a live session showed exactly two peers in the container: the client and `149.154.167.51:443` (data centre 2). A plain TLS client that asked for the SNI `169.254.169.254` was answered with the front site's certificate, so the name a client sends does not choose the destination.

## Control plane status

**The package-side control plane is not designed and not built.** [moav/CONTROL_PLANE.md](../moav/CONTROL_PLANE.md) lists what is stubbed, nine requirements and nine open decisions. In short:

| Part | State |
|---|---|
| `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel`, `moav-awg`: start on a config, with the pins above | Built, checked on the test node |
| Exporters, scrape targets, dashboards | Built, checked on the test node |
| `moav-admin` service | **Stub.** One static page. No keys, no users, no configs |
| Setup wizard | The ten values are stored as environment on `moav-admin`. **Nothing reads them** |
| Keys and secrets generated in the container | Not built |
| Server configs rendered to `configs` | Not built |
| Users: add, revoke, list, client bundles | Not built |
| Reload on a changed config, without Docker access | Not built. A restart of the service is needed |
| Protocol toggles | Not built. A service idles only when it has no config |
| Admin page with a login | Not built |
| Public address for the client configs | Not built. The manifest declares no `globalEnvs` |

So, as shipped, no config is ever written, the five protocol services idle, and the package relays nothing. Every end-to-end check so far used server configs written to the `configs` volume by hand, with the keys, the user and the client config made outside the package.

One decision in that file is taken and built: the sing-box exporter runs inside the `moav-singbox` container, so the Clash API never leaves localhost.

## What comes from MoaV

Nothing from MoaV is copied into this repo. The Dockerfiles fetch MoaV's entrypoints, its egress-isolation library and its exporters at the release named in `dappnode_package.json`, each checked against a SHA-256. The dashboards are derived from MoaV's by `moav/scripts/gen-dms-dashboards.py`.

| Input | Version |
|---|---|
| MoaV | v2.5.2 |
| sing-box | v1.14.6 |
| Xray-core | v26.11.9 |
| telemt | 3.5.17 |
| wstunnel | v11.1.0 |
| amneziawg-go | v3.1.20261116 |
| amneziawg-tools | v3.1.20260812 |

How each is pinned, and how to bump one: [moav/README.md, "Pins"](../moav/README.md#pins).

## Not in the package

- **WireGuard.** The package's tunnel is AmneziaWG only. It ships no WireGuard service, exporter, dashboard or toggle, and stays off 51820/udp, which belongs to DappNode's own WireGuard package. That package remains the owner's private way into the node.
- **Anything that needs a domain or a certificate:** Trojan, Hysteria2, CDN-fronted connections, DNS tunnels. A later, separate design.
- **Grafana and Prometheus.** Monitoring goes through DappNode's DMS package ([MONITORING.md](MONITORING.md)).

## The relay packages

Two more packages are planned as standalone installs. They donate bandwidth to a relay network; traffic does not leave from the operator's IP address, so they suit an operator who does not want to be an exit.

| Package | What it is | State |
|---|---|---|
| `moav-snowflake.public.dappnode.eth` | A [Tor Snowflake](https://moav.sh/docs/protocols/#tor-snowflake) proxy with a cumulative exporter and a dashboard. Meant to replace DappNode's own Snowflake package | Developed separately from this tree. Its docs arrive with it, in `moav-snowflake/` |
| `moav-conduit.public.dappnode.eth` | [Psiphon Conduit](https://moav.sh/docs/protocols/#psiphon-conduit) | Not started ([ROADMAP.md](ROADMAP.md), Phase 3) |

They are separate packages because DappNode caps a compose file at 10 KB, and because a relay is useful on its own ([DECISIONS.md](DECISIONS.md), section 11).
