# MoaV on DappNode: integration plan and questions

To: the DappNode team
From: the MoaV team
Date: 2026-11-19

Hi DappNode team,

We maintain [MoaV](https://github.com/MotherofallVPNs/MoaV) (Mother of All VPNs), an open-source, MIT-licensed, self-hosted anti-censorship server stack. It runs many circumvention protocols side by side (Reality, XHTTP, Shadowsocks-2022, WireGuard, AmneziaWG, Telegram MTProxy and others), so that when a censor blocks one route the others keep working. It keeps no user telemetry and is run by the operator themselves. Docs are at https://moav.sh/docs.

We are packaging MoaV for DappNode. DappNode operators already run always-on hardware on good home connections and care about an open internet, which makes them a natural fit for helping people in censored networks. We have read through DAPPMANAGER, DMS, the SDK and several reference packages (GnosisVPN exit node, Tailscale, Snowflake) and have a plan. Before we build, we would like your view on it and on a few questions the source could not answer.

## Our integration plan

**1. One `moav` core package, domainless first.**
A single multi-service package (`type: service`, no core privileges) with about eight services: an admin UI and controller, sing-box, Xray, WireGuard, AmneziaWG, wstunnel, a Telegram MTProxy and our metrics exporters. The first release needs no domain and no certificates. The admin UI is reachable only inside the node (`moav.dappnode`) and is never host-mapped. Secrets are generated in-container on first boot, not passed as environment variables.

**2. A standalone `moav-snowflake` package, intended to replace the current Snowflake package.**
It adds a pinned upstream version, a bandwidth cap, native metrics with per-country counts, lifetime totals that survive restarts, a setup wizard and a Grafana dashboard. A standalone `moav-conduit` (Psiphon Conduit) package follows the same pattern later. These two only donate bandwidth and do not exit traffic from the operator's IP, so they suit operators who want to help without running a proxy.

**3. Monitoring through DMS only.**
We do not bundle Grafana or Prometheus. Each package ships `prometheus-targets.json` and `*grafana-dashboard.json` as release files and relies on DMS to pick them up.

**4. Our own WireGuard, bundled.**
MoaV's WireGuard and AmneziaWG run in their own containers with `NET_ADMIN`, on their own subnet and a non-default port. We deliberately do not use DappNode's WireGuard package for end users, because a peer there sits inside the node's admin network. The owner still reaches the MoaV admin UI the standard way (DappNode WireGuard, Tailscale, Wi-Fi or LAN).

**5. Egress isolation by default.**
Proxy and VPN users are blocked from all private ranges (RFC 1918, CGNAT, link-local, loopback, ULA) and from `172.33.0.0/16` and `10.20.0.0/24`, so a MoaV user can never reach the owner's LAN, `my.dappnode` or other packages. We are adding this to MoaV itself and will not ship a package without it.

**6. Phased rollout.**

| Phase | Scope |
|---|---|
| 0 | Egress isolation in MoaV |
| 1 | `moav-snowflake`: proves build, install, DMS, signing and publishing end to end |
| 2 | `moav` MVP: admin, sing-box (Reality, Shadowsocks, Snell), Xray (XHTTP), exporters. No capabilities beyond `NET_BIND_SERVICE` |
| 3 | WireGuard, AmneziaWG, wstunnel, Telegram MTProxy (adds `NET_ADMIN` and the tun device), plus `moav-conduit` |
| 4 | Publish: registry, signing key, store listing |
| 5 | Domain mode, as a separate design |

## Questions for the DappNode team

1. Registry: would they accept `moav.dnp.dappnode.eth`, or should we use `public.dappnode.eth`? Can our signing key be added to the trusted list so installs show no warning?
2. Is a circumvention proxy that exits user traffic from the operator's IP acceptable in the DAppStore? Any policy or required disclaimer wording?
3. Is there a supported way for a package to learn its own host port mappings, or to keep a host-mapped port out of UPnP per service beyond `upnpDisable`?
4. Do bare compose service names resolve across packages on `dncore_network`, and is there a recommended naming convention to avoid it?
5. Any plan for per-package network isolation, or an allowed way to keep one service off `dncore_network`?
6. Is `api.wireguard.dappnode` meant to be reachable by every package without auth? We would rather report that privately than build around it.
7. Recommended handling for large UDP port ranges (Snowflake): range size, UPnP behaviour, userland proxy cost.
8. DMS: is the Prometheus datasource UID stable, and is there any route to recording rules or a longer per-package retention?
9. Would they prefer improvements to their Snowflake package as PRs, or a separate MoaV-maintained one?
10. Is `sysctls` ever allowed for non-core packages, and is `deploy.resources.limits` honoured on current nodes?

### A note on question 6

We want to raise this one carefully and in good faith. While reading `DNP_WIREGUARD`, we noticed that the API at `api.wireguard.dappnode` appears to return the owner's admin VPN credentials to any caller on the internal network without authentication. The package README says this relies on the internal network trust model, so we understand it is a design choice and not an oversight. We have only read the source; we have not tested it against anyone's node.

We mention it because it changes the stakes for any package that carries third-party traffic, ours included. If such a package ever let a user reach the internal network, that user could obtain admin access to the node. Our egress isolation (point 5 above) is designed to make that impossible from MoaV, but the same would apply to any other package on the shared network that is compromised or misconfigured.

We have not discussed this publicly and do not plan to. If you would like the details through a security contact or another private channel, tell us where to send them. We are also glad to help test a change if you decide to make one.

## On question 9

Our current preference is a separate MoaV-maintained `moav-snowflake`, so it can track MoaV's pinned versions, exporter and dashboard. If you would rather take the improvements as PRs to your package, or feature ours and retire the existing one, we are open to whichever you prefer.

## Next steps

Answers to questions 1, 2 and 6 matter most to us, since they shape what we build first. We are happy to do this over a call, in your Discord, or by email, and to share the full technical brief behind this note.

Thank you for building DappNode, and for your time on this.

The MoaV team
https://github.com/MotherofallVPNs/MoaV
https://moav.sh
