# Decisions

Shayan's answers to the open questions in [brief.md](brief.md), recorded **2026-11-19**.

Where this file and the brief differ, this file wins. The brief is kept verbatim as the investigation record.

## 1. Test node

A throwaway VPS running the DappNode installer. No dedicated DappNode hardware for the dev loop.

## 2. Home IPs as proxy exits

Accepted. The `moav` package may exit user traffic from the operator's residential IP. The disclaimer and conservative defaults from the brief (F.2 item 5) still apply.

## 3. Egress isolation

**Approved, to be done in MoaV core.** It hardens every MoaV deployment, not only DappNode.

Proxy and VPN users must not be able to reach:

- RFC 1918 private ranges
- CGNAT `100.64.0.0/10`
- link-local
- loopback
- ULA
- DappNode's internal networks `172.33.0.0/16` and `10.20.0.0/24`

**This is the ONLY approved MoaV-core change.** Any other core refactor requires Shayan's sign-off first.

## 4. Control plane and "no Docker" adaptation

Done in **this package repo**, not in MoaV core. Custom Dockerfiles and entrypoints layer over MoaV's pinned images to replace the bind mounts, the Docker socket and the compose profiles.

This overrides the brief's recommendation (Phase 0b, question 5) to do that refactor upstream.

## 5. Monitoring

**DMS only, now and in the future.** No bundled Grafana or Prometheus. Each package ships `prometheus-targets.json` plus dashboards as release files.

## 6. Snowflake

Publish our own `moav-snowflake` package and ask DappNode to feature it and retire theirs. We are not upstreaming the improvements as PRs to `dappnode/DAppNodePackage-Snowflake`.

## 7. WireGuard

Bundle MoaV's own WireGuard and AmneziaWG (`NET_ADMIN`). Do **not** use DappNode's WireGuard package for the user-facing VPN.

## 8. Repos and signing

- Repos live under `MotherofallVPNs`, private for now.
- Signing: a new, more secure ETH address will be created later, and we will request that it be added to DappNode's trusted list.

## 9. Packaging

- Core `moav` is a **single multi-service package**.
- `moav-snowflake` and `moav-conduit` are **separate standalone packages**.

Reasons for the split: the 10 KB compose cap, the standalone relay use case, and replacing DappNode's own Snowflake package.

## Consequences for the plan

- Phase 0 shrinks to 0a (egress isolation in core). 0b moves into this repo.
- Phase 0c in the brief (Conduit lifetime counters moved into an exporter) would be a core change and is therefore **not approved**. It either gets handled package-side in `moav-conduit` or goes to Shayan for sign-off.

## Still open from the brief (G.3)

Not answered yet; none of them block Phase 1.

- Q2: target operator (diaspora home users or the wider DappNode community), which sets default user counts.
- Q4: client bundles carry the node's dyndns hostname, the raw IP, or both.
- Q7: Reality default port on DappNode (443 with a fallback, or a non-443 default).
