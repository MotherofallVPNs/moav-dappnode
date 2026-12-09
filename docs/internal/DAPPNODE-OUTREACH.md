# MoaV on DappNode: integration plan and four questions

To: the DappNode team
From: the MoaV team
Date: 2026-11-19

Hi DappNode team,

We maintain [MoaV](https://github.com/MotherofallVPNs/MoaV) (Mother of All VPNs), an open-source, MIT-licensed, self-hosted anti-censorship server stack. It runs several circumvention protocols side by side, so that when a censor blocks one route the others keep working. It keeps no user telemetry and is run by the operator themselves. Docs are at https://moav.sh/docs.

We are packaging MoaV for DappNode. Your operators already run always-on hardware on good home connections and care about an open internet, which makes them a natural fit for helping people in censored networks. We have read through DAPPMANAGER, DMS, the SDK and your Snowflake, Tailscale and GnosisVPN exit node packages, and answered most of our own questions from the source. What is left is our plan, the assumptions we drew from your code, and four things only you can decide.

## Our integration plan

**1. One `moav` core package, domainless first.**
A single multi-service package (`type: service`, no core privileges) with seven services: an admin UI and controller, sing-box (Reality, Shadowsocks-2022, Snell), Xray (XHTTP), AmneziaWG, wstunnel, a Telegram MTProxy and our metrics exporters. The first release needs no domain and no certificates. The admin UI is reachable only inside the node and is never host-mapped. Secrets are generated in-container on first boot, never passed as environment variables.

**2. AmneziaWG only. No WireGuard.**
The one tunnel protocol in the package is AmneziaWG, running as userspace `amneziawg-go` with `NET_ADMIN` and `/dev/net/tun`, on its own subnet and port (51821/udp). wstunnel forwards to it for networks that block UDP. We do not ship plain WireGuard at all. AmneziaWG resists blocking better, and it keeps us clear of your WireGuard package: no shared port, no kernel module, no confusion between the owner's admin VPN and a tunnel for end users.

**3. `moav-snowflake` replaces the current Snowflake package.**
A standalone package with a pinned upstream version, a bandwidth cap, native metrics with per-country counts, lifetime totals that survive restarts, a setup wizard and a Grafana dashboard. A standalone `moav-conduit` (Psiphon Conduit) follows the same pattern. These two only donate bandwidth and do not exit traffic from the operator's IP, so they suit operators who want to help without running a proxy.

**4. Monitoring through DMS only.**
We do not bundle Grafana or Prometheus. Each package ships `prometheus-targets.json` and `*grafana-dashboard.json` as release files and relies on DMS to pick them up.

**5. The residential exit is stated plainly.**
Unlike Snowflake and Conduit, the `moav` package exits user traffic from the operator's own IP. We say so in `getting-started.md` and in a must-accept `disclaimer.md`, and we ship conservative defaults: few users, and only configs the owner issues.

**6. Egress isolation, on by default and documented as a security feature.**
Proxy and tunnel users are blocked from all private ranges (RFC 1918, CGNAT, link-local, loopback, ULA) and from `172.33.0.0/16` and `10.20.0.0/24`. A MoaV user can never reach the owner's LAN, `my.dappnode` or another package. We are adding this to MoaV itself and will not ship a package without it.

**7. Phases 0 to 4, built in a row.**

| Phase | Scope |
|---|---|
| 0 | Egress isolation in MoaV |
| 1 | `moav-snowflake`: proves build, install, DMS, signing and publishing end to end |
| 2 | `moav` MVP: admin, sing-box, Xray, exporters. No capabilities beyond `NET_BIND_SERVICE` |
| 3 | AmneziaWG, wstunnel, Telegram MTProxy (adds `NET_ADMIN` and the tun device), plus `moav-conduit` |
| 4 | Publish: registry, signing key, store listing |

We intend to work through these back to back. Domain mode is a separate design for later.

## Our findings and assumptions (please correct if wrong)

These come from reading your source, not from a live node. We are building on them, so a correction now saves us the most.

- **Host ports.** A package cannot learn its own mapped host port, and UPnP is controlled only through `upnpDisable` (whole package or a list of host ports). We keep host port equal to container port and offer no port remapping in the wizard.
- **DNS.** Bare compose service names resolve across packages on `dncore_network` and can collide. We only ever call `<service>.<shortname>.dappnode`.
- **Network isolation.** There is no per-package network and no way to keep a service off `dncore_network` or `dnprivate_network`. We bind control APIs to localhost and share data between our services through named volumes.
- **Port ranges.** A compose range such as `30000-30999:30000-30999/udp` looks like it is reduced to its first port at install, because `parsePortMappings` reads each side with `parseInt`. If so, your Snowflake package publishes only 30000/udp, which would explain the restricted-NAT note in its README. We will list 64 UDP ports one by one, outside 30000 to 30999 so we stay clear of 30303.
- **DMS.** The Prometheus datasource UID is `PBFA97CFB590B2093`, derived from the datasource name and therefore stable. DMS loads no recording rules and has one node-wide retention setting, so our exporters carry their own lifetime counters.
- **Compose keys.** `sysctls` is rejected for every package type. `deploy.resources.limits` passes through and is applied. `cap_add: NET_ADMIN` with `devices: /dev/net/tun` is allowed for a normal service package, as in Tailscale.
- **Trust.** An install shows no warning only if the release is signed by a key on your trusted list for that registry, or is served from your mirror.

## Four questions for you

**1. Registry and signing key.**
We propose `public.dappnode.eth`: `moav.public.dappnode.eth`, `moav-snowflake.public.dappnode.eth` and later `moav-conduit.public.dappnode.eth`. It is where your Snowflake package and the GnosisVPN exit node live, and where other third-party teams publish. Can our signing key be added to the trusted list for `.public.dappnode.eth`, so installs show no warning? If you would rather host these under `dnp.dappnode.eth`, we are happy to do that instead.

**2. Store policy.**
Is a circumvention proxy that exits user traffic from the operator's residential IP acceptable in the DAppStore? If you require particular disclaimer wording, send it and we will use it. We document the residential exit in the package either way.

**3. Snowflake.**
Once `moav-snowflake` is published and you have had a chance to review it, will you retire or redirect `snowflake.public.dappnode.eth` in its favour? We will declare the two as mutually exclusive so they never run together.

**4. A private security heads-up.**
While reading `DNP_WIREGUARD`, we noticed that the API at `api.wireguard.dappnode` appears to return the owner's admin VPN credentials to any caller on the internal network without authentication. The package README says this relies on the internal network trust model, so we understand it is a design choice and not an oversight. We have only read the source. We have not tested it against anyone's node.

We raise it because it changes the stakes for any package that carries third-party traffic, ours included. If such a package ever let a user reach the internal network, that user could obtain admin access to the node. Our egress isolation is designed to make that impossible from MoaV, but the same would apply to any other package on the shared network that is compromised or misconfigured.

We have not discussed this publicly and do not plan to. If you would like the details through a security contact or another private channel, tell us where to send them. We are glad to help test a change if you decide to make one.

## Next steps

Answers to questions 1 and 2 shape what we publish, so those matter most. We are happy to do this over a call, in your Discord or by email, and to share the technical brief and source references behind this note.

Thank you for building DappNode, and for your time on this.

The MoaV team
https://github.com/MotherofallVPNs/MoaV
https://moav.sh
