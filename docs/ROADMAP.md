# Roadmap

The phased plan from [brief.md](brief.md) section G.2, adjusted for [DECISIONS.md](DECISIONS.md) and [RESEARCH-ANSWERS.md](RESEARCH-ANSWERS.md).

## Where things stand

| Phase | Scope | State |
|---|---|---|
| 0 | Egress isolation in MoaV | Done, in MoaV core (`scripts/lib/egress-isolation.sh`) |
| 1 | `moav-snowflake` | Done: built, installed on a test node, relaying, in DMS |
| 2 | `moav` domainless MVP | Services done and verified (Reality, Shadowsocks-2022, Snell, XHTTP, Telegram MTProxy, AmneziaWG, AmneziaWG over wstunnel). **Control plane built, all three phases** (0.5.0): a fresh install relays with no hand-written config, and the owner creates, revokes and regenerates users, opens their bundles, sees the status of every protocol, changes the admin password, picks IP or host name for bundles and gets a reachability warning, in the admin page ([../moav/CONTROL_PLANE.md](../moav/CONTROL_PLANE.md)) |
| 3 | AmneziaWG, `moav-conduit`, wstunnel, Telegram MTProxy, notifications | AmneziaWG, Telegram MTProxy (`moav-telemt`) and the wstunnel server for AmneziaWG (`moav-wstunnel`) done (in `moav`), `moav-conduit` done. **Not started**: AmneziaWG-over-wstunnel client bundles (package-side), `notifications.yaml` |
| 4 | Publish | **Done (2026-12-21)**: all three published to `public.dappnode.eth` and live in the Public DAppStore ([RELEASES.md](RELEASES.md)). Open: the trusted-key PR to DappNode, and a moav.sh docs page |

The detail of each phase follows as it was planned.

## Phase 0: MoaV prerequisite

In the MoaV repo, normal PR flow (target `dev`).

- **Private-range egress blocking.** Approved, and the only work that touches MoaV core. Reject RFC 1918, CGNAT `100.64.0.0/10`, link-local, loopback, ULA, plus `172.33.0.0/16` and `10.20.0.0/24`, in sing-box routing, in xray routing, and as `iptables FORWARD` drops in the AmneziaWG container. Default-on switch, with a test.

It must ship before the `moav` package (Phase 2). It does not block Phase 1. Core keeps its WireGuard container, so the same drops go there too; that container is simply not part of the DappNode package.

Not in Phase 0 any more:

- The "no Docker" runtime mode is built in this repo and lands with Phase 2.
- Conduit lifetime counters are handled package-side in `moav-conduit` (Phase 3).

## Phase 1: `moav-snowflake` package

Brief section E. Proves build, validation, install, DMS integration, publishing and signing end to end, with almost no MoaV refactoring. Replaces `snowflake.public.dappnode.eth`.

- Name: `moav-snowflake.public.dappnode.eth` (registry to be confirmed by DappNode).
- Proxy service: pinned version, `NET_ADMIN` only for the `tc` bandwidth cap.
- **64 UDP ports, one compose entry each**, working block 28000 to 28063/udp. Never a range: DAPPMANAGER reduces a range to its first port.
- Exporter service: cumulative exporter reading the shared log volume. Lifetime totals live here, since DMS has no recording rules.
- Setup wizard (bandwidth, max clients: default 20, maximum 32), `prometheus-targets.json`, dashboard, `getting-started.md`, avatar.
- `requirements.notInstalledPackages: ["snowflake.public.dappnode.eth"]`.
- Test node: throwaway VPS running the DappNode installer.

Measure on the node, then keep or shrink the port block:

- UDP ports in use per connected client.
- Duration of one NAT renewal pass with 64 ports.
- Whether a typical router accepts 64 UPnP entries.
- That `deploy.resources.limits` shows up in `docker inspect`.
- That DappNode's own package really publishes one port, to confirm the range finding.

Estimate: 2 to 4 working days including testing on a real node.

## Phase 2: `moav` domainless MVP

`moav-admin` + `moav-singbox` (Reality, Shadowsocks-2022, Snell) + `moav-xray` (XHTTP) + `moav-exporters`, DMS dashboards, wizard, backup.

No capabilities beyond `NET_BIND_SERVICE` at this stage, which makes the first review easy. Requires Phase 0 released and the package-side control plane.

Package docs written in this phase:

- `getting-started.md` states the **residential exit** plainly and describes **egress isolation** as a security feature.
- `disclaimer.md`, must-accept, covers the residential exit.

Build rules: full aliases for every internal call, host port equal to container port, control APIs on localhost, secrets generated in-container.

## Phase 3: AmneziaWG, wstunnel and Telegram

- `moav-awg` (AmneziaWG, userspace `amneziawg-go`), `wstunnel` forwarding to `moav-awg`, `telemt`. Adds `NET_ADMIN` and the tun device.
- **No WireGuard service.** AmneziaWG is the only tunnel protocol in the package.
- AmneziaWG-over-wstunnel client bundles, generated package-side.
- `moav-conduit` as a separate small package, with its own lifetime counters.
- `notifications.yaml`.

## Phase 4: publish

**Done, 2026-12-21.** All three packages are published to the public registrar `public.dappnode.eth` on Ethereum mainnet and appear automatically in the Public DAppStore. Versions, IPFS hashes and transactions are in [RELEASES.md](RELEASES.md); the publish flow is in [RELEASING.md](RELEASING.md).

- **Registry: `public.dappnode.eth`.** Confirmed and used. The package repos (APM) are owned by a MoaV Safe; publishing goes through the Safe's owners.
- **Signing key.** Releases are signed by the canonical EOA `0x5b655EDa7D101f98934392Cc3610BcB25b633789`. Installs show an "unknown signing key" notice until that key is in DAPPMANAGER's built-in trusted list — a one-file PR to `dappnode/DNP_DAPPMANAGER` (`packages/params/src/params.ts`) adding the key scoped to `.public.dappnode.eth`. Until it lands, users verify and trust the key at install.
- **Store listing.** Automatic: the Public DAppStore enumerates packages from the public-registry subgraph — no directory PR, no content review.

Still open with DappNode:

- The trusted-key PR (above), so installs show no warning.
- Store policy on a residential-exit proxy, and any disclaimer wording they require (our `disclaimer.md` and `getting-started.md` already surface it).
- DappNode retiring or redirecting `snowflake.public.dappnode.eth` in favour of `moav-snowflake`.
- A docs page on moav.sh.

Our findings about their platform, which they may correct, are in [RESEARCH-ANSWERS.md](RESEARCH-ANSWERS.md).

## Later: domain mode (separate design)

Not part of the run above. Options to evaluate then:

- User-supplied domain with ACME. Port 80 conflicts with the HTTPS portal, so likely DNS-01.
- VLESS over WebSocket fronted by DappNode's HTTPS portal on the node's `dyndns.dappnode.io` subdomain via `exposable`. Free valid certificate on 443, but one shared suffix that a censor can block in a single rule.
- DNS tunnels, which need host 53/udp and NS delegation.
