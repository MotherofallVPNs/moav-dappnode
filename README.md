# moav-dappnode

DappNode packages for [MoaV](https://github.com/MotherofallVPNs/MoaV) (Mother of All VPNs), the open-source, self-hosted, multi-protocol censorship-circumvention stack.

This repo is private for now. It holds the design docs and the core package, [`moav/`](moav/): one DappNode package that runs a MoaV server with no domain and no certificate. The package installs on a DappNode, runs, and is monitored through DMS. **As shipped it relays nothing:** the part that creates keys, users and client configs (the control plane) is a stub. Reality, Shadowsocks-2022, XHTTP and AmneziaWG were each checked end to end on a test node, with configs written by hand.

## Status

| Phase | What | State |
|---|---|---|
| 0 | MoaV prerequisite (egress isolation in core) | Released in MoaV. The package pins it at v2.5.2 |
| 1 | `moav-snowflake` package, replacing DappNode's Snowflake | Developed separately; not in this tree |
| 2 | `moav` domainless MVP | Data plane and monitoring built, and checked on a test node. **Control plane not built** |
| 3 | AmneziaWG, wstunnel, Telegram, `moav-conduit` | AmneziaWG built, as the `awg` service. The rest not started |
| 4 | Publish (registry, signing key, store listing) | Not started, needs DappNode's answers |
| later | Domain mode | Separate design |

Details in [docs/ROADMAP.md](docs/ROADMAP.md). What the control plane has to do, and what is stubbed in its place, is in [moav/CONTROL_PLANE.md](moav/CONTROL_PLANE.md).

## Architecture

A DappNode package is **one compose project, and one compose project can run many containers**. A package is not a single container. That is what lets the whole MoaV core ship as a single install with one wizard, one backup and one set of dashboards.

| Package | Type | Contents | In this tree |
|---|---|---|---|
| `moav` | One multi-service core package, **domainless first** | `admin` (controller and UI, a stub today), `singbox`, `xray`, `awg`, `exporters`. Planned: `wstunnel`, `telemt` | yes, [`moav/`](moav/) |
| `moav-snowflake` | Standalone relay package, replaces DappNode's Snowflake | Tor Snowflake proxy plus cumulative exporter and dashboard | no |
| `moav-conduit` | Standalone relay package, later | Psiphon Conduit | no |

Why the relays are separate packages rather than services inside `moav`:

- DappNode caps `docker-compose.yml` at 10 KB. MoaV's own compose is 47 KB with 33 services, so the core package has to stay lean.
- A relay is useful on its own. An operator can donate bandwidth through Snowflake or Conduit without running a proxy that exits traffic from their home IP.
- `moav-snowflake` replaces DappNode's existing Snowflake package (confirmed; we ask them to retire theirs).

Other fixed points:

- **Domainless first.** Built: Reality, Shadowsocks-2022 and Snell on sing-box, XHTTP on Xray, AmneziaWG. Planned: AmneziaWG over wstunnel and Telegram MTProxy. Domain mode (Trojan, Hysteria2, CDN, DNS tunnels) is a later, separate design.
- **AmneziaWG only, no WireGuard.** The package's one tunnel protocol is AmneziaWG (`amneziawg-go`, `NET_ADMIN` + `/dev/net/tun`). It is more censorship-resistant and cannot be confused with DappNode's own WireGuard package, which stays the owner's admin VPN. This is a DappNode-package decision only: MoaV core still ships WireGuard elsewhere.
- **Monitoring through DMS.** No bundled Grafana or Prometheus. The package ships `prometheus-targets.json` and dashboards as release files.
- **Residential exit, stated clearly.** The `moav` package exits user traffic from the operator's home IP. `getting-started.md` and a must-accept `disclaimer.md` say so.
- **Egress isolation, always on.** MoaV users cannot reach private ranges, the owner's LAN, `my.dappnode` or other packages.
- **Registry: `public.dappnode.eth` proposed**, to be confirmed by DappNode.
- **MoaV core stays untouched**, with one approved exception (private-range egress blocking). Everything DappNode-specific lives here, as custom Dockerfiles and entrypoints layered over pinned MoaV files.

More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Docs

Guides, describing the package as it is in this tree:

| File | What it is |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The five services, the volumes, how a service starts, egress isolation, control plane status, the relay packages |
| [docs/CONNECTING.md](docs/CONNECTING.md) | The protocols, how a client config comes about, connecting with moav-client and other clients |
| [docs/INSTALL.md](docs/INSTALL.md) | Requirements, the development install on a node, ports, the setup-wizard fields |
| [docs/MONITORING.md](docs/MONITORING.md) | How the exporters feed DMS, the series, the dashboards, when DMS reads targets again |
| [docs/PRIVACY.md](docs/PRIVACY.md) | What the package writes down about its users |

Package records, next to the code:

| File | What it is |
|---|---|
| [moav/README.md](moav/README.md) | The build record: layout, capabilities, pins, everything that was checked and where, open points |
| [moav/CONTROL_PLANE.md](moav/CONTROL_PLANE.md) | What is stubbed, the requirements and the open decisions for the control plane |
| [moav/getting-started.md](moav/getting-started.md) | The text DappNode shows the owner after install |
| [moav/disclaimer.md](moav/disclaimer.md) | The must-accept text about the residential exit |

Design record:

| File | What it is |
|---|---|
| [docs/brief.md](docs/brief.md) | The full technical investigation (2026-11-19): how DappNode packages work, what breaks, security review, risks |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decisions taken on the brief's open questions. Where the two differ, DECISIONS wins |
| [docs/RESEARCH-ANSWERS.md](docs/RESEARCH-ANSWERS.md) | DappNode questions we answered ourselves from their source, with file paths |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phased plan, phases 0 through 4, built in a row |
| [docs/DAPPNODE-OUTREACH.md](docs/DAPPNODE-OUTREACH.md) | Ready-to-forward note to the DappNode team: plan, our assumptions, and the four questions only they can answer |

The design record is the plan as it was written. Where it and the guides differ, the guides and `moav/` describe what is built.

## Known limitations

A summary. The detail, and the decisions still to take, are in [moav/README.md, "Open points"](moav/README.md#open-points).

Not built:

- **No control plane.** The package creates no keys, no users and no client configs, so as installed it relays nothing. The admin page is a placeholder with no login. The setup-wizard values are stored and not read: switching a protocol off does not stop it. A changed config needs a restart of its service.
- **Not published.** No registry entry, no signing key, no IPFS release. The one install path is the development install, which needs root on the node, shows no disclaimer and checks no signature.
- **No lifetime totals.** The exporters' counters live in the containers. They start again at 0 when a container restarts, and so on every reinstall. Dashboards cover the selected range within DMS's history, 15 days by default.
- **No GeoIP, no site analytics.** Country panels show `XX`.

Weaker than intended:

- **UDP egress isolation through sing-box.** The block is checked when a UDP session opens, not for every later packet: the filter that would do that needs `NET_ADMIN`, which `singbox` does not have. TCP is not affected, and neither are Xray and AmneziaWG.
- **The Xray access log keeps destinations.** It holds user, client address and destination for every XHTTP connection, on the `metrics` volume. The sing-box log is scrubbed; this one is not ([docs/PRIVACY.md](docs/PRIVACY.md)).
- **Per-user sing-box connection counts can lag.** With MoaV v2.5.2 the scrubbed log is written in 4 kB blocks. The fix is MoaV#403, open.
- **Metrics are readable by every package on the node.** They include user names and AmneziaWG public keys.

Constraints of running at home:

- **Port 443.** DappNode's HTTPS package holds it. On a node that has it, this package fails to install.
- **A public IP address is needed**, and nothing stands in front of it. If the address changes, issued configs stop working. If a censor blocks it, there is no second route.
- **Host ports cannot be remapped.** A package cannot learn a remapped port.
- **DMS reads a package's targets and dashboards again only when its version changes** ([docs/MONITORING.md](docs/MONITORING.md#dms-reads-targets-again-only-on-a-version-change)).

Not exercised yet: Snell on a node; UDP through sing-box and Xray, 8388/udp included; IPv6 inside the AmneziaWG tunnel; more than one AmneziaWG peer, and a peer added while `awg` runs; `awg` on an arm64 node; UPnP forwarding; backup and restore; the must-accept disclaimer; a `dappnodesdk` upload and an install from IPFS.

## Related

- MoaV server: https://github.com/MotherofallVPNs/MoaV
- MoaV client: https://github.com/MotherofallVPNs/moav-client
- Docs: https://moav.sh/docs
