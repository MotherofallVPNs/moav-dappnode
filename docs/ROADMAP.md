# Roadmap

The phased plan from [brief.md](brief.md) section G.2, adjusted for [DECISIONS.md](DECISIONS.md).

**Current state: investigation complete. Awaiting go on Phase 1.**

## Phase 0: MoaV prerequisites

In the MoaV repo, normal PR flow (target `dev`).

- **0a. Private-range egress blocking.** Approved. Reject RFC 1918, CGNAT `100.64.0.0/10`, link-local, loopback, ULA, plus `172.33.0.0/16` and `10.20.0.0/24`, in sing-box routing, in xray routing, and as `iptables FORWARD` drops in the wg and awg containers. Default-on switch, with a test. Valuable for every MoaV deployment, not only DappNode.
- **0b. "No Docker" runtime mode.** Moved out of core by decision. It is built in this repo as custom Dockerfiles and entrypoints layered over MoaV's pinned images: configurable paths instead of `./configs` and friends, file-triggered reload in each entrypoint, probe-based status in the admin, configurable peer hostnames. Lands with Phase 2.
- **0c. Conduit lifetime counters in an exporter instead of recording rules.** Not approved as a core change. Handle package-side in `moav-conduit` (Phase 3), or get sign-off first.

0a is the only work that touches MoaV core. It must ship before the `moav` package (Phase 2). It does not block Phase 1.

## Phase 1: `moav-snowflake` package

Brief section E. Proves build, validation, install, DMS integration, publishing and signing end to end, with almost no MoaV refactoring.

- `proxy` service: Snowflake proxy, pinned version, `NET_ADMIN` only for the `tc` bandwidth cap, UDP range mapped one to one.
- `exporter` service: cumulative exporter reading the shared log volume.
- Setup wizard (bandwidth, max clients), `prometheus-targets.json`, dashboard, `getting-started.md`, avatar.
- Measure the cost of the UDP range on a real node before fixing its size.
- Test node: throwaway VPS running the DappNode installer.

Estimate: 2 to 4 working days including testing on a real node.

## Phase 2: `moav` domainless MVP

`admin` + `singbox` (Reality, Shadowsocks, Snell) + `xray` (XHTTP) + `exporters`, DMS dashboards, wizard, disclaimer, backup.

No capabilities beyond `NET_BIND_SERVICE` at this stage, which makes the first review easy. Requires 0a released and the package-side control plane (0b).

## Phase 3: VPN family and Telegram

- `wg`, `awg`, `wstunnel`, `telemt`. Adds `NET_ADMIN` and the tun device.
- `moav-conduit` as a separate small package.
- `notifications.yaml`.

## Phase 4: publish

Registry choice, signing key trust (new ETH address, request for DappNode's trusted list), store listing, docs page on moav.sh.

## Phase 5: domain mode (separate design)

Options to evaluate then:

- User-supplied domain with ACME. Port 80 conflicts with the HTTPS portal, so likely DNS-01.
- VLESS over WebSocket fronted by DappNode's HTTPS portal on the node's `dyndns.dappnode.io` subdomain via `exposable`. Free valid certificate on 443, but one shared suffix that a censor can block in a single rule.
- DNS tunnels, which need host 53/udp and NS delegation.
