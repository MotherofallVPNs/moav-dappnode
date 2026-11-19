# moav-dappnode

DappNode packages for [MoaV](https://github.com/MotherofallVPNs/MoaV) (Mother of All VPNs), the open-source, self-hosted, multi-protocol censorship-circumvention stack.

This repo is private for now and currently holds **docs only**. No package code, Dockerfiles, compose files or manifests exist yet.

## Status

**Investigation complete. Awaiting go on Phase 1 (`moav-snowflake`).**

| Phase | What | State |
|---|---|---|
| 0 | MoaV prerequisites (egress isolation in core) | Approved, not started |
| 1 | `moav-snowflake` package | Awaiting go |
| 2 | `moav` domainless MVP | Planned |
| 3 | VPN family, Telegram, `moav-conduit` | Planned |
| 4 | Publish (registry, signing key, store listing) | Planned |
| 5 | Domain mode | Separate design, later |

Details in [docs/ROADMAP.md](docs/ROADMAP.md).

## Architecture

A DappNode package is **one compose project, and one compose project can run many containers**. A package is not a single container. That is what lets the whole MoaV core ship as a single install with one wizard, one backup and one set of dashboards.

Decided shape:

| Package | Type | Contents |
|---|---|---|
| `moav` | One multi-service core package, **domainless first** | `admin` (controller and UI), `singbox`, `xray`, `wg`, `awg`, `wstunnel`, `telemt`, `exporters` |
| `moav-snowflake` | Standalone relay package | Tor Snowflake proxy plus cumulative exporter and dashboard |
| `moav-conduit` | Standalone relay package, later | Psiphon Conduit |

Why the relays are separate packages rather than services inside `moav`:

- DappNode caps `docker-compose.yml` at 10 KB. MoaV's own compose is 47 KB with 33 services, so the core package has to stay lean.
- A relay is useful on its own. An operator can donate bandwidth through Snowflake or Conduit without running a proxy that exits traffic from their home IP.
- `moav-snowflake` is intended to replace DappNode's existing Snowflake package.

Other fixed points:

- **Domainless first.** Reality, XHTTP, Shadowsocks-2022, Snell, WireGuard, AmneziaWG, WireGuard over wstunnel and Telegram MTProxy. Domain mode (Trojan, Hysteria2, CDN, DNS tunnels) is a later, separate design.
- **Own WireGuard.** The package bundles MoaV's WG and AmneziaWG containers (`NET_ADMIN`). DappNode's WireGuard package is the owner's admin VPN and is never used for end users.
- **Monitoring through DMS.** No bundled Grafana or Prometheus. The packages ship `prometheus-targets.json` and dashboards as release files.
- **MoaV core stays untouched**, with one approved exception (private-range egress blocking). Everything DappNode-specific lives here, as custom Dockerfiles and entrypoints layered over pinned MoaV images.

## Docs

| File | What it is |
|---|---|
| [docs/brief.md](docs/brief.md) | The full technical investigation (2026-11-19): how DappNode packages work, what breaks, security review, risks |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decisions taken on the brief's open questions. Where the two differ, DECISIONS wins |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phased plan, phases 0 through 5 |
| [docs/DAPPNODE-OUTREACH.md](docs/DAPPNODE-OUTREACH.md) | Ready-to-forward note to the DappNode team with our plan and questions |

## Related

- MoaV server: https://github.com/MotherofallVPNs/MoaV
- MoaV client: https://github.com/MotherofallVPNs/moav-client
- Docs: https://moav.sh/docs
