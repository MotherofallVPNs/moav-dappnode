# Research answers

Answers to the DappNode questions from [brief.md](brief.md) section G.4 that could be settled by reading their code. Recorded **2026-11-19**.

These were questions 1, 3, 4, 5, 7, 8 and 10. They are no longer asked in [internal/DAPPNODE-OUTREACH.md](internal/DAPPNODE-OUTREACH.md); the answers are folded into the plan and listed there as assumptions for DappNode to correct. Questions 2, 6 and 9 (store policy, the WireGuard API heads-up, Snowflake replacement) and the trusted-key half of question 1 still need DappNode's decision.

## How to read this

Everything here comes from reading source. **Nothing was run on a live DappNode.**

- **[source]** read directly in the code at the commits below.
- **[derived]** follows from the code by tracing a call path. Solid, but a live node should confirm.
- **[external]** standard Docker, Compose, Grafana, Prometheus or kernel behaviour, not something in DappNode's repos.
- **[estimate]** a number I calculated, not measured.

Paths are relative to the clones under `/Volumes/Beezhan/data/workspaces/dappnode-research/`.

| Repo | Commit |
|---|---|
| `DNP_DAPPMANAGER` | c1876d9 (2026-11-13) |
| `DAppNodePackage-DMS` | 7629383 (2026-11-09) |
| `DAppNodePackage-Snowflake` | d09ae7a (2026-03-20) |
| `DAppNodePackage-tailscale` | 178131e (2026-11-16) |
| `DappNodePackage-GnosisVPNExitNode` | 959da14 (2026-10-08) |
| `DAppNodeSDK` | 9b7d87e |
| `MoaV` | 6cfe730 (v2.4.0) |

## Summary

| Q | Question | Answer |
|---|---|---|
| 1 | Which registry | Propose `public.dappnode.eth`. Trusted-key request still goes to DappNode |
| 3 | Can a package learn its mapped host port; per-service UPnP | **No.** UPnP control is `upnpDisable` only: whole package, or a list of host port numbers |
| 4 | Bare service names across packages | They resolve network-wide and can collide. Always use `<service>.<shortname>.dappnode` |
| 5 | Per-package network isolation | **No.** Every service is forced onto both shared networks and re-attached every 30 minutes |
| 7 | Large UDP ranges | **A compose port range is collapsed to its first port at install.** List ports one by one; use 64, not 1000 |
| 8 | DMS datasource, recording rules, retention | UID `PBFA97CFB590B2093` is deterministic. No recording rules, no per-package retention |
| 10 | `sysctls`, `deploy.resources.limits` | `sysctls` rejected for every package type. `deploy` passes through and Compose v2 applies it |

The one finding that changes the build is Q7: the brief assumed a 1000-port range meant 1000 UPnP forwards. The code says the range never survives install.

---

## Q3. Host-port mappings and per-service UPnP

**A package cannot learn its own mapped host port.** Every channel a container has was checked:

- **Unauthenticated HTTP API.** `packages/dappmanager/src/api/startHttpApi.ts` lines 230 to 237 list the open endpoints: `/global-envs`, `/env/:dnpName`, `/public-packages`, `/package-manifest/:dnpName`, `/metrics`, `/sign`, `/data-send`. None return ports. [source]
  - `/public-packages` returns only `name`, `version`, `state`, `ip` (`api/routes/publicPackagesData.ts`, `getPublicPackageData`, commented "Return only non-sensitive data").
  - `/env/:dnpName` returns `compose.getUserSettings().environment` only. The same user-settings object holds `portMappings`, but the route does not expose it (`api/routes/env.ts`).
  - `/package-manifest/:dnpName` returns a fixed `pick` list of manifest fields, with no compose data (`api/routes/packageManifest.ts`).
- **Global envs.** `packages/types/src/globalEnvs.ts` has `PUBLIC_IP`, `HOSTNAME`, `DOMAIN`, `STATIC_IP`, `INTERNAL_IP`, `UPNP_AVAILABLE`, `NO_NAT_LOOPBACK` and the client selectors. Nothing per port. [source]
- **Authenticated routes** (`/rpc`, `/mcp`) need an admin session or the MCP API key, which a package does not have. [source]
- **Docker socket** is a bind mount, rejected for non-core packages (Q10).
- **Setup wizard.** A field has exactly one target (`packages/types/src/setupWizard.ts` lines 58 to 62), so one field cannot set a `portMapping` and mirror it into an `environment` value.

**UPnP is controlled only by `upnpDisable`, and it is not per service.**

- Type: `upnpDisable?: boolean | number[]` (`packages/types/src/manifest.ts` line 101). Schema: `true` disables the whole package; an array lists host ports and applies to "both TCP and UDP" (`packages/schemas/src/schemas/manifest.schema.json` lines 484 to 503).
- Logic: `packages/daemons/src/natRenewal/getPortsToOpen.ts`. Every host-mapped port of every package container is opened unless the package has `upnpDisable: true` or the port's **current host number** is in the array.
- No per-service switch, no per-protocol switch.
- The match is on `port.host`, so if the owner remaps the host port in the Network tab, an `upnpDisable` entry for the old number stops matching and the new port is forwarded. [derived]
- UPnP always opens external port equal to host port (`packages/upnpc/src/open.ts`: `-a <ip> <port> <port> <proto> 7200`). [source]

### What we do with it

- Host port always equals container port. The wizard offers **no** `portMapping` fields.
- Client bundles advertise a `PUBLIC_PORT_<PROTO>` environment value that defaults to the container port. An owner who remaps a port in the Network tab must change that value too. This goes in `getting-started.md`. It is the pattern the GnosisVPN package follows.
- The admin UI is never host-mapped. We do not rely on `upnpDisable` to hide it, because a remap defeats the entry.

---

## Q4. Bare service-name DNS on the shared networks

**Aliases DAPPMANAGER guarantees [source]:**

- `packages/utils/src/getPrivateNetworkAliases.ts` and `buildNetworkAlias.ts`: every service gets `<service>.<shortname>.dappnode` on `dncore_network` and `<service>.<shortname>.dappnode.private` on `dnprivate_network`. The main service (or a single-service package) also gets `<shortname>.dappnode`.
- `packages/utils/src/getShortUniqueDnp.ts`: the short name strips `.dnp.dappnode.eth`, else `.dappnode.eth`. So `moav.public.dappnode.eth` gives `moav.public`, and `moav.dnp.dappnode.eth` gives `moav`.
- `packages/dockerCompose/src/setDappnodeComposeDefaults.ts` (`setServiceNetworksWithAliases`) writes these on every install, whatever the package's compose says.

**Bare service names also resolve, across packages.**

- DMS depends on it: `manager/src/params.ts` has `GRAFANA_API_URL = "http://grafana:80"`, and `grafana/datasource.yml` points Loki at `http://loki:3100`. Neither name is a DAPPMANAGER alias. They work because Compose registers each service key as an alias on every network the service joins [external], and those networks are shared by every package on the node.
- Two packages with the same service key therefore share one DNS name on `dncore_network`. Docker's embedded DNS returns every container holding an alias [external], so the caller reaches either one.
- The bare alias is also not guaranteed to exist. When DAPPMANAGER re-attaches a container itself (`packages/daemons/src/dockerNetworkConfigs/connectPkgContainers.ts`, `network.connect` with `Aliases: aliases`), it passes only the `.dappnode` aliases. A container reconnected that way loses its bare name. [derived]

### Conclusion and convention

1. **Every internal call uses the full alias `<service>.<shortname>.dappnode`.** Never a bare service name, never a container name.
2. With the registry proposed in Q1 that means `admin.moav.public.dappnode`, `awg.moav.public.dappnode`, and so on. The UI is `http://moav.public.dappnode`.
3. Prefer distinctive service keys, because a generic key of ours can be hit by another package that relies on bare names (DMS's manager would reach a service of ours called `grafana`). `singbox`, `xray`, `awg`, `wstunnel` and `telemt` are fine. `admin` and `exporters` in the core package, and `proxy` and `exporter` in the Snowflake sketch, are generic. Low risk, but worth settling when the packages are scaffolded.

The GnosisVPN package documents the same convention in a comment on `GNOSISVPN_SERVER_HOST` in its `docker-compose.yml`.

---

## Q5. Per-package network isolation

**No. There is no supported way to keep a service off the shared networks or to add a private one.**

- **Whitelist.** `packages/schemas/src/params.ts`: `DOCKER_WHITELIST_NETWORKS` is `dncore_network`, `dnprivate_network`, `dnpublic_network`. `validateComposeNetworks` and `validateComposeServiceNetworks` in `packages/schemas/src/validateDappnodeCompose.ts` reject any other name, and reject any network with `external: false` ("Docker internal networks are not allowed"). [source]
- **Forced attachment.** `setServiceNetworksWithAliases` in `setDappnodeComposeDefaults.ts` adds `dncore_network` and `dnprivate_network` to every service unconditionally. [source]
- **Re-attachment.** `packages/daemons/src/dockerNetworkConfigs/index.ts` runs every 30 minutes and calls `connectPkgContainers` for every package container on both networks. Detaching at runtime would be undone. [source]
- **`network_mode`.** Only `host` is rejected for non-core packages. `none` and `service:<name>` pass validation, but the forced `networks` block is still written, and Compose refuses a service that sets both [external]. Not usable. [derived]
- `dnpublic_network` is the HTTPS portal's network (`packages/httpsPortal/src/httpsPortal.ts`), for exposing a service, not hiding one.

### What we do instead

- Control APIs (sing-box Clash API, Xray API, telemt API) bind to `127.0.0.1` inside their own container.
- Controller-to-service traffic uses shared named volumes: rendered configs, reload triggers, and Unix sockets where a live channel is needed. Tailscale does this with its `socket` volume shared between `tailscale` and `reporter` (`DAppNodePackage-tailscale/docker-compose.yml`).
- Anything that must listen on the network carries a secret generated in-container.
- Exporter endpoints stay readable by other packages. That is unavoidable and gets a line in the package docs.
- Egress isolation is what stops MoaV users from reaching these networks at all.

---

## Q7. Large UDP ranges for Snowflake

### A compose port range does not survive install

DappNode's package maps `"30000-30999:30000-30999/udp"` (`DAppNodePackage-Snowflake/docker-compose.yml`) and starts the proxy with `-ephemeral-ports-range 30000:30999` (`entrypoint.sh`).

DAPPMANAGER's port parser is not range-aware:

- `packages/dockerCompose/src/ports.ts`, `parsePortMappings`: splits on `/` then `:`, then calls `parseInt` on each side. `parseInt("30000-30999")` is `30000`. The mapping parses as host 30000, container 30000, UDP.
- `packages/dockerCompose/src/userSettings.ts`, `applyUserSettings`: for every service it sets `ports: stringifyPortMappings(parsePortMappings(service.ports))`, whether or not the user changed anything.
- `packages/installer/src/installer/getInstallerPackageData.ts` line 97 calls `compose.applyUserSettings(...)` on every install and update, and the result is what gets written to disk and started.

So the installed compose holds `"30000:30000/udp"`: one port, not 1000. The same parser feeds `verifyCompose` and `getPortsToOpen`. No test in the repo covers a range. **[derived]** Confirm on a node by running `docker port` against the installed Snowflake container.

Two things fit this reading:

- The Snowflake README warns the proxy "might get classified as a restricted NAT". With the proxy choosing among 1000 ports and only one published, that is what you would see.
- The range contains 30303, the Ethereum p2p default. A real 1000-port mapping would fail to start on any node where an execution client already publishes 30303/udp.

This corrects brief E.3, which assumed 1000 UPnP forwards.

### What a port costs

Per host-mapped port:

- **UPnP.** One `docker run --rm --net=host --entrypoint=/usr/bin/upnpc <dappmanager image> -a ...` per port (`packages/upnpc/src/upnpcCommand.ts`, `open.ts`), run one after another in a single loop shared by all packages (`packages/daemons/src/natRenewal/index.ts`). The first pass after DAPPMANAGER starts also runs a `close` container per port. Passes run at 5 and 15 minutes, then hourly (`NAT_RENEWAL_DAEMON_INTERVAL: 1 * HOUR`, `packages/params/src/params.ts` line 163), with a 7200 s lease. [source]
- **Docker.** One DNAT rule per port, plus one `docker-proxy` process per port per address family when the userland proxy is on, which is Docker's default. Whether DappNode hosts turn it off was not checked. [external]
- **Router.** Consumer routers cap their UPnP tables, often at a few dozen to a couple of hundred entries. [external]
- **Compose size.** A listed port is 26 bytes. The 10 KB compose cap (`packages/types/src/releaseFiles.ts`) puts the ceiling near 300 ports.

| Ports | UPnP containers per hourly pass | Time per pass, at 2 to 3 s each [estimate] | `docker-proxy` processes | Compose bytes |
|---|---|---|---|---|
| 1 (their package today, if the range collapses) | 1 | seconds | up to 2 | 26 |
| 32 | 32 | 1 to 2 min | up to 64 | 0.8 KB |
| **64** | **64** | **2 to 3 min** | **up to 128** | **1.7 KB** |
| 128 | 128 | 4 to 6 min | up to 256 | 3.3 KB |
| 1000 | 1000 | 35 to 50 min, most of the hour | up to 2000 | 26 KB, over the cap |

A 1000-port mapping would be unworkable even if ranges were honoured: the renewal loop is shared, so every other package's ports would wait behind it.

### Recommendation for `moav-snowflake`

- **64 UDP ports, each listed as its own compose entry.** Never a range.
- **Default capacity 20, wizard maximum 32.** Each client connection takes one UDP port per container interface, and every DappNode container has two (`dncore_network`, `dnprivate_network`), so plan for two ports per client. **[external, to confirm]** 64 ports covers 32 clients; the default leaves headroom for connections that overlap while closing.
- **Move the block off 30000 to 30999.** That range holds 30303 and is the one DappNode's package uses. Stay below 32768 so published ports do not sit in the host's ephemeral range. Working choice: **28000 to 28063/udp**, checked against installed packages in Phase 1.
- `requirements.notInstalledPackages: ["snowflake.public.dappnode.eth"]` so the two never run together. DMS uses the same key in its manifest.
- Leave UPnP on for the block. Forwarded ports are what avoid the restricted-NAT classification.
- **Phase 1 measurements:** ports in use per client, duration of a NAT renewal pass, whether the router accepts 64 entries. Fall back to 32 ports and capacity 16 if any of them is a problem.

---

## Q8. DMS datasource, recording rules, retention

### Datasource reference

`DAppNodePackage-DMS/grafana/datasource.yml` provisions the Prometheus datasource with `name: Prometheus`, `isDefault: true`, `editable: true` and **no `uid`**. [source]

When a provisioned datasource has no UID, Grafana derives one from the name: `P` followed by the first 16 hex characters of SHA-256 of the name, in upper case [external]. For `Prometheus` that is `PBFA97CFB590B2093`. I computed it and it matches the UID DAPPMANAGER's own dashboard hardcodes (`DNP_DAPPMANAGER/dappmanager-grafana-dashboard.json`). So the UID is not random per node. It is stable for as long as DMS keeps the name `Prometheus` and adds no explicit `uid`.

**Use this in every panel and target:**

```json
"datasource": { "type": "prometheus", "uid": "PBFA97CFB590B2093" }
```

- Our generator rewrites MoaV's `{"type":"prometheus","uid":"prometheus"}` to this at build time.
- DMS's bundled dashboards use the legacy form `"datasource": "Prometheus"` (`docker-grafana-dashboard.json`, `host-grafana-dashboard.json`). It resolves by the same name, so it breaks under the same conditions. The object form is the one DappNode's newer dashboard uses.
- Do not use `__inputs` placeholders. The DMS manager posts dashboards straight to Grafana's create/update API (`manager/src/grafana/index.ts`, `createUpdateDashboard`) and never substitutes inputs. [source]

**Dashboard UIDs.** `manager/src/grafana/uid.ts` prefixes any UID that does not start with the package short name, then replaces non-alphanumerics with `-` and cuts to 40 characters. Under `moav.public.dappnode.eth` the short name is `moav.public`. We set UIDs like `moav.public-overview` so they pass unchanged and land as `moav-public-overview`.

### Recording rules: not possible

- `prometheus/prometheus.yml` is the whole config: a single `manager_sd` job with `scrape_interval: 10s` and `file_sd_configs`. There is no `rule_files` entry. [source]
- It is copied into the image at build time (`prometheus/Dockerfile`), so a package cannot add to it.
- The manager only writes target files to `/prometheus_file_sd/<dnpName>.json` (`manager/src/prometheus/index.ts`). [source]

### Retention: one setting for the whole node

- `--storage.tsdb.retention.time=${DATA_RETENTION_DAYS}d` (`prometheus/Dockerfile`), default 15 (`docker-compose.yml`), changed by the owner in DMS's wizard (`setup-wizard.yml`). [source]
- No per-package or per-job retention.

### Consequences

- **Lifetime totals live in our exporters**, persisted to a named volume and exposed as counters. The Snowflake exporter already works this way. The Conduit totals that depend on `conduit_lifetime.rules.yml` have to move package-side in `moav-conduit`.
- Dashboards must not assume more than 15 days of history.
- Per-target labels are written through unchanged (`manager/src/monitoring/index.ts`), so `job`, `__metrics_path__` and Prometheus's per-target `__scrape_interval__` [external] can go in `prometheus-targets.json`.

---

## Q10. `sysctls` and `deploy.resources.limits`

### `sysctls`: not allowed, for any package type

- `dockerComposeSafeKeys` (`packages/types/src/compose.ts` lines 161 to 195) has no `sysctls`.
- `validateComposeService` (`packages/schemas/src/validateDappnodeCompose.ts`) rejects every service key outside that list. The check does not look at `isCore`, so core packages are rejected too. [source]
- It runs on the raw release compose before defaults are applied (`packages/installer/src/dappnodeInstaller.ts`, `getRelease` then `validateSchemas`), so an unknown key fails the install. It is not silently dropped. [source]
- The only bypass is `SKIP_COMPOSE_VALIDATION` on DAPPMANAGER itself (`packages/schemas/src/params.ts`), which is a developer switch.

Effect on AmneziaWG. MoaV's compose sets `net.ipv4.ip_forward=1` and `net.ipv4.conf.all.src_valid_mark=1` on the `amneziawg` service (`MoaV/docker-compose.yml`):

- `ip_forward` cannot be set from inside. The GnosisVPN package documents that `/proc/sys` is read-only even with `NET_ADMIN`, that a new network namespace inherits the value from the host, and that a Docker host already has it at 1 (`DappNodePackage-GnosisVPNExitNode/gnosisvpn-server/entrypoint.sh` lines 44 to 54). Our entrypoint makes the same check and warns.
- `src_valid_mark` is needed by `wg-quick` style policy routing on a full-tunnel **client**. A server does not need it. [external]
- IPv6 forwarding is not inherited the same way [external], so plan for **IPv4 only inside the tunnel** on DappNode until tested.

### `deploy.resources.limits`: allowed, and applied

- `deploy` is in `dockerComposeSafeKeys`, and `setDappnodeComposeDefaults` copies safe keys through untouched. [source]
- DAPPMANAGER runs Compose v2: its `Dockerfile` installs `docker-cli-compose`, and `packages/dockerApi/src/compose/cli.ts` shells out to `docker compose`. Compose v2 applies `deploy.resources.limits` (memory, cpus) to ordinary containers [external].
- Precedent: `gnosisvpn-exit-node.public.dappnode.eth` sets `deploy.resources.limits.memory` on both services.
- Confirm in Phase 1 with `docker inspect` (`HostConfig.Memory`, `NanoCpus`).

### The full allow list

- **Allowed service keys:** `cap_add`, `cap_drop`, `command`, `depends_on`, `devices`, `entrypoint`, `environment`, `expose`, `extra_hosts`, `healthcheck`, `labels`, `logging`, `network_mode`, `networks`, `ports`, `privileged`, `restart`, `stop_grace_period`, `stop_signal`, `user`, `volumes`, `working_dir`, `security_opt`, `image`, `build`, `pid`, `container_name`, `dns`, `ulimits`, `deploy`, `shm_size`.
- **Not allowed (MoaV uses these today):** `sysctls`, `read_only`, `tmpfs`, `mem_limit`, `cpus`, `init`, `profiles`, `env_file`.
- **Rejected for non-core:** `privileged: true`, `network_mode: host`, `pid` other than `service:*`, and bind mounts. Bind mounts are open only to nine named DappNode packages (`DOCKER_WHITELIST_BIND_VOLUMES`).
- **Overwritten regardless:** `container_name`, `image`, `logging`, `dns`, `networks`.
- **What AmneziaWG needs is allowed:** `cap_add: NET_ADMIN` and `devices: /dev/net/tun`. `devices` is not validated beyond being a safe key, and Tailscale, a `type: service` package, ships `net_admin` with `/dev/net/tun` (plus `sys_module`, which we do not need). MoaV's `SYS_MODULE` and `/lib/modules` mount are dropped; userspace `amneziawg-go` does not need them.

---

## Q1. Registry recommendation

**Propose `public.dappnode.eth`:** `moav.public.dappnode.eth`, `moav-snowflake.public.dappnode.eth`, later `moav-conduit.public.dappnode.eth`.

Why:

1. **It is the open registry.** The SDK README: "a public APM registry in which anyone can create their own APM repository" (`DAppNodeSDK/README.md` line 5). We can publish without waiting on a grant, which suits building phases 0 to 4 in a row.
2. **The closest precedents are there.** DappNode's own Snowflake package (`snowflake.public.dappnode.eth`), which ours replaces, and the GnosisVPN exit node (`gnosisvpn-exit-node.public.dappnode.eth`), the nearest architectural match.
3. **Trust is granted per registry, and third parties sit on the public side.** Each entry in `DEFAULT_RELEASE_TRUSTED_KEYS` (`packages/params/src/params.ts` lines 294 onward) is scoped by `dnpNameSuffix`. Independent teams are trusted for `.public.dappnode.eth`: HOPR Team, ETC Cooperative, Blockswap Labs, Nektar Network, ethPandaOps. The `.dnp.dappnode.eth` entries are DappNode itself and core-infrastructure teams: Nethermind, Lodestar, Besu, Lighthouse, Gnosis, LUKSO, Swarm, Aztec, Shutter.
4. **It keeps responsibility with us.** A circumvention proxy with a residential exit is a policy-sensitive product. `dnp.dappnode.eth` would read as DappNode's own curation.

What it costs, all handled at build time:

- Longer aliases: `admin.moav.public.dappnode`, UI at `http://moav.public.dappnode`.
- DMS dashboard UID prefix becomes `moav.public` (Q8).

**Still needs DappNode.** `packages/installer/src/calls/packageInstall.ts` refuses a release that is not `signedSafe` unless the owner ticks the bypass. `signedSafe` is true in two cases only (`packages/toolkit/src/repository/repository.ts` lines 196 to 217): the release is signed by a key in the trusted list for that registry suffix, or it is served from DappNode's mirror. Both are in DappNode's hands. The request is: add our signing key, scoped to `.public.dappnode.eth`.

If DappNode would rather host it under `dnp.dappnode.eth`, we accept. The aliases get shorter and nothing else changes.
