# MoaV on DappNode: technical brief

Status: investigation only. No code written, no repo created, nothing pushed.
Date: 2026-11-19. Waiting on Shayan's approval of the plan in section G.

> **Updated 2026-11-19, after decisions and source research.** This brief is the investigation record. Three things have moved on since it was written:
>
> 1. **WireGuard is dropped from the DappNode package.** AmneziaWG is the only tunnel protocol. Sections A.6, B.1, B.3, B.4 and G.2 are updated below. Section C and the WireGuard rows in F are left as written: they explain why DappNode's WireGuard package was never an option, and the MoaV-core WireGuard container they discuss is simply not packaged. MoaV core still ships WireGuard for non-DappNode deployments.
> 2. **Most of G.4 is answered.** Questions 1, 3, 4, 5, 7, 8 and 10 were settled from DappNode's source in [RESEARCH-ANSWERS.md](RESEARCH-ANSWERS.md). Where that file contradicts an **[inferred]** note here, it wins. The main correction is E.3: a compose port range is reduced to its first port at install, so the "1000 UPnP forwards" concern does not arise, and ports must be listed one by one.
> 3. **Decisions are in [DECISIONS.md](DECISIONS.md)**, which wins over this file.

## 0. Summary

**Verdict: feasible, but it is a port, not a repackage.** MoaV's `docker-compose.yml` cannot be used on DappNode as it stands. Three things MoaV relies on are forbidden for normal DappNode packages: host bind mounts, the Docker socket, and custom or host networking. The work is mostly in MoaV's control plane (bootstrap, user add/revoke, reload), not in the protocols.

Recommended shape:

1. **Two packages, Snowflake first.** `moav-snowflake` (small, proves the whole pipeline) and then `moav` (domainless core). Conduit becomes a third small package later.
2. **Do not use DappNode's WireGuard package for MoaV's user-facing WireGuard.** It is the owner's admin VPN into the node. Bundle MoaV's own WG and AmneziaWG containers. Use DappNode's WG/Tailscale only as the way the owner reaches the MoaV admin UI.
3. **Integrate with DMS instead of shipping Grafana and Prometheus.** Keep MoaV's exporters in the package, ship dashboards and scrape targets as release files. Six concrete dashboard changes are needed (section D).
4. **Egress isolation is a hard prerequisite.** Today MoaV lets proxy users reach private IP ranges. On a home DappNode that means the owner's LAN and the DappNode admin network. This must be fixed in MoaV before any package ships.
5. **The home IP becomes the exit.** Unlike Snowflake and Conduit, MoaV's proxy protocols exit traffic from the operator's residential IP. That is a product and legal decision, not a technical one.

Evidence labels used below: **[source]** means I read it in the code at the commits listed in the appendix. **[inferred]** means it follows from the code but must be confirmed on a live DappNode.

One gap to disclose: the Explorer at dappnode.github.io/explorer is a client-rendered app over the on-chain registries, so I could not enumerate it from a script. I picked the comparable packages from the `dappnode` GitHub org instead.

---

## A. What a DappNode package is

A DappNode package (DNP) is a Docker Compose project plus a manifest, distributed as an IPFS directory and registered under an ENS name in an on-chain registry (Aragon APM). The DAPPMANAGER core package downloads it, validates it, rewrites the compose, and runs it.

### A.1 Files

| File | Required | Limit | Purpose |
|---|---|---|---|
| `dappnode_package.json` | yes | 100 KB | Manifest: name, version, type, deps, global envs, backup, links |
| `docker-compose.yml` | yes | **10 KB** | Services, named volumes, ports |
| `avatar.png` | for a published release | 100 KB | Store icon |
| `setup-wizard.yml` | no | 100 KB | Install-time form (`version: "2"`) |
| `getting-started.md` | no | 100 KB | Shown once after install |
| `disclaimer.md` | no | 100 KB | Must-accept text |
| `prometheus-targets.json` | no | 10 KB | Scrape targets handed to DMS |
| `*grafana-dashboard.json` | no, multiple allowed | 10 MB each | Dashboards handed to DMS |
| `notifications.yaml` | no | 10 KB | Alert definitions |
| `Dockerfile` per service | if building | n/a | Images are built by the SDK and shipped in the release |

Source: `DNP_DAPPMANAGER/packages/types/src/releaseFiles.ts` (regexes and size caps). Files are matched by regex; a misnamed file is silently ignored.

The 10 KB compose cap matters for us. MoaV's compose is 47 KB with 33 services.

### A.2 Manifest keys that matter for MoaV

Required: `name`, `version`, `description`, `type`, `license` (`packages/schemas/src/schemas/manifest.schema.json`).

- `name`: `moav.public.dappnode.eth` (open registry, anyone can publish) or `moav.dnp.dappnode.eth` (DappNode-curated registry).
- `version`: strict `x.y.z`.
- `type`: `service`. `dncore` is reserved for DappNode's own core packages and is what unlocks host networking, privileged mode and bind mounts.
- `upstream`: `[{repo, version, arg}]` to pin MoaV and component versions.
- `mainService`: which service gets the short alias `moav.dappnode`.
- `architectures`: `["linux/amd64", "linux/arm64"]`.
- `globalEnvs`: `[{envs: ["PUBLIC_IP","HOSTNAME","DOMAIN","INTERNAL_IP","UPNP_AVAILABLE"], services: [...]}]`. Injected as `_DAPPNODE_GLOBAL_<NAME>` (`packages/types/src/globalEnvs.ts`). Also readable at `http://my.dappnode/global-envs/<NAME>`.
- `dependencies` / `optionalDependencies`: ENS name to semver range or IPFS hash.
- `requirements`: `minimumDappnodeVersion`, `notInstalledPackages`.
- `backup`: `[{name, path, service}]` with absolute paths. Gives a backup/restore tab.
- `upnpDisable`: `true` or a list of host ports to exclude from automatic UPnP forwarding.
- `exposable`: HTTP services the user may publish through the HTTPS portal.
- `warnings`, `disclaimer`, `links`, `categories` (fixed enum; `Communications` fits).

### A.3 Compose rules DappNode enforces

Source: `packages/schemas/src/validateDappnodeCompose.ts`, `packages/schemas/src/params.ts`, `packages/types/src/compose.ts`, `packages/dockerCompose/src/setDappnodeComposeDefaults.ts`.

- Compose version 3.4 or higher.
- Image tag must be exactly `<service>.<dnpName>:<version>`.
- Only these service keys are allowed: `cap_add, cap_drop, command, depends_on, devices, entrypoint, environment, expose, extra_hosts, healthcheck, labels, logging, network_mode, networks, ports, privileged, restart, stop_grace_period, stop_signal, user, volumes, working_dir, security_opt, image, build, pid, container_name, dns, ulimits, deploy, shm_size`.
- Not allowed for a non-core package: `privileged: true`, `network_mode: host`, `pid: host`, bind mounts of any kind, networks other than `dncore_network` / `dnprivate_network` / `dnpublic_network`, volume long syntax, volume properties.
- Rewritten by DAPPMANAGER regardless of what we write: `container_name` (becomes `DAppNodePackage-<service>.<dnpName>`), `logging` (forced json-file 10m x 3), `dns` (removed), `networks` (every service is attached to `dncore_network` and `dnprivate_network` with generated aliases).

MoaV compose keys with **no DappNode equivalent**: `read_only`, `tmpfs`, `mem_limit`, `cpus`, `sysctls`, `init`, `profiles`, `env_file`. Resource limits can move to `deploy.resources.limits` (the GnosisVPN package does this). The read-only root filesystem hardening is simply lost.

### A.4 Networking model

- `dncore_network` is `172.33.0.0/16`; `dnprivate_network` is `10.20.0.0/24` (`packages/params/src/params.ts`). **Every package on the node shares them.** There is no per-package network.
- DNS aliases (`packages/utils/src/buildNetworkAlias.ts`): each service gets `<service>.<shortName>.dappnode`; the main service also gets `<shortName>.dappnode`. Short name strips `.dnp.dappnode.eth`, so:
  - `moav.dnp.dappnode.eth` gives `admin.moav.dappnode` and `moav.dappnode`
  - `moav.public.dappnode.eth` gives `admin.moav.public.dappnode` and `moav.public.dappnode`
- **[inferred] Bare service names collide across packages.** Compose registers the service key itself as an alias on each network, which is why DMS's manager can call `http://grafana:80`. If MoaV shipped services called `grafana`, `prometheus`, `wireguard`, `api` or `manager`, they would share a DNS name with DMS's or DNP_WIREGUARD's containers on the same network. MoaV service names must be unique and all internal calls must use the full `<service>.moav.dappnode` alias.
- Every host-mapped port is automatically forwarded on the home router by UPnP (`packages/daemons/src/natRenewal/getPortsToOpen.ts`) unless listed in `upnpDisable`.
- A host port clash is not resolved at install. `docker compose up` fails and the install rolls back.

### A.5 Publishing and trust

- Dev loop needs no IPFS: build with plain Docker, validate with the DappNode MCP tool `dappnode_validate_package`, install on a real node with `dappnode_install_dev_package` (needs a DappNode with the MCP API key enabled).
- Release: `npx @dappnode/dappnodesdk build` produces an IPFS hash; `publish <patch|minor|major>` creates the registry transaction. CI pattern in the reference repos uses Pinata plus a `DEVELOPER_ADDRESS` secret.
- **Trust gate [source]:** `packages/installer/src/calls/packageInstall.ts` refuses a release that is not signed by a known key unless the user ticks the "bypass signed restriction" option. Known keys are a hardcoded list (`DEFAULT_RELEASE_TRUSTED_KEYS` in `packages/params/src/params.ts`: DappNode Association, Nethermind, Lodestar, Besu, HOPR Team, Gnosis, others). To install without a warning, our signing key has to be added there by the DappNode team, or the package has to be served through their mirror.

### A.6 Minimum viable layout for the MoaV package

```
DAppNodePackage-moav/
├── dappnode_package.json
├── docker-compose.yml            # under 10 KB, 7 services
├── setup-wizard.yml
├── getting-started.md
├── disclaimer.md
├── avatar.png
├── prometheus-targets.json
├── singbox-grafana-dashboard.json   (+ xray, amneziawg, telemt, overview)
├── notifications.yaml            # later phase
├── build/
│   ├── admin/Dockerfile          # controller: bootstrap + admin UI + user scripts
│   ├── singbox/Dockerfile
│   ├── xray/Dockerfile
│   ├── awg/Dockerfile
│   ├── wstunnel/Dockerfile
│   ├── telemt/Dockerfile
│   └── exporters/Dockerfile      # all Python exporters in one image
└── scripts/gen-dms-dashboards    # derives DMS dashboards from upstream MoaV JSON
```

The Dockerfiles should pull MoaV at a pinned tag (`upstream` in the manifest) and reuse its entrypoints, so the package repo stays thin and MoaV stays the single source.

---

## B. Recommended architecture, domainless first

### B.1 What domainless mode includes

From `lib/bootstrap.sh` (`cmd_domainless`) and the README protocol table: Reality, XHTTP, Shadowsocks-2022, Snell, WireGuard, AmneziaWG, WireGuard over wstunnel, Telegram MTProxy, GooseRelay (opt-in), admin UI (self-signed), Conduit, Snowflake. Disabled: Trojan, AnyTLS, Hysteria2, TrustTunnel, CDN, and all four DNS tunnels.

**On DappNode, by decision:** WireGuard and WireGuard over wstunnel are left out. The package ships AmneziaWG and AmneziaWG over wstunnel instead.

### B.2 The real problem: MoaV's control plane assumes a host

| MoaV today | Why it fails on DappNode |
|---|---|
| `./configs`, `./outputs`, `./state`, `.:/project:ro` bind mounts | Bind mounts are rejected for non-core packages |
| `docker-proxy` with `/var/run/docker.sock`; admin uses it for status, `user-add.sh` uses `docker compose exec/restart` | The socket is a bind mount, so it is forbidden |
| One-shot `bootstrap` container under the `setup` profile | No profiles; an exited container looks like a crash in the UI |
| Compose `profiles` select which protocols run | Not an allowed key; every service in the compose always starts |
| Hardcoded names: `moav-wireguard:51820`, `sing-box:1080`, `prometheus:9091`, `moav_moav_state` | Container names are rewritten; bare names collide (A.4) |
| `moav_net` and isolated `moav_mgmt` | Custom networks are rejected |
| `snowflake` with `network_mode: host` | Rejected |
| `cadvisor` privileged, `node-exporter` host mounts | Rejected |

So MoaV needs a "no Docker access" runtime mode. That is worth having upstream anyway (it is the same thing Podman or Kubernetes would need). The pieces:

1. **Controller container.** `admin` runs the bootstrap logic idempotently at start, then serves the admin UI and runs the user scripts. It writes rendered configs into shared named volumes.
2. **File-triggered reload.** Each protocol container watches its config in the shared volume and reloads itself (`sing-box reload`, restart xray, `awg syncconf`). No `docker exec`. The codebase already moved in this direction for the exporters (`publish_state()` in `scripts/wireguard-entrypoint.sh` replaced a Docker-socket read).
3. **Status by probe.** The admin dashboard checks health over TCP/HTTP instead of listing containers.
4. **Configurable peer hostnames.** Replace hardcoded service names with env values so they can be set to `singbox.moav.dappnode` and so on.
5. **Protocol toggles as env.** `ENABLE_*` per service. A disabled service's entrypoint idles instead of exiting.

### B.3 Service mapping

| DappNode service | MoaV source | Host ports (default) | Caps and devices | Notes |
|---|---|---|---|---|
| `admin` (main service) | `admin`, `bootstrap`, user scripts | **none** | default | UI at `http://moav.public.dappnode` (`http://moav.dappnode` under the `dnp` registry). Must not be host-mapped, or UPnP publishes it to the internet |
| `singbox` | `sing-box` | 443/tcp, 8388/tcp+udp, 8389/tcp | `NET_BIND_SERVICE`; check whether `NET_ADMIN` is really needed | Reality, Shadowsocks-2022, Snell |
| `xray` | `xray` | 2096/tcp | none | XHTTP + Reality |
| `awg` | `amneziawg` | 51821/udp | `NET_ADMIN`, `/dev/net/tun` | Userspace `amneziawg-go`. The only tunnel protocol in the package. No `SYS_MODULE`, no `/lib/modules`, no `sysctls` |
| `wstunnel` | `wstunnel` | 8080/tcp | none | Forwards to `awg.moav.public.dappnode:51821` through the existing `WSTUNNEL_RESTRICT` setting |
| `telemt` | `telemt` | 993/tcp | `NET_BIND_SERVICE` | Telegram MTProxy |
| `exporters` | 4 Python exporters | none | none | One container, ports 9102 (sing-box), 9103 (xray), 9587 (AmneziaWG), 9104 (telemt) |

**No `wg` service.** WireGuard is dropped from the DappNode package by decision (DECISIONS.md, section 8). MoaV's `wireguard` container and its exporter (9586) are not packaged.

Dropped from the package: `wireguard` and `wireguard-exporter` (by decision), `certbot`, `decoy`, `dns-router`, `dnstt`, `slipstream`, `masterdns`, `trusttunnel` (all domain mode), `docker-proxy`, `prometheus`, `grafana`, `grafana-proxy`, `node-exporter`, `cadvisor` (see D), `geoip-updater` and `tor-geoip-updater` (fold the download into the entrypoints), `client`. `psiphon-conduit` and `snowflake` move to their own packages (see E).

Port notes specific to DappNode:

- **51820/udp is taken** by DappNode's own WireGuard package (`DNP_WIREGUARD/docker-compose.yml`). With WireGuard dropped, the package no longer goes near it; AmneziaWG stays on 51821/udp.
- **80 and 443/tcp are taken** when the HTTPS portal is installed (`DNP_HTTPS/docker-compose.yml`). Reality on 443 is the stealth default, so this is a wizard decision with a fallback port.
- The wizard's `portMapping` target changes the host port, but **the container cannot see the result**. Bundles would advertise the wrong port. Follow the GnosisVPN package: keep host port equal to container port, and expose a matching `PORT_*` env for anyone who remaps.

### B.4 Setup wizard

Keep it short. Proposed fields:

1. Protocols to enable: one enum field each for Reality, XHTTP, Shadowsocks, Snell, AmneziaWG, wstunnel, Telegram MTProxy (`environment` targets on the relevant services).
2. `REALITY_TARGET` with the existing guidance about avoiding famous targets.
3. Public endpoint for client bundles: default "auto" from `_DAPPNODE_GLOBAL_HOSTNAME` (the node's `<hash>.dyndns.dappnode.io` name or its static IP), overridable.
4. Initial user count.
5. Advanced: Reality port, site analytics toggle.

**Do not ask for the admin password in the wizard.** `GET http://my.dappnode/env/<dnpName>` returns a package's environment to any caller on the internal network with no auth (`packages/dappmanager/src/api/routes/env.ts`). Generate the password on first boot, store it in the `state` volume, and show it to the owner through `POST http://my.dappnode/data-send?key=...&data=...`, which surfaces it in the package's page in the admin UI (`routes/dataSend.ts`, 700 characters per key, 20 keys). The same rule applies to Reality keys and the Clash API secret: generate in-container, never pass as env.

### B.5 Volumes and env

Named volumes: `state` (keys, users), `configs` (rendered service configs), `outputs` (user bundles), `logs`, `metrics`, `geoip`, `exporter_state`.

Manifest `backup`: `state` and `configs` on the `admin` service. A restore then preserves every issued user config.

Identity: replace the `api.ipify.org` lookup in `scripts/bootstrap.sh` with the injected `_DAPPNODE_GLOBAL_PUBLIC_IP` / `_DAPPNODE_GLOBAL_HOSTNAME`. Home IPs change, so bundles should carry the dyndns hostname or be regenerated on IP change. This is a decision (question 4).

---

## C. Depending on DappNode's WireGuard package

### C.1 How dependencies work

`dependencies` in the manifest are resolved by `dappGet` (`packages/installer/src/dappGet/`): it collects the dependency tree, picks one version per package that satisfies everyone, and installs missing ones. `optionalDependencies` are only honoured when the package is already installed (`fetch/DappGetFetcher.ts`). Once both packages run, they talk over `dncore_network` using the aliases from A.4. That is the whole mechanism; there is no service discovery or capability grant beyond shared DNS.

WireGuard is `wireguard.dnp.dappnode.eth`, `type: dncore`, an optional dependency of `core.dnp.dappnode.eth`. It is normally present but can be removed.

### C.2 What MoaV needs from WireGuard vs what DappNode's package offers

| MoaV needs | DappNode WG provides |
|---|---|
| A peer per MoaV user, added and revoked live | Peers are the `PEERS` env. Only DAPPMANAGER changes it, through the admin-only RPC `wireguardDeviceAdd` (`packages/dappmanager/src/calls/wireguard.ts`), and every change recreates the container, dropping all tunnels |
| Full-tunnel clients (`AllowedIPs 0.0.0.0/0`) | Generated client configs route only `172.33.0.0/16,10.20.0.0/24` with DNS set to DappNode's BIND (`wireguard/configure.sh`) |
| Per-peer traffic stats for the exporter | None exposed. The API (`api/src/index.ts`) only serves client configs |
| Its own subnet (`10.66.66.0/24`) and firewall rules | Fixed `10.24.0.0/24`, custom config explicitly rejected by the preflight |
| wstunnel upstream it controls | Reachable at `wireguard.wireguard.dappnode:51820`, but see below |

**The decisive point is trust, not mechanics.** A peer on DappNode's WireGuard is inside the node's admin network. It can reach `my.dappnode`, every package UI, DMS Grafana (anonymous Admin role, `grafana/grafana.ini`), and node RPC endpoints. Handing that to a MoaV end user would give a stranger the owner's internal network. So:

- **Not recommended and not practically feasible** as MoaV's user-facing WireGuard.
- Declaring it in `dependencies` buys nothing for that purpose.

### C.3 What is worth doing with it

1. **Admin access path.** The owner reaches `http://moav.dappnode` over DappNode's WireGuard, Tailscale, Wi-Fi or LAN. No public admin port. This is the standard DappNode pattern and needs no dependency entry.
2. **Bundling our own WG costs little.** The host already has the WireGuard kernel module because DNP_WIREGUARD requires it, and a non-core container only needs `NET_ADMIN` to create `wg0` in its own namespace. No `SYS_MODULE`, no `/lib/modules` mount. Precedent: `gnosisvpn-server` in `gnosisvpn-exit-node.public.dappnode.eth` runs its own WireGuard interface with `cap_add: NET_ADMIN` as a normal `service` package.
3. **Optional later feature:** a wstunnel instance restricted to `wireguard.wireguard.dappnode:51820`, giving the owner a TCP/WebSocket route into their own DappNode VPN when UDP is blocked. That is a genuine use of the existing package, for the owner only.

---

## D. Monitoring: own Grafana or DMS

### D.1 How DMS works [source]

`dms.dnp.dappnode.eth` runs Grafana, Prometheus, Loki, node-exporter, cAdvisor and a `manager` service. Every 30 s the manager (`DAppNodePackage-DMS/manager/src/monitoring/index.ts`):

1. Lists installed packages from `http://my.dappnode/public-packages`.
2. For new or updated ones, fetches `http://my.dappnode/package-manifest/<dnpName>`. DAPPMANAGER folds the release's `prometheus-targets.json` and `*grafana-dashboard.json` into that manifest at install (`packages/installer/src/dappnodeInstaller.ts`).
3. Writes the targets to `/prometheus_file_sd/<dnpName>.json`. Prometheus has a single job, `manager_sd`, scraping `file_sd` every 10 s (`prometheus/prometheus.yml`).
4. Imports each dashboard through the Grafana HTTP API into a folder named after the package. It will not overwrite a dashboard the user edited. On uninstall it removes targets and the folder.

So integration is two static files. No API calls from our side.

Target file format, including a custom path:

```json
[
  { "labels": { "job": "singbox-users", "package": "moav.dnp.dappnode.eth" },
    "targets": ["exporters.moav.dappnode:9102"] },
  { "labels": { "job": "snowflake-proxy", "__metrics_path__": "/internal/metrics" },
    "targets": ["proxy.moav-snowflake.dappnode:9998"] }
]
```

### D.2 Options

| | DMS integration (recommended) | Own Grafana + Prometheus in the package |
|---|---|---|
| RAM | Exporters only | Adds roughly 1 GB (MoaV caps them at 512m each) |
| Host and container metrics | Free from DMS's node-exporter and cAdvisor | Our own are forbidden (privileged, host mounts); we would scrape DMS's anyway |
| Operator experience | One Grafana at `dms.dappnode`, the DappNode norm | A second Grafana on another URL |
| Name collisions | None | Must rename `grafana` and `prometheus` (A.4) |
| Branding, alerts, recording rules, 90 d retention | Lost or reworked | Kept |
| Works without DMS installed | No | Yes |
| Maintenance | A generator script from upstream dashboards | A second copy of the whole stack |

Recommendation: DMS as the default and only option in the first release. The admin UI still shows basic live stats when DMS is absent. Do not make DMS a hard `dependencies` entry (it is heavy); mention it in `getting-started.md`.

### D.3 Changes MoaV's dashboards need for DMS

Found by reading the 12 dashboards in `configs/monitoring/grafana/provisioning/dashboards/`:

1. **Datasource UID.** Every panel hardcodes `{"type":"prometheus","uid":"prometheus"}`. DMS's datasource has no fixed UID in `grafana/datasource.yml`; DAPPMANAGER's own dashboard references it as `PBFA97CFB590B2093` and DMS's dashboards use the name `"Prometheus"`. Rewrite at build time. **[inferred]** confirm the UID on a live DMS.
2. **Dashboard UID prefix.** DMS forces the UID to start with the package short name (`manager/src/grafana/uid.ts`). `moav-overview` survives under `moav.dnp.dappnode.eth`. Under `moav.public.dappnode.eth` the short name is `moav.public` and every UID is rewritten. No dashboard-to-dashboard links exist today, so nothing breaks, but it is a reason to care about the registry choice.
3. **Job labels.** `research.json` and `snowflake.json` filter on `job`. Set `labels.job` per target as in the example above to keep the names.
4. **Recording rules.** `conduit.json` uses `conduit_bytes_downloaded_lifetime` and `conduit_bytes_uploaded_lifetime`, produced by `conduit_lifetime.rules.yml`. DMS loads no rule files. Move the accumulation into an exporter, the way `exporters/snowflake/main.py` already does for Snowflake.
5. **Container name regex.** `containers.json` (20 queries) and `overview.json` (4) match `name=~"moav-.+"`. On DappNode the names are `DAppNodePackage-<service>.moav.dnp.dappnode.eth`. Either rewrite the regex or drop `containers.json` and `system.json`, since DMS ships its own host and Docker dashboards.
6. **Scrape settings.** One global 10 s interval instead of MoaV's 30 s, no per-job `scrape_timeout`, retention is the owner's DMS setting (15 d default) instead of 90 d / 2 GB.

Also note: exporter endpoints sit on the shared network, so any other package can read MoaV's per-user metrics. That is the same exposure every DappNode package has, but MoaV's metrics are more sensitive than a node's block height. Worth a line in the docs, and a reason to keep `ENABLE_SITE_ANALYTICS` off.

---

## E. moav-snowflake

### E.1 What exists

`snowflake.public.dappnode.eth` v0.1.0 (`dappnode/DAppNodePackage-Snowflake`, author "lanski", last commit 2026-03-20):

- One service wrapping the upstream image at the `latest` tag.
- Bridge networking with `-ephemeral-ports-range 30000:30999` and `30000-30999/udp` mapped one to one.
- One setting: `EXTRA_OPTS`. No wizard, no metrics, no dashboard, no bandwidth cap. The README admits the proxy may be classed as restricted NAT.

### E.2 What MoaV adds

From `dockerfiles/Dockerfile.snowflake`, `scripts/snowflake-entrypoint.sh`, `exporters/snowflake/main.py`, `snowflake.json`:

- Pinned version (2.15.2) with prebuilt-or-source build.
- Bandwidth cap (`tc` TBF) and capacity setting.
- Native metrics on `:9998/internal/metrics` with Tor geoip for per-country counts.
- A cumulative exporter (`:9105`) that keeps lifetime totals across restarts.
- A 14-panel dashboard.

### E.3 Scope

```
moav-snowflake.public.dappnode.eth
  services:
    proxy     snowflake proxy, cap_add NET_ADMIN (only for the tc cap), UDP range mapped 1:1
    exporter  cumulative exporter, reads the shared log volume
  volumes:  logs, exporter_state, geoip
  files:    setup-wizard.yml (bandwidth Mbps, max clients),
            prometheus-targets.json (2 targets), snowflake-grafana-dashboard.json,
            getting-started.md, avatar.png
```

Work items:

1. Host networking is not available, so use DappNode's ephemeral-port approach. Pick a smaller range than 1000 ports. **[inferred]** a 1000-port mapping creates 1000 UPnP forwards on renewal (`getPortsToOpen.ts` iterates every mapped port) and a proxy process per port; measure this on a real node before choosing the size. **Corrected by RESEARCH-ANSWERS.md Q7:** DAPPMANAGER reduces a compose range to its first port at install, so their package most likely publishes one port. Ours lists 64 ports individually.
2. Fold the Tor geoip download into the entrypoint (no one-shot container).
3. Apply the six dashboard changes from D.3 (only items 1 to 3 apply here).
4. `requirements.notInstalledPackages: ["snowflake.public.dappnode.eth"]`, or a non-overlapping UDP range, so the two cannot fight over ports.
5. Version bumps: DappNode's `bump-upstream` action tracks GitHub repos; Snowflake lives on Tor's GitLab, which is probably why their package uses `latest`. We bump from MoaV's own `SNOWFLAKE_VERSION`.

Effort: small. Roughly 2 to 4 working days including testing on a real node. It is the right first package because it exercises SDK build, IPFS, DMS integration, signing and publishing with almost no MoaV refactoring.

"Replace DappNode's" is not something we can do unilaterally: a different ENS name is a different package. The paths are (a) publish ours alongside and ask DappNode to feature or deprecate theirs, or (b) upstream our additions as PRs to `dappnode/DAppNodePackage-Snowflake`. This is question 9.

### E.4 Side observation, please verify

In MoaV today Snowflake runs with `network_mode: host` and `NET_ADMIN`, and the entrypoint applies `tc qdisc add dev <default iface> root tbf rate ${SNOWFLAKE_BANDWIDTH}Mbit`. In the host namespace that looks like it shapes **all** egress on the server's main interface, not just Snowflake's (`.env.example` sets 5 Mbps). I have not confirmed this on a running server; `tc qdisc show dev eth0` on one would settle it. In bridge mode on DappNode the same command only touches the container's own `eth0`, which is the intended scope.

---

## F. Networking, permissions and security review

### F.1 Permission fit

| Need | Allowed for a `service` package | Verdict |
|---|---|---|
| `cap_add: NET_ADMIN` (wg, awg, snowflake tc) | Yes. Listed to the user at install as "Privileged system capability NET_ADMIN" (`packages/dockerCompose/src/specialPermissions.ts`) | Fits. Precedents: GnosisVPN exit node, Tailscale |
| `/dev/net/tun` device (awg) | Yes (`devices` is allowed; Tailscale does it) | Fits |
| `SYS_MODULE` + `/lib/modules` | Bind mount rejected | Not needed; host already has the module |
| `sysctls` (`ip_forward`, `src_valid_mark`) | Key not allowed | **[inferred]** `ip_forward` is inherited as 1 (the GnosisVPN entrypoint documents and checks this); `src_valid_mark` is a client-side need. Test |
| Docker socket | Rejected | Control-plane rework (B.2) |
| `network_mode: host` | Rejected | Bridge mode with a mapped UDP range |
| `privileged` cAdvisor, host-mount node-exporter | Rejected | Use DMS |
| `read_only`, `tmpfs`, `mem_limit`, `cpus`, `init` | Keys not allowed | Hardening regression; limits via `deploy.resources.limits` |
| `cap_drop: ALL`, `no-new-privileges` | Allowed | Keep |

Nothing MoaV needs in domainless mode requires core status. The integration is clean in the sense that it asks for one capability the platform already grants to comparable packages.

### F.2 Security issues to resolve before shipping

1. **Proxy users can reach private networks. Critical.** `configs/sing-box/config.json.template` routes `ip_is_private: true` to `direct`. `configs/xray/config.json.template` has no private-range rule. The WG and AWG entrypoints accept all forwarding. Only TrustTunnel blocks private destinations. On a VPS this exposes a Docker bridge. On a DappNode, user traffic exits from a container on `dncore_network` behind the owner's home router, so a proxy user could reach:
   - the owner's LAN (router admin page, NAS, cameras),
   - `my.dappnode` and every package UI,
   - `http://api.wireguard.dappnode/dappnode_admin`, which returns the owner's admin VPN credentials with no authentication (`DNP_WIREGUARD/api/src/index.ts`; the README states it relies on the internal network trust model).

   Required: reject RFC 1918, CGNAT `100.64.0.0/10`, link-local, loopback, ULA, plus `172.33.0.0/16` and `10.20.0.0/24`, in sing-box routing, xray routing, and as `iptables FORWARD` drops in the wg and awg containers (on DappNode only `awg` is packaged). Make it default-on for the DappNode build and add a test.
2. **Flat shared network.** MoaV's `moav_mgmt` isolation and service-private APIs disappear. The sing-box Clash API, xray API, telemt API (9091) and exporters become reachable by every package and every VPN-connected admin device. Bind what can be bound to localhost, keep secrets on the rest.
3. **Environment variables are readable** by any package through `/env/<dnpName>` (B.4). No secrets in env.
4. **UPnP opens whatever is host-mapped.** Never map the admin UI. Use `upnpDisable` for anything that must stay LAN-only.
5. **Residential exit liability.** With Reality, WireGuard and the rest, user traffic leaves from the owner's home IP. Abuse complaints, ISP terms and local law land on that person. Snowflake and Conduit do not have this property (traffic exits through Tor and Psiphon). Needs a `disclaimer.md`, conservative defaults (few users, owner-issued configs only), and probably "donation relays first" positioning for home nodes.
6. **CGNAT.** Many home connections have no inbound reachability. Server protocols will silently not work; `_DAPPNODE_GLOBAL_UPNP_AVAILABLE` and the port-status check can drive a warning. Snowflake and Conduit still work.
7. **Unsigned-package warning** until our key is trusted (A.5).

---

## G. Risks, phased plan, questions

### G.1 Risks and unknowns

| # | Risk or unknown | How to close it |
|---|---|---|
| 1 | Size of the control-plane rework in MoaV (bootstrap, `user-add.sh`, `reload-proxy.sh`, `scripts/lib/keys.sh`, `admin/main.py` all assume Docker and host paths) | Spike in phase 0; this is the main cost driver |
| 2 | No DappNode test node available to us | Question 1. Options: Shayan's node, or a throwaway VPS with the DappNode installer |
| 3 | Bare service-name DNS collisions | Verify on a node; avoid by naming regardless |
| 4 | Kernel WireGuard and `ip_forward` in a non-core container | GnosisVPN precedent says yes; verify |
| 5 | DMS datasource UID, UID prefix behaviour under `.public` | Verify on a node with DMS |
| 6 | UDP port range cost (UPnP entries, proxy processes) | Measure in phase 1 |
| 7 | arm64 builds for every component (telemt, slipstream prebuilts, amneziawg-go) | Check in CI; many DappNodes are amd64 mini PCs, some are ARM |
| 8 | Dynamic home IP breaks issued bundles | Dyndns hostname in bundles, or regenerate on change |
| 9 | 443 and 51820 already used on many nodes | Defaults and wizard text |
| 10 | 10 KB compose cap | About 8 lean services fits; keep comments out of the compose |
| 11 | DappNode team's appetite for a proxy/exit package in their store | Ask early (question 10) |

### G.2 Phased plan

**Phase 0: MoaV prerequisites (in the MoaV repo, normal PR flow).**
- 0a. Private-range egress blocking (F.2 item 1), default-on switch. Valuable for every MoaV deployment, not only DappNode.
- 0b. "No Docker" runtime mode: configurable paths instead of `./configs` etc., file-triggered reload in each entrypoint, probe-based status in the admin, configurable peer hostnames.
- 0c. Conduit lifetime counters in an exporter instead of recording rules.

**Phase 1: `moav-snowflake` package.** Section E. Proves build, validation, install, DMS, publishing and signing end to end.

**Phase 2: `moav` domainless MVP.** `admin` + `singbox` (Reality, Shadowsocks, Snell) + `xray` (XHTTP) + `exporters`, DMS dashboards, wizard, disclaimer, backup. No capabilities beyond `NET_BIND_SERVICE` at this stage, which makes the first review easy.

**Phase 3: AmneziaWG, wstunnel and Telegram.** `awg`, `wstunnel` (forwarding to `awg`), `telemt`. Adds `NET_ADMIN` and the tun device. No `wg` service. Also `moav-conduit` as a separate small package, and `notifications.yaml`.

**Phase 4: publish.** Registry choice, signing key trust, store listing, docs page on moav.sh.

**Phase 5: domain mode (separate design).** Options to evaluate then: user-supplied domain with ACME (port 80 conflicts with the HTTPS portal, so likely DNS-01); VLESS over WebSocket fronted by DappNode's HTTPS portal on the node's `dyndns.dappnode.io` subdomain via `exposable` (free valid certificate on 443, but one shared suffix that a censor can block in a single rule); DNS tunnels need host 53/udp and NS delegation.

### G.3 Questions for Shayan

1. Do you have a DappNode we can test on, with the MCP API key enabled? If not, is a throwaway VPS running the DappNode installer acceptable for the dev loop?
2. Who is the target operator: diaspora home users running a node for family, or anyone in the DappNode community donating capacity? This decides defaults for user counts and how hard we lean on the disclaimer.
3. Are you comfortable with home IPs acting as proxy exits (F.2 item 5), or should the first public release be donation relays only (Snowflake, Conduit), with the full MoaV package as an explicit opt-in?
4. Client bundles: node's dyndns hostname, raw IP, or both?
5. Is the Phase 0 refactor acceptable inside MoaV core, or would you rather keep MoaV untouched and carry a patch layer in the package repo? I recommend upstream.
6. Monitoring: agree on DMS-only for the first release, dropping branding, 90-day retention and the `containers` / `system` dashboards on DappNode?
7. Reality default port on DappNode: 443 with a documented fallback, or a non-443 default to avoid the HTTPS portal clash?
8. Repos and ownership: under `MotherofallVPNs` (for example `DAppNodePackage-moav`, `DAppNodePackage-moav-snowflake`) or under `ibeezhan` first? Which Ethereum address signs and publishes?
9. Snowflake: publish our own package, or upstream our improvements to DappNode's repo?
10. Should I draft the outreach to the DappNode team now, so questions below run in parallel with Phase 0?

### G.4 Questions for the DappNode team

**Status:** questions 1, 3, 4, 5, 7, 8 and 10 are answered in [RESEARCH-ANSWERS.md](RESEARCH-ANSWERS.md). Question 9 is decided (replace, not PRs). What still goes to DappNode is in [internal/DAPPNODE-OUTREACH.md](internal/DAPPNODE-OUTREACH.md): registry and signing key, store policy, retiring their Snowflake package, and the private heads-up in question 6. The original list is kept below for the record.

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

---

## Appendix: sources read

Local clones under `/Volumes/Beezhan/data/workspaces/dappnode-research/` (shallow, read-only):

| Repo | Commit | Date |
|---|---|---|
| `dappnode/dappnode-agent-skills` (`skills/create-dappnode-package/SKILL.md` + templates) | 66b716e | 2026-06-30 |
| `dappnode/DNP_DAPPMANAGER` | c1876d9 | 2026-11-13 |
| `dappnode/DAppNodePackage-DMS` | 7629383 | 2026-11-09 |
| `dappnode/DNP_WIREGUARD` | 890a2b8 | 2026-11-12 |
| `dappnode/DAppNodePackage-Snowflake` | d09ae7a | 2026-03-20 |
| `dappnode/DAppNodePackage-tailscale` | 178131e | 2026-11-16 |
| `dappnode/DappNodePackage-GnosisVPNExitNode` | 959da14 | 2026-10-08 |
| `dappnode/DNP_HTTPS` 03a39fb, `DNP_VPN` 66ff909, `DAppNodeSDK` 9b7d87e, `DNP_CORE` manifest (v0.3.28, via API) | as listed | 2026-11 |
| `MotherofallVPNs/MoaV` (v2.4.0) | 6cfe730 | 2026-10-29 |

Reference packages to copy patterns from:

- **GnosisVPN exit node** (`gnosisvpn-exit-node.public.dappnode.eth`): closest match. Public registry, multi-service, own WireGuard with `NET_ADMIN`, resolves a sibling service by full alias at boot, wizard with secrets and file upload, `backup`, `deploy` limits.
- **Tailscale** (`tailscale.dnp.dappnode.eth`): `net_admin` + `/dev/net/tun`, a hardened sidecar (`cap_drop: ALL`, `no-new-privileges`), upstream version pinning with the bump action.
- **Snowflake** (`snowflake.public.dappnode.eth`): the UDP range pattern and the publish workflow.
- **DMS** (`dms.dnp.dappnode.eth`): the target of our dashboards and scrape targets.
