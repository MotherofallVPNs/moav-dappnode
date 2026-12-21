# Architecture

How the `moav` DappNode package is put together, as it is in this tree. The build record, with every check that was made, is [moav/README.md](../moav/README.md).

## One package, seven services

`moav.public.dappnode.eth` is one DappNode package, and a DappNode package is one compose project. It runs seven containers: the control plane, five protocol services and one exporter service. It needs no domain and no TLS certificate ("domainless"): every protocol in it either borrows the TLS identity of an existing website (Reality) or uses none.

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
                                 | moav-admin |  control      |              |
                                 |  plane     |               v              v
                                                         +-------------------------+
                                                         |     moav-exporters      |
                                                         +-------------------------+
                                       geoip volume: moav-exporters writes, moav-singbox reads

   DMS scrapes moav-singbox:9102, moav-exporters:9103, moav-exporters:9587, moav-telemt:9104
```

| Service | What it runs | Runs as | Published ports | Inside DappNode only |
|---|---|---|---|---|
| `moav-admin` (main service) | The control plane: makes the keys and users, renders every protocol's config to the `configs` volume, bumps `.generation`, hands the owner the admin URL and password through DAPPMANAGER's `data-send`, and serves the admin page (users, bundles, status, settings) | uid 2000 | none | `:8443`, as `http://moav.public.dappnode:8443` |
| `moav-singbox` | sing-box under MoaV's entrypoint: Reality, Shadowsocks-2022, Snell. MoaV's sing-box exporter runs beside it | uid 2000 | 4443/tcp, 8388/tcp, 8388/udp, 8389/tcp | exporter on `:9102` |
| `moav-xray` | Xray under MoaV's entrypoint: VLESS over XHTTP with Reality | uid 2000 | 2096/tcp | none |
| `moav-telemt` | Telegram MTProxy (telemt, Fake-TLS) under MoaV's entrypoint. MoaV's telemt exporter runs beside it | uid 2000 | 993/tcp | exporter on `:9104` |
| `moav-wstunnel` | wstunnel's server under MoaV's entrypoint: AmneziaWG inside a WebSocket. It forwards to `moav-awg.moav.public.dappnode:51821` and to nothing else | uid 2000 | 8080/tcp | none |
| `moav-awg` | AmneziaWG, the userspace `amneziawg-go`, under MoaV's entrypoint | root, gid 2000 | 51821/udp | none |
| `moav-exporters` | MoaV's Xray exporter and its AmneziaWG exporter, and the one writer of the GeoIP database | `nobody` (65534) | none | `:9103`, `:9587` |

Each service is reachable inside DappNode's network as `<service>.moav.public.dappnode`, and every service also gets a bare name (`<service>`) on the network all packages share. That is why each service key starts with `moav-`: a bare `admin`, `xray` or `exporters` could collide with another package's service. The main service keeps the short alias `moav.public.dappnode`. The admin page is never published to the internet: every published port is forwarded by UPnP.

Every service has `cap_drop: ALL` and `no-new-privileges`. `moav-awg` is the one exception to "no capabilities": it adds `NET_ADMIN` and the device `/dev/net/tun`, which a tunnel needs. `moav-telemt` and `moav-wstunnel` add nothing (telemt asked for `NET_BIND_SERVICE` until 0.4.0 and did not need it). The reasons, and why 4443 and 80 bind without `NET_BIND_SERVICE`, are in [moav/README.md, "Capabilities"](../moav/README.md#capabilities).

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

MoaV renders its configs on the host and bind-mounts them. DappNode allows no bind mounts, so here `moav-admin` renders them and a config arrives on the `configs` volume. Each protocol service has a thin `dappnode-entrypoint.sh` in front of MoaV's own, unmodified entrypoint:

1. **Wait.** Until the volume holds this service's config and `configs/.generation` (written last, so the set is whole), the service idles. It does not exit, so there is no restart loop. It checks again every 10 seconds. A protocol that is switched off has its config removed, and its service idles the same way.
2. **Pin.** When both are there, the service makes a private runtime copy and overwrites the parts that must not be left to a rendered config (below). The copy on `configs` is not touched.
3. **Hand over.** MoaV's entrypoint starts the daemon on that copy.
4. **Watch.** A background loop polls `.generation` every 5 seconds. The generation changes when an installed config does. If this service's own config differs from the one it started on, the service exits cleanly, Docker's `restart: unless-stopped` starts it again, and step 2 pins the new config. `moav-awg` is the exception: it strips the new config the way MoaV's entrypoint does and applies it with `awg syncconf`, so a peer is added or removed with no tunnel dropped, and it exits only when the interface section changed or the config is gone.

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

**All three phases of [DESIGN-control-plane.md](DESIGN-control-plane.md) are built** (version 0.5.0). [moav/CONTROL_PLANE.md](../moav/CONTROL_PLANE.md) says where it lives and what the protocol services expect of a config.

| Part | State |
|---|---|
| `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel`, `moav-awg`: start on a config, with the pins above, and follow a changed generation | Built, checked on the test node |
| Exporters, scrape targets, dashboards | Built, checked on the test node |
| `moav-admin`: the reconcile (keys in `state/server/`, users, server configs, `.generation`), run at every start | **Built** |
| Setup wizard | **Read.** The seven toggles, the Reality target, the telemt front domain and the user count are read from `moav-admin`'s environment at every start |
| Admin password: made on first start, stored as a hash, handed over once through `data-send`; the admin URL at every start | **Built** |
| Admin UI on 8443, never published: login, overview, users, each user's bundle (`moav://` link and QR, per-protocol files, client guide), rendered on demand in memory | **Built** |
| Public address for the bundles | **Built.** DappNode's global `PUBLIC_IP`, or `HOSTNAME` if the owner picks it (`state/admin/settings.json`), through the manifest's `globalEnvs` |
| Reload without Docker access | **Built.** A watcher in each protocol service; `awg syncconf` for AmneziaWG |
| Protocol toggles | **Built.** A protocol that is off has its config removed and its service idles |
| Create (one or a batch), revoke, regenerate users; `INITIAL_USERS` raised after install; last seen from the metrics | **Built**, phase 2 |
| Status page (enabled, configured, listening, serving, last restart per protocol; AmneziaWG peers; telemt live), password rotation, IP or host name, reachability check with UPnP and CGNAT warning | **Built**, phase 3 |
| Donate page: configs donated to MahsaNet (Reality and XHTTP), name prefix, withdraw | **Built**, 0.5.3 |

What comes from MoaV, by checksum: its libraries (`keys.sh`, `sing-box.sh`, `xray.sh`, `amneziawg.sh`, `telemt.sh`, `moav-bundle.sh`, `bundle-readme.sh`), `generate-user.sh`, the sing-box and Xray config templates, and the stylesheet of its admin page. Its `bootstrap.sh` and `user-add.sh` are not reused: the reconcile does their work without Docker or host paths, in the same order.

Two things the package changes in MoaV's code at build time, each checked to hit exactly one line: the three places that write Reality's port as 443 read `PORT_REALITY` instead (4443 here), and a stand-in `wg` does `genkey` and `pubkey` with openssl. Neither is copied into the repo.

One decision in the design text was not followed: there is no separate server-wide Telegram secret. MoaV makes one telemt secret per user and keeps it with the user, and so does the reconcile.

### MahsaNet donation (0.5.3)

The Donate page gives configs to MahsaNet's pool the way MoaV's own admin and `moav donate` do, for Reality and XHTTP only. It is the control plane's users, flagged: `bin/reconcile.sh create-donated` makes `mahsa-NN` users with a `donated` marker in `state/users/<name>/`, and the same render gives such a user a sing-box Reality entry and an Xray entry and nothing else (no Shadowsocks, Snell, AmneziaWG peer, wstunnel or Telegram secret). `app/donate.py` takes the `vless://` link from the bundle as the user page renders it, in memory, validates it as MoaV does and posts it with `app/mahsanet.py` (stdlib client, one call a second, 429 back-off). `state/admin/mahsanet.json` is the ledger, written after each accepted config; `state/admin/mahsanet.key` is the API key, 0600, written by the page only. Withdraw deletes at MahsaNet first and then revokes through the phase 2 path, and still revokes when MahsaNet is down, leaving the configs marked to delete. Strangers exit through the node's own IP: the egress isolation that holds for every user holds for them. [DESIGN-control-plane.md](DESIGN-control-plane.md), section 9.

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

Two more packages ship as standalone installs. They donate bandwidth to a relay network; traffic does not leave from the operator's IP address, so they suit an operator who does not want to be an exit.

| Package | What it is | State |
|---|---|---|
| `moav-snowflake.public.dappnode.eth` | A [Tor Snowflake](https://moav.sh/docs/protocols/#tor-snowflake) proxy with a cumulative exporter and a dashboard. Meant to replace DappNode's own Snowflake package | Published, v0.1.0. Docs in `moav-snowflake/` ([RELEASES.md](RELEASES.md)) |
| `moav-conduit.public.dappnode.eth` | [Psiphon Conduit](https://moav.sh/docs/protocols/#psiphon-conduit) | Published, v1.0.0. Docs in `moav-conduit/` ([RELEASES.md](RELEASES.md)) |

They are separate packages because DappNode caps a compose file at 10 KB, and because a relay is useful on its own ([DECISIONS.md](DECISIONS.md), section 11).
