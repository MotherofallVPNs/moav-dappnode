# Releasing

How a MoaV DappNode package is built, pinned, signed and published to
`public.dappnode.eth`. The published versions, hashes and transactions are in
[RELEASES.md](RELEASES.md). For the development (no-IPFS) install used while
working on a package, see [INSTALL.md](INSTALL.md).

This is the maintainer path. It needs the release-signing key and a signer on the
owner Safe, so only maintainers can run it end to end.

## The APM version rule (read first)

The public APM registrar allows only **one-step** version bumps:

- The **first** publish of a package must be `1.0.0`, `0.1.0` or `0.0.1`. Any
  other first version reverts on-chain. (This is why `moav` and `moav-conduit`
  were renumbered to `1.0.0` for their first publish.)
- Every **later** publish bumps exactly one of major / minor / patch by one, and
  lower fields reset to zero (e.g. `1.0.0` → `1.0.1`, `1.1.0` or `2.0.0`).
- The version in the package's `dappnode_package.json` and in every service
  `image:` tag in `docker-compose.yml` must equal the on-chain version. The
  repo's `scripts/validate.py` fails if they disagree; keep them in lockstep with
  the chain.

## 1. Build (both architectures)

Validate first, then build with `dappnodesdk`. Multi-arch builds use
`docker buildx bake`, which resolves the build context relative to the current
directory, so **run the SDK from inside the package directory**. Off-node, use
`--provider remote` (the default `dappnode` provider is LAN-only and fails from a
laptop).

```bash
python3 -I <pkg>/scripts/validate.py                 # needs PyYAML
cd <pkg>                                              # e.g. moav, moav-conduit, moav-snowflake
npx @dappnode/dappnodesdk build --provider remote --upload-to ipfs
```

This produces a release directory (manifest, compose, wizard, dashboards, avatar,
docs and one `.txz` image tarball per architecture — `linux/amd64` and
`linux/arm64`) and an IPFS hash. Keep the release directory: re-uploading it
byte-for-byte reproduces the same CID, whereas re-building does **not** (the SDK's
`xz` is not byte-reproducible), and a new CID means a new signing link.

Verify the tarballs carry the right-arch images at the right version before going on.

## 2. Pin on our own infrastructure

The on-chain transaction stores only the CID — the bytes have to stay hosted. We
pin every release on **our own IPFS (kubo) node**, so durability does not depend
on any public dev gateway. The pinning node's setup and operational notes live in
our private ops runbook, not here.

Pin the release root (and advertise it to the network) on our node, then confirm
it is reachable from off-box before publishing — a public gateway should return
the content and a delegated-routing query should list our node as a provider.

## 3. Sign the release

Sign the release content with the canonical release-signing EOA
(`0x5b655EDa7D101f98934392Cc3610BcB25b633789`). Signing adds a `signature.json` to
the release, which **changes the CID** — so sign first, then pin the **signed**
CID (step 2) and use that signed CID when publishing. The published hashes in
[RELEASES.md](RELEASES.md) are the signed ones.

## 4. Propose and publish via the owner Safe

The APM repos are owned by the MoaV Safe
(`0x8F802c1a8d5f9F425327301E5A2A5549B5Cd4712`), so a publish is a Safe
transaction. Generate the pre-filled `sdk-publish` link, open it, set the signed
CID and the owner (developer) address, and route the resulting transaction through
the Safe for the owners to review and co-sign.

The link format (verified against `@dappnode/dappnodesdk` `src/utils/getLinks.ts`):

```
https://dappnode.github.io/sdk-publish/?r=<repo>&v=<version>&h=<url-encoded /ipfs/HASH>&d=<owner address>
```

- `r` — the repo ENS name, e.g. `moav.public.dappnode.eth`
- `v` — the version, e.g. `1.0.0`
- `h` — the URL-encoded `/ipfs/<hash>` (so `/` becomes `%2F`)
- `d` — the developer/owner address; for a first-time publish this is **required**
  (it is encoded into the `newRepoWithVersion` calldata as the repo owner). Use
  the owner Safe address.

Worked example (a first publish of `moav` 1.0.0, owner = the Safe):

```
https://dappnode.github.io/sdk-publish/?r=moav.public.dappnode.eth&v=1.0.0&h=%2Fipfs%2FQmYk1saATHLK6uMzi36u9zt4avQRSgSR3DFLjaHfVxa4tt&d=0x8F802c1a8d5f9F425327301E5A2A5549B5Cd4712
```

Before co-signing, decode the calldata and recompute the `safeTxHash` on-chain so
every owner is signing the exact publish they expect. A **first** publish is
`newRepoWithVersion` (registers the name and publishes v1 in one transaction); a
later publish is a plain version publish on the existing repo.

## 5. After publishing

- **Listing is automatic.** The Public DAppStore enumerates packages from the
  public-registry subgraph, so a published package appears with no directory PR
  and no content review.
- **Record it.** Add the version, signed CID and transaction to
  [RELEASES.md](RELEASES.md).
- **Unknown-key notice.** Until the signing key is in DAPPMANAGER's built-in
  trusted list, installs show an "unknown signing key" notice; users verify and
  trust the key at install. The standing fix is a one-file PR to
  `dappnode/DNP_DAPPMANAGER` (`packages/params/src/params.ts`) adding the key
  scoped to `.public.dappnode.eth` — see [ROADMAP.md](ROADMAP.md), phase 4.
