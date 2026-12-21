# Decisions

Shayan's decisions on the open questions in [brief.md](brief.md). First recorded **2026-11-19**, revised the same day after the DappNode source research in [RESEARCH-ANSWERS.md](RESEARCH-ANSWERS.md).

Where this file and the brief differ, this file wins. The brief is the investigation record; its service mapping has been updated to match, and the rest is left as written.

## 1. Test node

A throwaway VPS running the DappNode installer. No dedicated DappNode hardware for the dev loop.

## 2. Domainless first

**Confirmed.** The first `moav` release needs no domain and no certificates. Domain mode is a separate, later design.

## 3. Home IPs as proxy exits

**Accepted, and it must be stated clearly in the package docs.** The `moav` package may exit user traffic from the operator's residential IP.

- `getting-started.md` says so in plain words near the top, and explains how Snowflake and Conduit differ (they do not exit from the operator's IP).
- `disclaimer.md` is a must-accept text that covers it: abuse complaints, ISP terms and local law land on the operator.
- Conservative defaults still apply: few users, and only configs the owner issues.

DappNode is asked whether they require particular disclaimer wording. We document it whatever they answer.

## 4. Egress isolation

**Approved, done in MoaV core, and documented in the package docs as a security feature.** It hardens every MoaV deployment, not only DappNode.

Proxy and tunnel users must not be able to reach:

- RFC 1918 private ranges
- CGNAT `100.64.0.0/10`
- link-local
- loopback
- ULA
- DappNode's internal networks `172.33.0.0/16` and `10.20.0.0/24`

`getting-started.md` describes it as a feature: a MoaV user cannot reach the owner's LAN, `my.dappnode` or any other package. It is on by default and the package does not ship without it.

**This is the ONLY approved MoaV-core change.** Any other core refactor requires Shayan's sign-off first.

## 5. Control plane and "no Docker" adaptation

Done in **this package repo**, not in MoaV core. Custom Dockerfiles and entrypoints layer over MoaV's pinned images to replace the bind mounts, the Docker socket and the compose profiles.

This overrides the brief's recommendation (Phase 0b, question 5) to do that refactor upstream.

## 6. Monitoring

**DMS only. Confirmed, now and in the future.** No bundled Grafana or Prometheus. Each package ships `prometheus-targets.json` plus dashboards as release files.

From the research:

- Dashboards reference the datasource as `{"type": "prometheus", "uid": "PBFA97CFB590B2093"}`.
- DMS loads no recording rules and has one node-wide retention setting (15 days by default). **Our exporters carry lifetime counters**, persisted to a named volume.

## 7. Snowflake

**Replace DappNode's Snowflake package with `moav-snowflake`. Confirmed.** We publish our own package and ask DappNode to retire or redirect `snowflake.public.dappnode.eth`. We are not upstreaming the improvements as PRs.

From the research:

- 64 UDP ports, **each listed as its own compose entry**. DAPPMANAGER reduces a compose port range to its first port at install.
- Working block 28000 to 28063/udp, off the 30000 to 30999 range that DappNode's package uses and that contains 30303.
- Default capacity 20, wizard maximum 32.
- `requirements.notInstalledPackages: ["snowflake.public.dappnode.eth"]`.

## 8. AmneziaWG only. No WireGuard in the DappNode package

**WireGuard is dropped entirely from the DappNode package.** The only UDP tunnel protocol is AmneziaWG (`amneziawg-go`).

- Remove the `wg` service. Keep `moav-awg` with `NET_ADMIN` and `/dev/net/tun`.
- `wstunnel` forwards to `moav-awg` instead of `wg`.
- No WireGuard exporter, dashboard, wizard toggle or client bundle.

Why:

- AmneziaWG is more censorship-resistant.
- It avoids any confusion with DappNode's own WireGuard package, which is the owner's admin VPN. No shared port (51820), no kernel module dependency.

**Scope: this is a DappNode-package decision only.** MoaV core still ships WireGuard for non-DappNode deployments, and nothing changes there.

Unchanged: DappNode's WireGuard package is never used for end users. The owner still reaches the MoaV admin UI the standard way (DappNode WireGuard, Tailscale, Wi-Fi or LAN).

Consequences to carry into the build:

- `sysctls` is rejected by DappNode for every package type. `ip_forward` is inherited from the host; the `moav-awg` entrypoint checks it and warns. Plan for IPv4 only inside the tunnel until tested.
- wstunnel client bundles become AmneziaWG-over-wstunnel configs. That generation happens package-side.

## 9. Registry

**Recommendation: `public.dappnode.eth`.** Confirmed and used — all three published there on 2026-12-21 ([ROADMAP.md](ROADMAP.md), phase 4; [RELEASES.md](RELEASES.md)).

- Names: `moav.public.dappnode.eth`, `moav-snowflake.public.dappnode.eth`, `moav-conduit.public.dappnode.eth`.
- Aliases follow: `http://moav.public.dappnode`, `moav-awg.moav.public.dappnode`, and so on.
- We ask for our signing key to be added to the trusted list for `.public.dappnode.eth`.
- If DappNode prefers `dnp.dappnode.eth`, we accept.

Reasoning in [RESEARCH-ANSWERS.md](RESEARCH-ANSWERS.md), Q1.

## 10. Repos and signing

- Repos live under `MotherofallVPNs`.
- Signing: **done.** The release-signing key is the EOA `0x5b655EDa7D101f98934392Cc3610BcB25b633789`; the APM package repos are owned by a MoaV Safe. Adding the signing key to DappNode's trusted list is still pending (a one-file PR to `dappnode/DNP_DAPPMANAGER`); until it lands, installs show an "unknown signing key" notice that users clear by verifying and trusting the key.

## 11. Packaging

- Core `moav` is a **single multi-service package** with seven services: `moav-admin`, `moav-singbox`, `moav-xray`, `moav-awg`, `moav-wstunnel`, `moav-telemt`, `moav-exporters`.
- Every service key starts with `moav-`. On DappNode a compose service also gets a bare DNS name on the shared network, so a generic key (`admin`, `xray`, `exporters`) can collide with another package's. Decided before the first release. The build directories keep their short names (`moav/singbox/`).
- `moav-snowflake` and `moav-conduit` are **separate standalone packages**.

Reasons for the split: the 10 KB compose cap, the standalone relay use case, and replacing DappNode's own Snowflake package.

## 12. Build rules that came out of the research

Not choices so much as constraints DappNode imposes. Details and sources in [RESEARCH-ANSWERS.md](RESEARCH-ANSWERS.md).

- **Internal calls always use `<service>.<shortname>.dappnode`.** Never a bare service name.
- **Host port equals container port.** No `portMapping` fields in the wizard. A package cannot learn its mapped host port.
- **No network isolation is available.** Control APIs bind to localhost; services share data through named volumes.
- **Never list a port range in compose.** One entry per port.
- **Resource limits go in `deploy.resources.limits`.** `sysctls`, `read_only`, `tmpfs`, `mem_limit`, `cpus` and `init` are not allowed.

## 13. Reality's port (was Q7)

**Decided by Shayan: Reality listens on 4443/tcp by default.**

- 443 blends in best with ordinary HTTPS, but DappNode's HTTPS package holds 443, and a package that asks for 443 next to it fails to install.
- The port is pinned in the sing-box entrypoint, so a rendered config cannot disagree with the published port. It can change in a later release, once the control plane can carry the port into the client configs.

## Consequences for the plan

- Phases 0 to 4 are built **in a row**, without waiting for a gate between them.
- Phase 0 is 0a only (egress isolation in core). 0b moves into this repo.
- Phase 0c in the brief (Conduit lifetime counters moved into an exporter) would be a core change and is therefore **not approved** as one. Since DMS cannot run recording rules, it is handled package-side in `moav-conduit`.

## Still open

With DappNode ([ROADMAP.md](ROADMAP.md), phase 4). Registry is now confirmed (`public.dappnode.eth`, published 2026-12-21); what remains:

- Adding our signing key to the trusted list (the one-file DNP_DAPPMANAGER PR).
- Store policy on a residential-exit proxy, and any required disclaimer wording.
- Retiring their Snowflake package in favour of `moav-snowflake`.

With Shayan, from the brief (G.3). None of them block Phase 1.

- Q2: target operator (diaspora home users or the wider DappNode community), which sets default user counts.
- Q4: decided in practice by the control plane (0.5.0): bundles carry the raw IP by default, and the owner can switch to the node's dyndns host name in the admin page; handed-out bundles keep the host they were made with.
