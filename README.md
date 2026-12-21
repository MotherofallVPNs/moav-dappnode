<div align="center">

<img src="docs/assets/moav-dappnode.png" alt="MoaV on DappNode" width="340">

# moav-dappnode

**MoaV on DappNode: a censorship-circumvention server and two bandwidth-donation relays, as DappNode packages.**

[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e.svg)](LICENSE) [![DappNode](https://img.shields.io/badge/DappNode-packages-0a84ff.svg)](https://dappnode.com) [![moav](https://img.shields.io/badge/DAppStore-moav-22c55e.svg)](https://dappnode.github.io/explorer/#/repo/0x815894fc4a48931d555918e019cdc78a2c23b013) [![moav-snowflake](https://img.shields.io/badge/DAppStore-moav--snowflake-22c55e.svg)](https://dappnode.github.io/explorer/#/repo/0x42680cabe90b5bad756d95323e290a766f19202a) [![moav-conduit](https://img.shields.io/badge/DAppStore-moav--conduit-22c55e.svg)](https://dappnode.github.io/explorer/#/repo/0x7968a6831a24b79c11175a0b77b31d537596b3a4)

[![MoaV server](https://img.shields.io/badge/server-MoaV-ef4444.svg?logo=github&logoColor=white)](https://github.com/MotherofallVPNs/MoaV) [![MoaV docs](https://img.shields.io/badge/docs-moav.sh-06b6d4.svg?logo=readthedocs&logoColor=white)](https://moav.sh/docs) [![moav-client](https://img.shields.io/badge/client-moav--client-16a34a.svg?logo=github&logoColor=white)](https://github.com/MotherofallVPNs/moav-client) [![MoaV Deploy app](https://img.shields.io/badge/app-MoaV%20Deploy-f59e0b.svg?logo=flutter&logoColor=white)](https://github.com/MotherofallVPNs/moav-deploy-app)

[![Telegram](https://img.shields.io/badge/Telegram-motherofallvpns-2CA5E0.svg?logo=telegram)](https://t.me/motherofallvpns) [![X](https://img.shields.io/badge/X-@motherofallvpns-000000.svg?logo=x)](https://x.com/motherofallvpns)

Built and maintained by the **[MoaV](https://github.com/MotherofallVPNs)** community.

</div>

---

## Why moav-dappnode

[MoaV](https://moav.sh) (Mother of All VPNs) is a self-hosted, multi-protocol anti-censorship server. It runs many circumvention transports side by side, so that when a censor blocks one route the others keep working. It is normally installed on a VPS.

A [DappNode](https://dappnode.com) is a home server that people already run for Ethereum staking, and that already has a public address, a package store, a backup tab and a monitoring stack. This repository brings MoaV to it, as packages an operator installs with a click:

- **`moav`**: a MoaV server for people you choose. Your home connection is the exit, and the people you give access to reach the open internet through it. Reality, Shadowsocks-2022, Snell, XHTTP and AmneziaWG, with no domain and no certificate.
- **`moav-snowflake`**: a [Tor Snowflake](https://snowflake.torproject.org/) proxy. You donate bandwidth; the traffic goes on into Tor and never exits from your connection.
- **`moav-conduit`**: a [Psiphon Conduit](https://github.com/Psiphon-Inc/conduit) station. You donate bandwidth; the traffic goes on into Psiphon and never exits from your connection.

Nothing of MoaV is copied here. Each image fetches MoaV's own entrypoints and exporters at a pinned release, checked against a SHA-256, and adds a thin DappNode layer: no bind mounts, no Docker socket, named volumes only, every capability dropped except the one AmneziaWG needs. What DappNode would otherwise lack, the packages carry themselves: lifetime counters for the dashboards, a filtered view of the tunnel state for the exporter, and a scrubber that keeps users' destinations off the disk.

---

## Table of Contents

**Links** &nbsp;·&nbsp; [MoaV server](https://github.com/MotherofallVPNs/MoaV) &nbsp;·&nbsp; [MoaV docs](https://moav.sh/docs) &nbsp;·&nbsp; [moav-client](https://github.com/MotherofallVPNs/moav-client) &nbsp;·&nbsp; [MoaV Deploy app](https://github.com/MotherofallVPNs/moav-deploy-app) &nbsp;·&nbsp; [Telegram](https://t.me/motherofallvpns)

**Get started** &nbsp;·&nbsp; [The packages](#the-packages) &nbsp;·&nbsp; [Install](#install) &nbsp;·&nbsp; [Connect](#connect) &nbsp;·&nbsp; [Monitoring](#monitoring)

**Under the hood** &nbsp;·&nbsp; [Privacy](#privacy) &nbsp;·&nbsp; [Status](#status) &nbsp;·&nbsp; [Docs](#docs) &nbsp;·&nbsp; [Development](#development) &nbsp;·&nbsp; [Community](#community)

---

## The packages

| Package | What it does | Your IP is the exit | Ports | State |
|---|---|---|---|---|
| [`moav`](moav/) | MoaV server: Reality, Shadowsocks-2022, Snell (sing-box), XHTTP (Xray), Telegram MTProxy (telemt), AmneziaWG, AmneziaWG over wstunnel | **Yes** | 4443/tcp, 8388/tcp+udp, 8389/tcp, 2096/tcp, 993/tcp, 8080/tcp, 51821/udp | Runs; no setup, bundles from the admin page |
| [`moav-snowflake`](moav-snowflake/) | Tor Snowflake proxy, replaces DappNode's stock Snowflake package | No | 28000–28063/udp | Ready |
| [`moav-conduit`](moav-conduit/) | Psiphon Conduit station | No | none (outbound only) | Ready |

Each package directory is a complete DappNode package: manifest, compose, Dockerfiles, setup wizard, getting-started text, Prometheus targets and Grafana dashboards. Each has its own README with the full picture.

**The relays are separate packages on purpose.** DappNode caps a compose file at 10 KB, a relay is useful on its own, and someone who wants to donate bandwidth should not have to run a server that exits traffic from their home. See [docs/DECISIONS.md](docs/DECISIONS.md).

**AmneziaWG only, no plain WireGuard.** DappNode's own WireGuard package stays the owner's private way into the node. The `moav` package runs no WireGuard of its own, so the two cannot be confused.

---

## Install

### From the DAppStore

All three packages are published to the **public DappNode registry** (`public.dappnode.eth`) on Ethereum mainnet, so any DappNode can install them from the store:

1. Open the **DAppStore** on your node and switch to the **Public** tab.
2. Search **moav** — `moav`, `moav-snowflake` and `moav-conduit` all appear. Or install by name: `moav.public.dappnode.eth` (likewise `moav-snowflake.public.dappnode.eth`, `moav-conduit.public.dappnode.eth`).
3. Click **Get** / **Install**.

**You will see an "unknown signing key" notice — this is expected.** The releases are signed, but the signing key is not yet in DAPPMANAGER's built-in trusted-keys list, so DappNode cannot vouch for it automatically and asks you to confirm. The MoaV release-signing key is:

```
0x5b655EDa7D101f98934392Cc3610BcB25b633789
```

Check that the address DappNode shows matches this before you trust it, then approve the install (DappNode remembers the choice). A change to add this key to DappNode's default trusted list is in flight; once it ships the notice goes away for everyone.

Published versions, IPFS hashes and on-chain transactions are in [docs/RELEASES.md](docs/RELEASES.md); ports, settings and what the first start does are in [docs/INSTALL.md](docs/INSTALL.md).

### Developer install (from source)

To build and install from a checkout — for development and testing, without the DAppStore or IPFS — use `scripts/dev-install.sh`. It builds the images on the node and installs through DAPPMANAGER's own development path.

```bash
rsync -a --delete moav-dappnode/ root@<node>:/root/moav-dappnode/
ssh root@<node> /root/moav-dappnode/scripts/dev-install.sh moav-snowflake   # or moav, moav-conduit
```

The package appears under **My custom packages**. Run it again to replace a build; volumes are kept. Full walkthrough, ports and settings: [docs/INSTALL.md](docs/INSTALL.md).

**The `moav` package sets itself up.** At first start it makes its own keys and its first users, brings every protocol up, and puts an admin address and password on the package's page in the DappNode admin UI. Open the admin page with them to get each user's client bundle ([moav/getting-started.md](moav/getting-started.md)). The two relay packages need no setup at all.

---

## Connect

The `moav` package is a MoaV server, so any MoaV client config works against it. The simplest client is [moav-client](https://github.com/MotherofallVPNs/moav-client): one local proxy in front of every protocol the server speaks, with latency probing and failover. Per-protocol notes, the ports, and what was verified on a test node are in [docs/CONNECTING.md](docs/CONNECTING.md); client-side setup is on [moav.sh/docs/CLIENTS](https://moav.sh/docs/CLIENTS/).

The relays are not something you connect to. Snowflake and Psiphon find them on their own.

---

## Monitoring

With DappNode's [DMS](https://docs.dappnode.io/docs/user/packages/dms/) package installed, each package's dashboard appears in Grafana within a minute, in a folder named after the package (`moav.public dashboards`, `moav-snowflake.public dashboards`, `moav-conduit.public dashboards`; DMS creates one folder per package). Exporters run inside the packages and are scraped by DMS; no host exporter, no bind mounts. The relays keep lifetime totals on their own volumes, so the numbers survive restarts and DMS's 15-day history. Series names, labels and queries: [docs/MONITORING.md](docs/MONITORING.md).

---

## Privacy

MoaV's rule is that no log, metric or label links a user to a destination. The packages hold to it: the sing-box and Xray logs are scrubbed before they reach the disk, the AmneziaWG state is filtered before the exporter sees it, and the relays record totals and per-country counts only, never an address. What each package writes down, and the one open gap, is in [docs/PRIVACY.md](docs/PRIVACY.md).

---

## Status

**Published (2026-12-21).** All three packages are live on the public DappNode registry (`public.dappnode.eth`) on Ethereum mainnet — `moav` and `moav-conduit` at v1.0.0, `moav-snowflake` at v0.1.0 — and install from the DAppStore's Public tab. Versions, IPFS hashes and transactions: [docs/RELEASES.md](docs/RELEASES.md).

Verified on a test node: every protocol in `moav` passes traffic with egress isolation holding, both relays serve real brokered clients, and every exporter's series are queryable in DMS.

Open, in order of weight:

- **Trusted signing key.** Installs currently show an "unknown signing key" notice: the MoaV release-signing key (`0x5b655EDa7D101f98934392Cc3610BcB25b633789`) is not yet in DAPPMANAGER's built-in trusted list. Users verify and trust it at install (see [Install](#install)); a change to add it to DappNode's defaults is in flight. [docs/ROADMAP.md](docs/ROADMAP.md), phase 4.
- **Control plane for `moav`: done** (version 0.5.0, all three phases): keys, configs, reload without Docker access, the admin password through `data-send` (and a change-password form), a UI that creates, revokes and regenerates users and gives each user's bundle with the IP or the host name, a status page per protocol, and a reachability check that warns about UPnP and CGNAT. [docs/DESIGN-control-plane.md](docs/DESIGN-control-plane.md).
- **UDP egress isolation through sing-box** needs a capability the `moav-singbox` service does not have; TCP is fully isolated. Decision pending: drop UDP or grant the capability. [moav/README.md](moav/README.md), "Open points".
- **Reality is on 4443, not 443**, because DappNode's HTTPS package holds 443. The bundles carry 4443. The ports are constants of the package: a package cannot learn a remapped host port.

Phases and what each one delivers: [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how the packages are built over MoaV, service by service, and what the DappNode layer adds
- [docs/INSTALL.md](docs/INSTALL.md): install on a node, ports, settings, update, the release path
- [docs/RELEASES.md](docs/RELEASES.md): published versions, IPFS hashes and on-chain transactions
- [docs/RELEASING.md](docs/RELEASING.md): how a release is built, pinned, signed and published
- [docs/CONNECTING.md](docs/CONNECTING.md): the protocols, how a user gets a config, moav-client and other clients
- [docs/MONITORING.md](docs/MONITORING.md): DMS wiring, every series, where Prometheus answers on a node
- [docs/PRIVACY.md](docs/PRIVACY.md): what is written down about users, and where
- [docs/DECISIONS.md](docs/DECISIONS.md) and [docs/ROADMAP.md](docs/ROADMAP.md): why the packages look like this, and what comes next
- [docs/brief.md](docs/brief.md) and [docs/RESEARCH-ANSWERS.md](docs/RESEARCH-ANSWERS.md): the original investigation of DappNode's package model, with sources
- Per package: [moav/README.md](moav/README.md), [moav-snowflake/README.md](moav-snowflake/README.md), [moav-conduit/README.md](moav-conduit/README.md)
- MoaV itself: [moav.sh/docs](https://moav.sh/docs)

---

## Development

```
moav/            the core package
moav-snowflake/  the Snowflake relay package
moav-conduit/    the Conduit relay package
scripts/         dev-install.sh and dev-release.py, shared by the three
docs/            the documentation above
```

Each package has an offline `scripts/validate.py` that checks the manifest, the compose and the Dockerfiles against DappNode's rules and this repo's decisions. Run it before a build:

```bash
python3 -I moav/scripts/validate.py
python3 -I moav-snowflake/scripts/validate.py
python3 -I moav-conduit/scripts/validate.py
```

Conventions the validators enforce: every upstream artifact pinned by tag and SHA-256; host port equals container port; no bind mounts, no `container_name`, no `${VAR}` interpolation; capabilities dropped, with `NET_ADMIN` on the `moav-awg` service alone; exporters as cumulative in-container counters. To bump an upstream, change the version in the compose and the manifest, then the checksums in the Dockerfile; the validator checks that they agree.

The release path — build with `dappnodesdk`, pin to IPFS, sign with the release key, and publish on-chain through the owner Safe — is written up in [docs/RELEASING.md](docs/RELEASING.md). Published versions, hashes and transactions: [docs/RELEASES.md](docs/RELEASES.md).

---

## Community

**Come say hi.** [Telegram](https://t.me/motherofallvpns) for questions, help and release announcements · [X](https://x.com/motherofallvpns) · [GitHub Issues](https://github.com/MotherofallVPNs/moav-dappnode/issues) for bugs and feature requests · [MoaV server](https://github.com/MotherofallVPNs/MoaV) · [moav-client](https://github.com/MotherofallVPNs/moav-client) · [moav.sh](https://moav.sh).

---

## License

MIT — see [LICENSE](LICENSE).
