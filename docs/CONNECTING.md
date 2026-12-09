# Protocols and how to connect

What the `moav` package serves, and how a client connects to it.

> **The package issues one bundle per user.** The admin page, at `http://moav.public.dappnode:8443`, builds it on demand ([INSTALL.md, "After the install"](INSTALL.md#after-the-install)). This page describes each protocol and how it was connected to on the test node, from a bundle the page issued.

## Protocols

| Protocol | What it is | Port | Service | Client config | Checked on the test node |
|---|---|---|---|---|---|
| [Reality](https://moav.sh/docs/protocols/#reality-vless) | VLESS that looks like a TLS connection to another website | 4443/tcp | `moav-singbox` | a `vless://` link | yes |
| [Shadowsocks-2022](https://moav.sh/docs/protocols/#shadowsocks-2022) | Shadowsocks with per-user keys (`2022-blake3-aes-128-gcm`) | 8388/tcp, 8388/udp | `moav-singbox` | an `ss://` link | yes, over TCP. UDP was not exercised |
| [XHTTP](https://moav.sh/docs/protocols/#xhttp-vlessxhttpreality) | VLESS over XHTTP with Reality, served by Xray | 2096/tcp | `moav-xray` | a `vless://` link | yes |
| [AmneziaWG](https://moav.sh/docs/protocols/#amneziawg) | WireGuard with its handshake and headers obfuscated | 51821/udp | `moav-awg` | a `.conf` file | yes |
| [AmneziaWG over wstunnel](https://moav.sh/docs/protocols/#amneziawg-over-wstunnel) | The same AmneziaWG tunnel, carried in a WebSocket over TCP, for networks that block UDP | 8080/tcp | `moav-wstunnel` (forwards to `moav-awg`) | the AmneziaWG `.conf`, with its endpoint set to a local port, and a `wstunnel client` command | yes, from a client on another network: the tunnel came up and its traffic left through the node's address |
| [Telegram MTProxy](https://moav.sh/docs/protocols/#telegram-mtproxy) | Telegram's own proxy protocol in Fake-TLS mode: it looks like a TLS connection to the front site, and carries Telegram and nothing else | 993/tcp | `moav-telemt` | a `tg://proxy` link | yes, with a hand-made Fake-TLS client that reached Telegram's data centres through the proxy. Not tried with the Telegram app |
| [Snell](https://moav.sh/docs/protocols/#snell) | Snell v5, one key shared by all users | 8389/tcp | `moav-singbox` | a Surge or Clash proxy entry | listens, and the toggle adds and removes it on its own. No Snell client was tried |

Notes that are specific to this package:

- **AmneziaWG is the only tunnel, and it is not WireGuard.** The package runs no plain WireGuard, so a stock WireGuard client cannot connect: the client must speak AmneziaWG and carry the same obfuscation parameters as the server (`Jc`, `Jmin`, `Jmax`, `S1` to `S4`, `H1` to `H4`). It runs inside the core package as the `moav-awg` service, in userspace, on 51821/udp. DappNode's own WireGuard, on 51820/udp, is a different thing and stays the owner's private way into the node.
- **AmneziaWG over wstunnel needs two things on the client.** The AmneziaWG config (as above), with its `Endpoint` pointing at `127.0.0.1:<local port>`, and wstunnel's client, run as `wstunnel client -L udp://127.0.0.1:<local port>:moav-awg.moav.public.dappnode:51821 --http-upgrade-path-prefix <secret> ws://<node address>:8080`. The destination in `-L` must be exactly that one: the server refuses any other. The path prefix is the package's wstunnel secret, shared by every user of this transport, so it keeps strangers off the port and does not tell users apart (AmneziaWG's own keys do that). The connection is plain `ws://`: the WebSocket is not encrypted, and does not need to be, because what it carries is AmneziaWG. A censor sees a WebSocket upgrade with a long path, not a TLS handshake.
- **Telegram MTProxy carries Telegram only.** It is not a general proxy: a client cannot ask it for anything but Telegram's servers, so it needs no egress rules. The client config is the `tg://proxy?server=...&port=993&secret=ee...` link: tapping it in a phone with Telegram installed adds the proxy. The secret in it is per user, and so is a working credential. The front domain (`dl.google.com` by default) is part of the secret; a connection that is not MTProxy is answered with that site's real certificate.
- **Reality and XHTTP share one identity.** MoaV reuses the Reality key pair, the short id and the user for XHTTP.
- **Clients connect to the node's public address.** There is no domain and no CDN in front of it. If the address changes, the configs that carry it stop working.
- **Host ports are fixed.** A client config carries the port in the table. Do not remap it in the package's Network tab.

## How a user gets a config

Open the admin page (the address and the password reach you as the package's `admin-url` and `admin-password`; see [INSTALL.md](INSTALL.md#after-the-install)). Under **Users**, type a name and press **Create** (or pick a user you already have), and the page opens that person's bundle. Hand them the subscription text or the `moav://` link, or let them scan the QR code of a protocol, or send the files. The flow, in order:

1. **Create** the user: one reconcile writes their credentials to the package's `state`, renders every server config again, and the protocol services pick it up (a few seconds; AmneziaWG without a restart).
2. **Open the bundle** and give it to them. They import the `moav://` link in [moav-client](https://moav.sh/docs/client/), or use the file for one protocol in a client they already have, or open the Telegram link on a phone.
3. **Revoke** them when they should no longer have access: the user is taken out of every config at once, and what they were given stops working. **Regenerate** gives them new secrets and revokes the old bundle without removing the user.

It is the same bundle a MoaV server writes, rendered by MoaV's own scripts from the node's keys and that user's credentials:

- **`moav-bundle.txt`**: one [`moav://` URL](https://moav.sh/docs/moav-bundle/) with the whole bundle in it. The page shows it as a link and a QR code, for [moav-client](https://moav.sh/docs/client/) and the apps that take it.
- **`subscription.txt`**: one text (base64 of the share links, and the `moav://` link) that any client which imports subscriptions takes: copy it, then **Import from clipboard**. The page shows it at the top, as text with a copy button and no QR code. It has no QR code: those apps import it by paste. [Which clients take what](https://moav.sh/docs/CLIENTS/).
- **A QR code per protocol**: the page shows one beside the link or config for Reality, XHTTP, Shadowsocks-2022, AmneziaWG and AmneziaWG over wstunnel, and the Telegram link, drawn by the package itself (no QR service is called). **Download all** has them as PNG files (`reality-qr.png`, `xhttp-qr.png`, `shadowsocks-qr.png`, `amneziawg-qr.png`, `amneziawg-wstunnel-qr.png`, `telegram-proxy-qr.png`, `moav-qr.png`), and the client guide shows them too.
- **One file per protocol**: `reality.txt` and `reality-singbox.json`, `shadowsocks.txt` and `shadowsocks-singbox.json`, `xhttp-vless.txt`, `snell.txt`, `telegram-proxy-link.txt` and the AmneziaWG `.conf`.
- **AmneziaWG over wstunnel**: a second `.conf`, named with `-aws` before the extension, whose endpoint is `127.0.0.1:51820`, and `...-aws-command.txt`, the `wstunnel client` command that goes with it. Run the command, then bring the `-aws` config up.
- **`README.html`**: the user's own instructions, with their links in it.

Only the protocols that are switched on appear. Every file is rendered when you ask for it and held in memory; the package stores no bundle. The host in them is the node's public IP, or its DappNode host name (`<hash>.dyndns.dappnode.io`) if you choose that under **Users**, **Address in bundles**. A choice applies to the next bundle you open, not to ones already handed out: those keep the address they were made with until you share a new bundle. The host name follows your IP when it changes; the IP does not.

A bundle is a working credential. Hand it over the way you would a password ([Sharing bundles safely](https://moav.sh/docs/OPSEC/#sharing-bundles-safely)). **Regenerating a user's credentials makes their old bundle stop working**: anything already handed out, on any device, has to be replaced by the new one. The same is true after changing the Reality target or the Telegram front domain in the setup, which change what a bundle says.

## Connect with moav-client

[moav-client](https://moav.sh/docs/client/) is a local gateway: it takes the configs, probes each endpoint, and offers one SOCKS5 and one HTTP proxy that go out through whichever endpoint is healthy. It dials the four protocols that carry general traffic. Snell is not on its list, and Telegram MTProxy is not a gateway protocol: open its link in Telegram.

1. Install it: [MoaV Client, "Install"](https://moav.sh/docs/client/#install).
2. Give it the configs.
   - **Reality, Shadowsocks-2022, XHTTP:** the share links, one per line, as a plain subscription. The client reads it from a file or a URL (`subscription.file` or `subscription.url` in its `config.yaml`). XHTTP is dialled by the client's Xray sidecar, which is on by default.
   - **AmneziaWG:** switch on the client's `amneziawg` sidecar and give it the `.conf`. See [docs/SIDECARS.md](https://github.com/MotherofallVPNs/moav-client/blob/main/docs/SIDECARS.md) in the moav-client repo.
3. Point a browser or the system proxy at `socks5h://localhost:1080`, or at the HTTP proxy on `http://localhost:8081`.

The config reference is the [moav-client README](https://github.com/MotherofallVPNs/moav-client#import-your-config).

What was checked: moav-client 1.5.0 against the test node, one protocol at a time. With each of the four, the endpoint probed healthy and both proxy ports went out from the node's IP address. The client's dashboard was not looked at.

One thing to know: moav-client ships with its kill-switch (`block_direct`) off, so it dials directly when no endpoint is up. In the AmneziaWG check, one request shortly after a cold start of the client went out directly; the next one went through the tunnel. Turn the kill-switch on if a direct connection is not acceptable.

## Connect with another client

Any client that speaks the protocol works; the package does nothing client-specific. On the test node, a plain sing-box 1.14.6 client (Reality, Shadowsocks-2022), an Xray 26.11.9 client (XHTTP) and a headless `amneziawg-go` client (AmneziaWG) all went out from the node's IP address. Telegram MTProxy was checked with a hand-made client that does the Fake-TLS handshake with a user's secret and asks a Telegram data centre for a `resPQ` through the proxy: the answer came back, for data centres 2 and 4, and a client with a wrong secret got none.

App by app, for phones and desktops: the [Client Setup Guide](https://moav.sh/docs/CLIENTS/) on moav.sh, and its [protocol-specific notes](https://moav.sh/docs/CLIENTS/#protocol-specific-notes) for AmneziaWG and Snell. That guide is written for a full MoaV server. Skip what it says about plain WireGuard, wstunnel and the protocols that need a domain: this package has none of them.

## If nothing connects

- **Is the service running a config?** A protocol that is switched off in the package's settings has no config, so its service idles and its port is closed; the service's log says so. The admin page's **Status** page shows, per protocol, whether it is configured, listening and serving, and why the package last restarted it.
- **Is the port reachable from outside?** The node needs a public IP address and the ports forwarded, by UPnP or by hand ([INSTALL.md, "Ports"](INSTALL.md#ports)). The **Status** page checks each port and says which to forward. Behind carrier-grade NAT nothing can connect; the page says when it looks like that.
- **Telegram says the proxy is unavailable.** The `tg://proxy` link carries the node's address and port 993; look at the `moav-telemt` log (it says when there is no config and idles) and at `telemt_api_up` and `telemt_api_gate_accepting` in DMS. The client's clock must be roughly right: telemt checks the timestamp the Fake-TLS handshake carries.
- **AmneziaWG over wstunnel does not connect.** Check, in this order: that the `wstunnel client` is running and reports no error; that the path prefix is the one on the `configs` volume (a wrong or missing prefix gets an HTTP error, not a tunnel); that `-L` names `moav-awg.moav.public.dappnode:51821` exactly (anything else is refused); that port 8080/tcp is forwarded. The `moav-wstunnel` log shows warnings only, by design, and no client address.
- **AmneziaWG connects and nothing loads.** The client and the server must carry the same obfuscation parameters ([AmneziaWG](https://moav.sh/docs/protocols/#amneziawg)). Also look at the `moav-awg` service's log: it warns at start when the host does not forward packets (`ip_forward`), and then clients connect and nothing is relayed.
- General client-side problems: [Troubleshooting](https://moav.sh/docs/TROUBLESHOOTING/) on moav.sh.
