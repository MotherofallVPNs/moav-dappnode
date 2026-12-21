# Install and set up

How the `moav` package gets onto a DappNode today, and what its settings mean.

> **This page covers the development install.** The packages are published to the public DappNode registry, so the normal way to install `moav` is from the **DAppStore → Public tab** ([repo README](../README.md#from-the-dappstore)); published versions and hashes are in [RELEASES.md](RELEASES.md). The development install below needs root on the node and builds the images there — it is the path for working on the package from a checkout. Either way the package sets itself up: keys, first users, configs and an admin password, with nothing written by hand ([ARCHITECTURE.md, "Control plane status"](ARCHITECTURE.md#control-plane-status)).

## What you need

| | |
|---|---|
| DappNode | The manifest asks for 0.3.28 or later (`minimumDappnodeVersion`). That is the version the research was done against; it has not been tested as a lower bound |
| DAPPMANAGER | 0.2.128 or later for the development install (`packageInstallDev`) |
| Architecture | amd64 or arm64. Both are built and run: the test node is amd64, and all eleven images were built and started natively on arm64 (Apple M2, 2026-12-10), `moav-awg` included |
| Network | A public IP address. Behind carrier-grade NAT nobody can connect |
| Free ports | 4443/tcp, 8388/tcp and udp, 8389/tcp, 2096/tcp, 993/tcp, 8080/tcp, 51821/udp |
| Host | `/dev/net/tun`, for the `moav-awg` service |
| Access | Root over SSH. On the node: `docker` with compose and buildx, `curl`, `python3` |
| DMS | Optional. Without it the package runs the same and has no dashboards |

The package was installed and checked on one test node: DappNode core with DAPPMANAGER 0.2.128 and DMS 2.0.3, Docker 29, amd64, a public IP address and no UPnP.

**Reality is on 4443, not 443.** DappNode's HTTPS package holds 443, so the default is 4443, which that package does not use. 443 blends in best with ordinary HTTPS; the port can change in a later release, once the control plane can carry it into client configs. Nothing in this package listens on 443.

## Install on a node

Check the package first, on your own machine:

```bash
python3 -I moav/scripts/validate.py           # needs PyYAML
moav/scripts/gen-dms-dashboards.py --check   # the committed dashboards match MoaV
```

Then copy the repo to the node and run the shared install script there, as root, naming the package (`moav`, `moav-snowflake` or `moav-conduit`):

```bash
rsync -a --delete moav-dappnode/ root@<node>:/root/moav-dappnode/
ssh root@<node> /root/moav-dappnode/scripts/dev-install.sh moav
```

The script also places the package's avatar where DAPPMANAGER looks for a locally stored one, so a development install shows its icon in the UI like a release would.

Nothing is uploaded to IPFS and nothing is published. What `dev-install.sh` does:

1. Builds the seven images on the node with `docker compose build`, so they are native.
2. Saves all seven into one tarball. DAPPMANAGER refuses a tarball with a tag missing or a tag it does not expect.
3. Uploads the tarball to DAPPMANAGER (`POST /upload`).
4. Asks DAPPMANAGER to install it (`packageInstallDev`), with the manifest, the compose file and the setup wizard. `dev-release.py` first folds the release files into the manifest: the disclaimer, `getting-started.md`, the scrape targets and the dashboards. Without that step the package installs and DMS never hears of it.
5. Prints the package's containers.

**Large installs go through `/mcp`, not `/rpc`.** DAPPMANAGER's `/rpc` endpoint takes a request of 100 kB at most. The manifest carries the four dashboards, and with them the request is about 138 kB. So the script now sends the install to DAPPMANAGER's `/mcp` endpoint, which takes about 1.6 MB and runs the same install as the MCP tool `dappnode_install_dev_package`. It picks the endpoint by size: a request that fits still goes to `/rpc`.

What that means on the node:

- DAPPMANAGER offers that tool only while "mutating MCP tools" are allowed, a switch that is off by default. If it is off, the script turns it on for the one call and off again, also when the call fails. If it cannot turn it off again it says so, and you turn it off in the DappNode UI.
- While the switch is on, anything that holds the node's MCP API key could use those tools. The test node has no such key. On a node that has one, turn the switch on yourself before running the script, or accept that window.
- Every call needs an admin session. The script makes one from a secret that root on the node can read. It is kept in memory, is not written to disk, and expires after 15 minutes.

What the development install does not do: it does not show the disclaimer, and it does not check a signature. Read [moav/disclaimer.md](../moav/disclaimer.md) yourself. It says that your home connection becomes the exit for the people you give access to.

## After the install

About a minute after the install, with nothing done by hand:

- The package is listed under "My custom packages", with seven containers, all running.
- On the package's page in the DappNode admin UI there are values from the package: **`admin-url`**, **`admin-password`** (shown once, on the first start; copy it) and, after a minute, **`reachability`**. `moav-admin` made them and handed them over through DAPPMANAGER's `data-send`.
- `http://moav.public.dappnode:8443` is the admin page. Every request needs that password; the browser asks for a user name as well, and any name will do. The page answers inside DappNode's network only: `moav-admin` publishes no port.
- `moav-singbox`, `moav-xray`, `moav-telemt`, `moav-wstunnel` and `moav-awg` are listening on the ports below. They idled until `moav-admin` had rendered their configs, a few seconds into the start.
- The admin page lists the users (`INITIAL_USERS` of them, named `user01`, `user02`, and so on) and gives each one's bundle: the `moav://` link and QR code, one link or file per protocol, the Telegram proxy link, and a client guide. Bundles are made when the page is opened and kept nowhere. The page also creates, revokes and regenerates users ([CONNECTING.md](CONNECTING.md#how-a-user-gets-a-config)). `INITIAL_USERS` is read at every start and can be raised later: the missing `user0N` are created, and a lower value removes nobody.
- If DMS is installed, four dashboards appear in Grafana within about a minute ([MONITORING.md](MONITORING.md)).
- The text DappNode shows the owner is [moav/getting-started.md](../moav/getting-started.md).

**Change the password.** Admin page, **Settings**. The package makes the new one and replaces `admin-password` on the package page.

**Lost password.** Delete `admin/password.hash` from the `state` volume (the package's File Manager tab), and restart the package: it makes a new password and sends it to the package page. While the file is gone the admin page refuses every request.

**What the first start does.** [docs/DESIGN-control-plane.md](DESIGN-control-plane.md), section 3.1, is the description; in short: `moav-admin` makes the server's keys under `state/server/` (only if they are not there, so a restored backup is the same server), creates the users, renders each enabled protocol's config into `configs/` and writes `configs/.generation` last. A change to a setting restarts `moav-admin`, which renders again; the protocol containers notice the new generation within five seconds and start again on their new config (`moav-awg` takes a new peer without a restart).

### Ports

| Port | Protocol | Service |
|---|---|---|
| 4443/tcp | Reality | `moav-singbox` |
| 8388/tcp and 8388/udp | Shadowsocks-2022 | `moav-singbox` |
| 8389/tcp | Snell | `moav-singbox` |
| 2096/tcp | XHTTP | `moav-xray` |
| 993/tcp | Telegram MTProxy | `moav-telemt` |
| 8080/tcp | AmneziaWG over wstunnel | `moav-wstunnel` |
| 51821/udp | AmneziaWG | `moav-awg` |

DappNode forwards published ports through UPnP when the router supports it (the global `UPNP_AVAILABLE`); otherwise forward them to the node by hand. The test node is a server with a public address and no router, so a real UPnP forward has not been seen working.

The admin page checks them: **Status**, "Reachable from outside?" connects to each port on the node's public address from inside the package and says per port whether it is reachable or has to be forwarded. It adds a CGNAT note when the public address is in `100.64.0.0/10` or no port answers, and says it cannot test when DappNode reports that the router does not loop traffic back (`NO_NAT_LOOPBACK`). A UDP port cannot be confirmed by a probe; it counts as reachable when nothing refuses it. A one-line summary goes to the package page as `reachability`.

**Do not change the host ports in the package's Network tab.** A package cannot learn a remapped port, and the client configs would point at the wrong one.

## Settings

`setup-wizard.json` defines ten fields. DappNode shows them under the package's **Config** tab, and saving restarts `moav-admin`, which reads them and renders again.

| Field | Variable | Default | Accepts | Meaning |
|---|---|---|---|---|
| Reality | `ENABLE_REALITY` | `true` | `true`, `false` | Offer VLESS with Reality on 4443/tcp |
| XHTTP | `ENABLE_XHTTP` | `true` | `true`, `false` | Offer VLESS over XHTTP with Reality on 2096/tcp |
| Shadowsocks-2022 | `ENABLE_SS` | `true` | `true`, `false` | Offer Shadowsocks-2022 on 8388, tcp and udp |
| Snell | `ENABLE_SNELL` | `true` | `true`, `false` | Offer Snell v5 on 8389/tcp |
| AmneziaWG | `ENABLE_AMNEZIAWG` | `true` | `true`, `false` | Offer AmneziaWG on 51821/udp |
| Telegram MTProxy | `ENABLE_TELEMT` | `true` | `true`, `false` | Offer the Telegram proxy on 993/tcp |
| AmneziaWG over wstunnel | `ENABLE_WSTUNNEL` | `true` | `true`, `false` | Offer AmneziaWG inside a WebSocket on 8080/tcp, for networks that block UDP. Needs AmneziaWG on |
| Reality target | `REALITY_TARGET` | `dl.google.com:443` | `host:port` | The website Reality and XHTTP imitate. It must support TLS 1.3 and HTTP/2. Avoid very well-known sites; see [Choosing a Reality Target](https://moav.sh/docs/SETUP/#choosing-a-reality-target-sni) |
| Telegram proxy front domain | `TELEMT_TLS_DOMAIN` | `dl.google.com` | a host name, no port | The website the Telegram proxy imitates. It must serve TLS 1.3 on 443 |
| Users to create | `INITIAL_USERS` | `1` | 1 to 10 | How many users to create at first start, and only when there are none. Keep it small: every user leaves from your home IP address |

A switch applies to the running package: a protocol that is off has its config removed and its container goes back to idling, so the port stops listening; one that is on again gets a config and starts. Keys and users are the same either way. A value that does not fit its pattern falls back to its default, and the `moav-admin` log says so.

There is no password field, on purpose: every package on a DappNode can read another package's settings.

The ports are not settings. A package cannot learn a remapped host port, so each is a constant of the package, and the bundles carry it.

Egress isolation is not a setting. It is always on.

## Update or reinstall

Run `dev-install.sh` again. It replaces the containers and keeps the volumes.

**Raise the version whenever `prometheus-targets.json` or a dashboard changes.** DMS reads a package's targets and dashboards again only when the package's version changes ([MONITORING.md](MONITORING.md#dms-reads-targets-again-only-on-a-version-change)). The version is in `dappnode_package.json` and in the five image tags in `docker-compose.yml`; `validate.py` fails if they disagree.

## Getting a client config

Open `admin-url`, sign in, and open a user. The client side is in [CONNECTING.md](CONNECTING.md).

To run the package on a workstation without a DappNode, see [moav/README.md, "Develop"](../moav/README.md#develop). There is no DAPPMANAGER to take the admin password, and it is shown nowhere else, so the admin page cannot be opened; the protocol services still start on the configs `moav-admin` renders.

## The release path

All three packages are built with `dappnodesdk`, pinned on our own IPFS node, signed with the MoaV release key, and published on-chain to `public.dappnode.eth` through the owner Safe. The full flow — build (both architectures), upload, pin, sign, propose via the Safe, and the APM one-step version rule — is in [RELEASING.md](RELEASING.md). The published versions, IPFS hashes and transactions are in [RELEASES.md](RELEASES.md).
