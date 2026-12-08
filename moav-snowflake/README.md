# moav-snowflake

DappNode package `moav-snowflake.public.dappnode.eth`: a Tor Snowflake proxy with a client limit, a Snowflake-only upload cap, and DMS monitoring with lifetime totals. Phase 1 of [the roadmap](../docs/ROADMAP.md). It replaces DappNode's `snowflake.public.dappnode.eth`.

**State: scaffold. Built and run locally with Docker. Not yet installed on a DappNode.**

## Layout

```
moav-snowflake/
├── dappnode_package.json              manifest
├── docker-compose.yml                 two services, 64 UDP ports listed one by one
├── setup-wizard.json                  maximum clients, upload limit
├── getting-started.md                 shown to the operator after install
├── avatar.png                         MoaV logo, 300 x 300
├── prometheus-targets.json            two scrape targets for DMS
├── snowflake-grafana-dashboard.json   generated, do not edit by hand
├── proxy/
│   ├── Dockerfile
│   ├── dappnode-entrypoint.sh         clamps capacity, then runs MoaV's entrypoint
│   └── proxy-shim.sh                  adds -ephemeral-ports-range
├── exporter/
│   └── Dockerfile
└── scripts/
    ├── validate.py                    offline checks
    └── gen-dms-dashboard.py           derives the dashboard from MoaV's
```

The release files sit in the package root because DappNode only looks there. DAPPMANAGER and the SDK match files by name in that one directory and silently leave out anything in a subfolder, so there is no `grafana/` or `docs/` directory.

## Services

| Service | Alias | What it runs |
|---|---|---|
| `snowflake-proxy` (main) | `snowflake-proxy.moav-snowflake.public.dappnode` | Tor's `snowflake-proxy` under MoaV's supervisor. Native metrics on `:9998/internal/metrics`. |
| `snowflake-exporter` | `snowflake-exporter.moav-snowflake.public.dappnode` | MoaV's cumulative exporter on `:9105/metrics`. Reads the shared `logs` volume, keeps lifetime totals on `exporter_state`. |

The brief sketched the service keys as `proxy` and `exporter`. Bare service names resolve across every package on a node (RESEARCH-ANSWERS Q4), so they are named distinctly here.

Capabilities on `snowflake-proxy`: `NET_ADMIN` for the upload limiter, `SETUID` and `SETGID` so the supervisor can drop the proxy to uid 60999. Everything else is dropped. No `/dev/net/tun`. The exporter has no capabilities and runs as `nobody`.

## What is reused from MoaV, and what is added

Nothing from MoaV is copied into this repo. The Dockerfiles fetch three files from MoaV at the release in `dappnode_package.json`, each checked against a SHA-256:

- `scripts/snowflake-entrypoint.sh`: supervisor (limiter, privilege drop, log tee)
- `scripts/snowflake-shaper.sh`: the Snowflake-only limiter
- `exporters/snowflake/main.py`: the cumulative exporter

The dashboard is derived from MoaV's `snowflake.json` by `scripts/gen-dms-dashboard.py`. Only the datasource uid and the dashboard uid change.

Added for DappNode:

- **Port block.** MoaV uses host networking, which DappNode rejects. `proxy-shim.sh` passes `-ephemeral-ports-range 28000:28063`, and the compose publishes those 64 ports one by one.
- **Capacity clamp.** `dappnode-entrypoint.sh` holds the client limit at half the port block (32).
- **Geoip from the image.** The official proxy image already carries Tor's geoip files, so they are copied from it at build time. The brief planned a download at start; this needs no network at start and is pinned by the same digest. They refresh with each Snowflake bump.

## Pins

| What | Pinned by | Where |
|---|---|---|
| `thetorproject/snowflake-proxy` v2.15.4 | tag + manifest-list digest | `docker-compose.yml` build arg, `proxy/Dockerfile` |
| MoaV v2.5.2 files | release tag + SHA-256 per file | `dappnode_package.json` `upstream`, both Dockerfiles |
| `alpine:3.24`, `python:3.11-alpine` | digest | Dockerfiles |
| MoaV dashboard | SHA-256 | `scripts/gen-dms-dashboard.py` |

Snowflake is not in the manifest's `upstream` list. That list takes GitHub repos and Snowflake lives on Tor's GitLab, so its version follows MoaV's `SNOWFLAKE_VERSION`.

### Bumping

1. MoaV: change `upstream[0].version` in the manifest and `MOAV_VERSION` in the compose and both Dockerfiles. Update the three `--checksum` values and `SOURCE_SHA256`, then run `scripts/gen-dms-dashboard.py`.
2. Snowflake: change `SNOWFLAKE_VERSION` (tag and digest) in the compose and `proxy/Dockerfile`. Get the digest with `docker buildx imagetools inspect thetorproject/snowflake-proxy:<tag>`.
3. Run `scripts/validate.py`. It fails if the versions disagree.

## Develop

```bash
scripts/validate.py                    # needs PyYAML
scripts/gen-dms-dashboard.py --check   # the committed dashboard matches MoaV

docker compose build                   # Docker 24+ (BuildKit 0.12) for ADD --checksum
docker compose up -d
docker compose logs -f
```

Running it joins the real Snowflake network: the proxy registers with Tor's broker and may relay traffic.

On Docker Desktop the upload limiter cannot be installed (its kernel has no `ifb` module), and the proxy refuses to start with a limit set. That is MoaV's fail-closed behaviour. Set `SNOWFLAKE_BANDWIDTH` to `"0"` in an override file to run it there.

Do not run `dappnodesdk build` in the dev loop; it uploads to IPFS. Install on the test node with DappNode's MCP tools (`dappnode_validate_package`, `dappnode_install_dev_package`).

## Checked so far

Locally, on Docker 29 (arm64):

- `scripts/validate.py` passes, and so do DappNode's own published validators (`@dappnode/schemas` 0.1.21: manifest schema, setup-wizard schema, compose rules).
- Both images build from the pinned inputs.
- The proxy starts as uid 60999 with `-ephemeral-ports-range 28000:28063` and loads both geoip files.
- 64 UDP ports are published, and the `deploy` limits show in `docker inspect` (256 MB, 0.5 CPU).
- A capacity of 50 is clamped to 32.
- The exporter reads the shared log as `nobody`, counts a summary line and writes its state file.
- `docker compose stop` ends the proxy cleanly in under two seconds.
- With a limit set and no `ifb` module, the proxy fails closed as described above.

## To check on the test node

From the roadmap, plus what the scaffold raised:

- [ ] DAPPMANAGER's own validation accepts the manifest, compose and wizard.
- [ ] `notInstalledPackages` blocks the install while DappNode's Snowflake is present.
- [ ] **The limiter installs inside the container.** It needs the host's `ifb`, `cls_fw`, `act_mirred` and nftables modules, loaded on demand from a container that has only `NET_ADMIN`. If it does not, the default limit of 5 leaves the proxy in a restart loop.
- [ ] `NAT type: unrestricted` with the 64 ports forwarded.
- [ ] UDP ports in use per connected client.
- [ ] Duration of one NAT renewal pass with 64 ports, and whether a typical router accepts 64 UPnP entries.
- [ ] `deploy.resources.limits` shows up in `docker inspect`.
- [ ] DappNode's own package really publishes one port.
- [ ] DMS imports the dashboard as `moav-snowflake-public-overview`, and both targets are up.
- [ ] An amd64 build.

## Open points

Marked `TODO(Shayan)` because they need a decision, not more code.

- **TODO(Shayan): default upload limit.** Set to 5 Mbit/s, MoaV's own default. The roadmap fixes the capacity default (20) but not this one, and it depends on the target operator (DECISIONS, still open, Q2).
- **TODO(Shayan): author contact.** The manifest's `author` has no email address. DappNode's format is `Name <email> (github url)`.
- **TODO(Shayan): licence.** The manifest says `MIT`, matching MoaV. This repo has no LICENSE file yet.
- **TODO(Shayan): minimum DappNode version.** Set to `0.3.28`, the core version the source research was done against. Lower it once an older core is known to work.
- **Registry.** `public.dappnode.eth` is proposed and waiting on DappNode (DECISIONS, section 9). A change to `dnp.dappnode.eth` shortens every alias in `prometheus-targets.json` and the dashboard uid.
