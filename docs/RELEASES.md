# Releases

The published MoaV DappNode packages: on-chain versions, the signed release each
version points at, and the transaction that published it. All three are on the
**public registrar** `public.dappnode.eth` on Ethereum mainnet, and appear in the
Public DAppStore. How a release is built and published: [RELEASING.md](RELEASING.md).

## Published packages

| Package | Version | Signed release (IPFS) | Publish transaction |
|---|---|---|---|
| `moav.public.dappnode.eth` | **1.0.0** | `/ipfs/QmYk1saATHLK6uMzi36u9zt4avQRSgSR3DFLjaHfVxa4tt` | [`0x77853e…371e576`](https://etherscan.io/tx/0x77853e83cf0dddf7db2ee39c189d15be0149a57b0680fc03bad894f04371e576) |
| `moav-conduit.public.dappnode.eth` | **1.0.0** | `/ipfs/QmarDJoq7Jfv4xy2jcfsF8yqUxbDRCuXDtJ1hffK3o1Gp3` | [`0x11d427…708b9fd`](https://etherscan.io/tx/0x11d42704b32530d249097ec012e0ce7c9c5ea09bf6fcec7754edd550e708b9fd) |
| `moav-snowflake.public.dappnode.eth` | **0.1.0** | `/ipfs/QmXnzkDJBo2RQ27gibvKNbr21MvqyyQFgdTE7Yrc7MSKjG` | [`0xc67b6b…edc78a2f`](https://etherscan.io/tx/0xc67b6bfe95e808e8f4e075fcf93818fbac762ab48ee8134367f46fe1edc78a2f) |

All three were first published on **2026-12-21**, each a first-time publish
(`newRepoWithVersion`): the one transaction registers the name on the public
registrar **and** publishes the first version.

## Ownership and signing

| | |
|---|---|
| Registrar | `public.dappnode.eth` — the open, permissionless APM registrar (`0x9F85AE5aeFE4a3eFF39d9A44212aae21Dd15079A`) |
| Package repo owner | MoaV Safe `0x8F802c1a8d5f9F425327301E5A2A5549B5Cd4712` — the on-chain owner of all three APM repos and the only account allowed to publish future versions |
| Release-signing key | EOA `0x5b655EDa7D101f98934392Cc3610BcB25b633789` — the canonical key every release is signed with |

**Unknown-key notice at install.** The signing key above is not yet in
DAPPMANAGER's built-in trusted-keys list, so an install shows an "unknown signing
key" notice. This is expected: check the address DappNode shows against the key
above, trust it, and install. A change to add the key to DappNode's default
trusted list is in flight; once it ships the notice goes away for everyone.
See [ROADMAP.md](ROADMAP.md), phase 4.

## Versioning

The public APM registrar allows only **one-step** version bumps. The first
version of a package must be `1.0.0`, `0.1.0` or `0.0.1`; every later publish
bumps exactly one of major / minor / patch by one, and lower fields reset to
zero. The version in each `dappnode_package.json` and in the service `image:`
tags must match the on-chain version exactly. Detail in [RELEASING.md](RELEASING.md).
