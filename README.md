# moav-dappnode

DappNode packages for [MoaV](https://github.com/MotherofallVPNs/MoaV) (Mother of All VPNs), the open-source, self-hosted, multi-protocol censorship-circumvention stack.

This repo is private for now. It holds the design docs and the first package, [`moav-snowflake/`](moav-snowflake/), as a package that is installed and relaying on the test node.

## Status

**Investigation and DappNode source research complete. Phases 0 to 4 are built in a row.** The outreach to DappNode runs in parallel.

| Phase | What | State |
|---|---|---|
| 0 | MoaV prerequisite (egress isolation in core) | Approved, not started |
| 1 | `moav-snowflake` package, replacing DappNode's Snowflake | Running on the test node: relaying real clients, metrics in DMS ([`moav-snowflake/`](moav-snowflake/)) |
| 2 | `moav` domainless MVP | Planned |
| 3 | AmneziaWG, wstunnel, Telegram, `moav-conduit` | `moav-conduit` joined the Psiphon network on the test node, metrics in DMS ([`moav-conduit/`](moav-conduit/)). The rest planned |
| 4 | Publish (registry, signing key, store listing) | Planned, needs DappNode's answers |
| later | Domain mode | Separate design |

Details in [docs/ROADMAP.md](docs/ROADMAP.md).

## Architecture

A DappNode package is **one compose project, and one compose project can run many containers**. A package is not a single container. That is what lets the whole MoaV core ship as a single install with one wizard, one backup and one set of dashboards.

Decided shape:

| Package | Type | Contents |
|---|---|---|
| `moav` | One multi-service core package, **domainless first** | `admin` (controller and UI), `singbox`, `xray`, `awg`, `wstunnel`, `telemt`, `exporters` |
| `moav-snowflake` | Standalone relay package, replaces DappNode's Snowflake | Tor Snowflake proxy plus cumulative exporter and dashboard |
| `moav-conduit` | Standalone relay package | Psiphon Conduit plus cumulative exporter and dashboard |

Why the relays are separate packages rather than services inside `moav`:

- DappNode caps `docker-compose.yml` at 10 KB. MoaV's own compose is 47 KB with 33 services, so the core package has to stay lean.
- A relay is useful on its own. An operator can donate bandwidth through Snowflake or Conduit without running a proxy that exits traffic from their home IP.
- `moav-snowflake` replaces DappNode's existing Snowflake package (confirmed; we ask them to retire theirs).

Other fixed points:

- **Domainless first.** Reality, XHTTP, Shadowsocks-2022, Snell, AmneziaWG, AmneziaWG over wstunnel and Telegram MTProxy. Domain mode (Trojan, Hysteria2, CDN, DNS tunnels) is a later, separate design.
- **AmneziaWG only, no WireGuard.** The package's one tunnel protocol is AmneziaWG (`amneziawg-go`, `NET_ADMIN` + `/dev/net/tun`). It is more censorship-resistant and cannot be confused with DappNode's own WireGuard package, which stays the owner's admin VPN. This is a DappNode-package decision only: MoaV core still ships WireGuard elsewhere.
- **Monitoring through DMS.** No bundled Grafana or Prometheus. The packages ship `prometheus-targets.json` and dashboards as release files. Exporters carry their own lifetime counters.
- **Residential exit, stated clearly.** The `moav` package exits user traffic from the operator's home IP. `getting-started.md` and a must-accept `disclaimer.md` say so.
- **Egress isolation, documented as a security feature.** MoaV users cannot reach private ranges, the owner's LAN, `my.dappnode` or other packages.
- **Registry: `public.dappnode.eth` proposed**, to be confirmed by DappNode.
- **MoaV core stays untouched**, with one approved exception (private-range egress blocking). Everything DappNode-specific lives here, as custom Dockerfiles and entrypoints layered over pinned MoaV images.

## Docs

| File | What it is |
|---|---|
| [docs/brief.md](docs/brief.md) | The full technical investigation (2026-11-19): how DappNode packages work, what breaks, security review, risks |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decisions taken on the brief's open questions. Where the two differ, DECISIONS wins |
| [docs/RESEARCH-ANSWERS.md](docs/RESEARCH-ANSWERS.md) | DappNode questions we answered ourselves from their source, with file paths |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phased plan, phases 0 through 4, built in a row |
| [docs/DAPPNODE-OUTREACH.md](docs/DAPPNODE-OUTREACH.md) | Ready-to-forward note to the DappNode team: plan, our assumptions, and the four questions only they can answer |

## Related

- MoaV server: https://github.com/MotherofallVPNs/MoaV
- MoaV client: https://github.com/MotherofallVPNs/moav-client
- Docs: https://moav.sh/docs
