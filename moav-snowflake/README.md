# moav-snowflake

DappNode package `moav-snowflake.public.dappnode.eth`: a Tor Snowflake proxy with a client limit, a Snowflake-only upload cap, and DMS monitoring with lifetime totals. Phase 1 of [the roadmap](../docs/ROADMAP.md). It replaces DappNode's `snowflake.public.dappnode.eth`.

**State: running on the test node (0.1.0). Relaying real Snowflake clients, and its metrics are queryable in DMS. See [Checked on the test node](#checked-on-the-test-node).**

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
    ├── dev-install.sh                 build and install on a node, no IPFS
    ├── dev-release.py                 builds the install request for it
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

Do not run `dappnodesdk build` in the dev loop; it uploads to IPFS. Install on a node with the same script as the `moav` package:

```bash
rsync -a --delete moav-snowflake/ root@<node>:/root/moav-snowflake-build/
ssh root@<node> /root/moav-snowflake-build/scripts/dev-install.sh
```

`dev-release.py` here differs from the core package's in one thing: this package has no disclaimer (it relays into Tor and is not an exit), so a missing `disclaimer.md` is allowed. The request is about 38 kB and goes to `/rpc`; the `/mcp` fallback is kept for a larger one. DMS reads the scrape targets only when the package version changes, so bump `version` in the manifest and the two image tags in the compose after touching `prometheus-targets.json`.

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

## Checked on the test node

Milestone 5. Installed with `scripts/dev-install.sh` on the DappNode test node, next to the running `moav` core package and DMS 2.0.3, which were left alone. Package version 0.1.0, no changes to the package were needed after the scaffold.

- [x] DAPPMANAGER accepted the manifest, compose and wizard, and DMS received the dashboard (`moav-snowflake.public-overview`) and both scrape targets through `/package-manifest`.
- [x] **The limiter installs inside the container.** With only `NET_ADMIN`, `SETUID` and `SETGID` added, the supervisor set up the 5 Mbit/s CAKE limit on uid 60999 and the proxy started as that user. Both containers have 0 restarts.
- [x] **Registered and served real clients.** The proxy reported `NAT type: open`, polled the Tor broker and, in the first ten minutes, completed connections from four countries (CN, DE, IR, KE). Its summary log lines show completed connections and traffic relayed in both directions.
- [x] 64 UDP ports (28000 to 28063) are published, one binding each. `deploy.resources.limits` is applied (256 MB, 0.5 CPU for the proxy).
- [x] No bind mounts and no host node-exporter: both services use named volumes only.
- [x] Both DMS targets are `up` at the Prometheus on `172.33.0.13`.
- [x] The seven series the dashboard queries all exist in DMS: `moav_snowflake_relayed_bytes_total`, `moav_snowflake_completed_connections_total`, `moav_snowflake_relayed_bytes_window`, `tor_snowflake_proxy_connections_total` (by country), `tor_snowflake_proxy_connection_timeouts_total`, `tor_snowflake_proxy_traffic_inbound_bytes_total`, `tor_snowflake_proxy_traffic_outbound_bytes_total`.
- [x] The counters move: across 100 seconds `moav_snowflake_relayed_bytes_total` went from 82000 to 91000 while the proxy log reported relayed traffic.

Two things the metrics showed:

- The proxy's own `tor_snowflake_proxy_traffic_*_bytes_total` counts in kilobytes, whatever its name says. The MoaV exporter's `moav_snowflake_relayed_bytes_total` is in bytes (it is the kilobyte figure from the log times 1000, so it has that resolution).
- The Grafana dashboard itself was not opened on the node: Grafana asks for a login and no credentials were used. What was checked is that DAPPMANAGER holds the dashboard in the manifest DMS reads, and that every series in its queries returns data.

Still open:

- [ ] `notInstalledPackages` blocking the install while DappNode's own Snowflake is present. The field is in the manifest and passes DappNode's schema, but the node had no stock Snowflake package to test against, and installing one was out of scope.
- [ ] UDP ports in use per connected client, and the duration of a NAT renewal pass with 64 ports. The node has a public address, so NAT was `open` and neither came up. Needs a home router.
- [x] An amd64 build runs (the node is x86_64). The arm64 build has only been made locally.
- [ ] Behaviour with many clients connected at once, to see the 256 MB limit under load. At most a few were connected together in this run.

## Open points

Marked `TODO(Shayan)` because they need a decision, not more code.

- **TODO(Shayan): default upload limit.** Set to 5 Mbit/s, MoaV's own default. The roadmap fixes the capacity default (20) but not this one, and it depends on the target operator (DECISIONS, still open, Q2).
- **TODO(Shayan): author contact.** The manifest's `author` has no email address. DappNode's format is `Name <email> (github url)`.
- **TODO(Shayan): licence.** The manifest says `MIT`, matching MoaV. This repo has no LICENSE file yet.
- **TODO(Shayan): minimum DappNode version.** Set to `0.3.28`, the core version the source research was done against. Lower it once an older core is known to work.
- **Registry.** `public.dappnode.eth` is proposed and waiting on DappNode (DECISIONS, section 9). A change to `dnp.dappnode.eth` shortens every alias in `prometheus-targets.json` and the dashboard uid.
