# Control plane: what is stubbed and what it has to provide

**State: not designed, not built. This file is a list of requirements and open decisions. It is not an API.**

## Why it is deferred

In MoaV the control plane is a one-shot `bootstrap` container, a set of user scripts and the admin app. They work through host bind mounts (`./configs`, `./state`, `./outputs`), the Docker socket (`docker compose exec` and `restart`) and compose profiles. DappNode allows none of the three (brief, B.2).

[DECISIONS.md](../docs/DECISIONS.md), section 5, puts the replacement in this repo, and [ROADMAP.md](../docs/ROADMAP.md) makes it a requirement of Phase 2. It has not been designed. How much of MoaV's bootstrap and admin code can be layered over, and how a running service is told to reload, are decisions that shape everything else, so this scaffold does not guess them. It ships the services that do not depend on the answer and marks the rest.

## What is stubbed

Search for `STUB(control-plane)` and `TODO(control-plane)`.

| Where | Today | Missing |
|---|---|---|
| `admin/` (whole service) | Serves a static placeholder page on port 80 | Everything in "Requirements" below |
| `singbox/dappnode-entrypoint.sh` | Idles until `/configs/sing-box/config.json` exists, then starts MoaV's entrypoint once. Runs the sing-box exporter throughout | Reload on a changed config, protocol toggles |
| `xray/dappnode-entrypoint.sh` | Idles until `/configs/xray/config.json` exists, then starts MoaV's entrypoint once, on a copy with the stats API pinned | Reload on a changed config, protocol toggles |
| `awg/dappnode-entrypoint.sh` | Idles until `/configs/amneziawg/awg0.conf` exists, then starts MoaV's entrypoint once, on a copy with the listen port pinned. Publishes the filtered peer state for the exporter throughout | Reload on a changed config (a new peer needs a restart today), protocol toggles |
| `telemt/dappnode-entrypoint.sh` | Idles until `/configs/telemt/config.toml` exists, then starts MoaV's entrypoint once, on a private copy with the port, the localhost-only read-only API and two privacy switches pinned. Runs the telemt exporter throughout | Reload on a changed config, protocol toggles |
| `wstunnel/dappnode-entrypoint.sh` | Idles until `/configs/wstunnel/path.secret` exists and is well formed, then starts MoaV's entrypoint once, with the one destination (`moav-awg`'s port), plain `ws://` and the log level pinned | Reload on a changed secret, protocol toggles |
| `setup-wizard.json` | Ten values stored as environment on `moav-admin` | Nothing reads them |

With the stub in place no config is ever written, so `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel` and `moav-awg` idle and the package relays nothing. On the test node Reality and Shadowsocks-2022 were brought up by writing `sing-box/config.json` to the `configs` volume by hand, XHTTP by writing `xray/config.json`, and AmneziaWG by writing `amneziawg/awg0.conf`, as described in the next section; the keys, the user and the client configs were made outside the package.

## What the scaffold already fixes

This is what the five built protocol services consume today. It follows MoaV's own layout, and it is provisional: change both sides together.

- **Config location.** `configs` volume, `sing-box/config.json`, `xray/config.json`, `telemt/config.toml`, `amneziawg/awg0.conf` and `wstunnel/path.secret`, the same tree as MoaV's `configs/` (the secret is MoaV's `state/keys/wstunnel-path.secret`, moved to where a read-only mount can see it). `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel` and `moav-awg` mount it read-only. The telemt config holds every user's secret, the path secret is a credential: no broader than 640.
- **Identity.** `moav-admin`, `moav-singbox`, `moav-xray`, `moav-telemt` and `moav-wstunnel` run as uid 2000, gid 2000. Whatever is written to `configs` must be readable by that uid. `moav-awg` is root with gid 2000 and without `DAC_OVERRIDE`, so it reads `configs` through the group: the AmneziaWG config and its directory must be group-readable (640 and 750 on the test node). It holds the server's private key, so not more than that. `state` is mounted by `moav-admin` only.
- **A config must appear complete.** The gate starts the service as soon as a non-empty file exists. Write to a temporary name and rename.
- **Egress isolation is not the control plane's job.** The entrypoints add the block list to the runtime copy at every start and pin it on. A rendered config needs no egress rules and cannot remove them.
- **Neither is the Clash API.** `moav-singbox` sets `experimental.clash_api` in the runtime copy at every start: `127.0.0.1:9090`, with a secret made for that run. A rendered config needs no `clash_api`, and one it carries is overwritten. There is no Clash API secret to generate, store or hand over, and nothing outside the `moav-singbox` container can reach the API, the `moav-admin` service included.
- **Nor telemt's port and API, nor wstunnel's destination.** `moav-telemt` pins the listen port, the read-only localhost API and the privacy switches (no `tg://proxy` link in the log, no per-address observation); `moav-wstunnel` pins the one destination a client may ask for, plain `ws://` and the log level. A rendered telemt config needs none of those; the path secret must be 16 to 128 characters of `A-Z a-z 0-9 _ -` or the service idles with a message.
- **Nor the AmneziaWG listen port, nor what its exporter may see.** `moav-awg` pins the port and publishes the peer state itself, filtered (../README.md, "Metrics"). A rendered config has no say in either.
- **Nor is Xray's stats API.** `moav-xray` sets `api`, `stats`, the counter switches in `policy` and the `api-in` inbound in the runtime copy at every start: `StatsService` alone, on `127.0.0.1:10085`, with `api-in` as the only route to it. A rendered config needs none of them, and what it carries is overwritten; an inbound of its own tagged `api-in`, and any rule that leads to the API, are dropped. Nothing outside the `moav-xray` container can reach the API, the `moav-admin` service included, so users cannot be added through it: a new user means a new config.
- **What MoaV's unmodified entrypoints and exporters expect of a config:**
  - sing-box: no `log.output` (the entrypoint adds it and scrubs destinations), the cache file under `/var/log/sing-box/`, users with a `name`, inbounds on 443, 8388 and 8389.
  - Xray: `log.access` at `/var/lib/moav-metrics/xray-access.log`, user emails of the form `<name>@moav`, users at policy level 0 (the default), the inbound on 2096.
  - AmneziaWG: an `[Interface]` with `Address`, `PrivateKey`, `MTU` and the AmneziaWG parameters, and one `[Peer]` per user with a `# <name>` line directly above its `PublicKey`. The exporter labels the user's series with that name, and `moav-awg` hands the name over only if it is made of letters, digits and `._@-`. `ListenPort` is set to 51821 in the runtime copy whatever the config says, and `PostUp` and `PostDown` are never run: MoaV's entrypoint installs the forwarding and egress rules itself. IPv4 is the only family that was checked.

## Requirements

What the control plane has to do, and who depends on it. Each one names the MoaV code that does it today.

1. **First-start bootstrap, idempotent.** Generate every secret in-container (Reality key pair and short id, Shadowsocks and Snell keys, the AmneziaWG key pair and parameters, admin password) and keep them on `state`. Never as environment: `/env/<dnpName>` is readable by every package. Existing state wins, so that a restored backup comes back unchanged. *MoaV: `scripts/bootstrap.sh`, `scripts/lib/keys.sh`.*
2. **Render the configs** for sing-box, Xray and AmneziaWG from state and settings into `configs`. *MoaV: `configs/*/config.json.template`, `scripts/lib/sing-box.sh`, `scripts/lib/xray.sh`, `scripts/lib/amneziawg.sh`.*
3. **Users.** Add, revoke and list users, and produce each user's client bundle. Only the owner can do it. *MoaV: `scripts/user-add.sh`, `user-revoke.sh`, `generate-user.sh`, `singbox-user-add.sh`, `awg-user-revoke.sh`.*
4. **Apply a change to running services without Docker access.** No `docker exec`, no `docker restart`. Needed by `moav-singbox`, `moav-xray` and `moav-awg`, which today only have the start-up gate.
5. **Protocol toggles.** A protocol that is switched off does not listen. A container whose protocols are all off idles; it does not exit.
6. **Status without Docker.** The admin page learns service health by probing, not by listing containers.
7. **Admin page** on port 80 of the main service (`http://moav.public.dappnode`), authenticated, never host-mapped. The password reaches the owner without passing through the wizard.
8. **Public endpoint for bundles.** From DappNode's global environment, not from an external lookup. The manifest declares no `globalEnvs` yet.
9. **Metrics inputs.** MoaV's sing-box exporter takes user names from the log and everything else from the Clash API. Both are wired inside the `moav-singbox` container and ask nothing of the control plane (see "What the scaffold already fixes"). Xray's counters are wired the same way inside `moav-xray`, and AmneziaWG's inside `moav-awg`, which needs the `# <name>` lines listed under that heading. The Xray exporter's per-user connection counts come from the access log, so they need what the Xray entry under that heading lists; what else that log holds is an open point in ../README.md.

## Open decisions

None of these is decided here. Options are listed where the constraints already narrow them; they are not recommendations.

1. **Reuse or rewrite.** DECISIONS says to layer over MoaV's code. `admin/main.py` and the user scripts call Docker throughout, and how much survives with shims is not known. A spike is needed before anything else.
2. **Reload mechanism (requirement 4).** MoaV's entrypoints copy the config once and `exec` the daemon as PID 1. So a reload needs either a supervisor inside the protocol containers, or the daemon exiting so that `restart: unless-stopped` starts it again. What triggers it (a file watch, a trigger file, a Unix socket on a shared volume) is open, and so is whether open connections may drop. AmneziaWG differs: MoaV's entrypoint stays beside the daemon as a monitor loop, and `awg syncconf` applies a new peer list to a running interface, so `moav-awg` needs the trigger only. Not tried.
3. **Toggle semantics (requirement 5).** Per protocol inside one config, per container, or both, and whether a toggle takes a package restart.
4. **Clash API exposure (requirement 9). Decided: the exporter moves into the `moav-singbox` container.** The roadmap says control APIs bind to localhost, and MoaV's sing-box exporter runs in another container and reaches the Clash API over the network with a stored secret. Of the two ways out, the exporter in the `moav-singbox` container was chosen over the API on the shared network: the API stays on `127.0.0.1`, and no secret has to cross between containers or be kept on a volume. It is built and was checked on the test node (../README.md, "Metrics" and "Checked so far"). What it costs: the exporter runs as uid 2000 beside sing-box, not as `nobody` in a container without the `configs` volume. What it leaves open: the `moav-admin` service cannot read the Clash API either, so a status page that wants live connections has to take them from the exporter's metrics or from a new interface.
5. **How the owner gets the admin password.** `data-send` to DAPPMANAGER (700 characters per key, 20 keys) or another route.
6. **Public endpoint.** The node's dyndns hostname, the raw IP, or both, and what happens to issued bundles when the home IP changes (DECISIONS, still open, Q4).
7. **Permission model.** One uid for `moav-admin`, `moav-singbox` and `moav-xray`, and its group for `moav-awg`, is this scaffold's choice. MoaV keeps state root-owned with a separate admin uid.
8. **Bundles.** Whether they get their own `outputs` volume, and whether it belongs in the backup.
9. **Wizard inputs.** The seven environment names are MoaV's bootstrap inputs (`ENABLE_REALITY`, `ENABLE_XHTTP`, `ENABLE_SS`, `ENABLE_SNELL`, `ENABLE_AMNEZIAWG`, `REALITY_TARGET`, `INITIAL_USERS`). Confirm them or replace them.
