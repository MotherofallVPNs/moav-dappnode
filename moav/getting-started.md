# MoaV is installed

MoaV turns your DappNode into a proxy server for people you choose. They connect from a censored network and reach the open internet through your node. It needs no domain name and no certificate.

**Your home IP is the exit.** Everything your users do online leaves from your home IP address. Abuse complaints and police questions go to the holder of the internet connection (you), and your ISP's terms may not allow running a proxy for others. Only give access to people you know and trust. You accepted the [disclaimer](disclaimer.md) at install. If you only want to donate bandwidth without being an exit, install `moav-snowflake` or `moav-conduit` instead: their traffic leaves somewhere else.

## Get in

At first start the package made its own keys and its first users, and brought every protocol up. Nothing has to be set up by hand.

1. On this page (the package's page in the DappNode admin UI), find **`admin-url`** and **`admin-password`**. The password is shown once: copy it now.
2. Open the admin page at `http://moav.public.dappnode:8443` and sign in with that password (the browser asks for a user name too: type anything, for example `admin`). It works from your DappNode VPN, Wi-Fi or LAN, and nowhere else.
3. Under **Users**, open a person to get their bundle, and send it the way you would send a password. Give each person their own.

A bundle has: a **subscription** text for any client that imports subscriptions, a **`moav://` link** for [moav-client](https://moav.sh/docs/client/), a link or config with its **QR code** for each protocol (Reality, XHTTP, Shadowsocks-2022, AmneziaWG, AmneziaWG over wstunnel), the Telegram proxy link, and a client guide. **Download all** gives the same as a zip, QR images included.

## Your users

All of it is on the admin page, under **Users**. A change makes the package update its server configs once; sing-box, Xray and the Telegram proxy restart for a few seconds, AmneziaWG takes it without dropping anyone.

- **Add a person.** Type a name (letters, digits, `-` and `_`, up to 32) and press **Create**. For several at once, put a prefix in **Name** and a number in **How many** (up to 20): `team` and 3 make `team-1` to `team-3`.
- **Revoke.** Press **Revoke** next to a user. They are removed from every protocol and their bundle stops working. Their credentials move to `revoked/` in the `state` volume, and nothing uses them.
- **New credentials.** Open the bundle and press **Regenerate credentials**. Every secret of that user changes and **the bundle you gave them stops working**. Use it when a bundle may have leaked.
- **Last seen** is when a user last connected (exact for AmneziaWG; the Telegram proxy gives no per-user figure).
- **Admin password.** **Settings**, **Change the admin password** makes a new one and puts it on this page. **If you lose it:** in the package's **File Manager** tab, delete `admin/password.hash` in the `state` volume and restart the package: it makes a new password and puts it here.
- **Address in bundles** (Users page): your node's **IP address** (default) or its **DappNode host name**. The host name keeps bundles working if your home IP changes, but it is a name a censor can block. A bundle you already handed out keeps its address.

## Donate configs to MahsaNet

Optional, and off until you do it. On the admin page, **Donate** lets you give a few connection links to [MahsaNet](https://www.mahsaserver.com), the pool behind the Mahsa VPN app, which many people in Iran use.

1. Register at mahsaserver.com and create an **API key** in your account.
2. On **Donate**, paste the key and press **Check and save**. It is checked with MahsaNet and kept in this package's private state; it is not an environment variable and not in the wizard.
3. Choose **Reality** and/or **XHTTP**, how many users (1 to 5) and press **Donate**. The package makes users `mahsa-01`, `mahsa-02`... with only those protocols and no others, and sends one link per user and protocol to MahsaNet.

**Strangers on the Mahsa network will leave to the internet through your home IP**, as your own users do, so keep the count low (one or two). Egress isolation still keeps them off your home network and this node. **Withdraw** next to a user deletes its configs at MahsaNet and revokes it, and works even if MahsaNet is down (the configs are then deleted when the page is next opened, or when you press **Retry**). **Regenerate** gives a donated user new credentials and donates the new links. The address in a donated link is the one chosen under **Users** at the time: changing it later does not re-donate. To also donate bandwidth without being an exit, see `moav-snowflake` and `moav-conduit`.

## Ports

- **4443/tcp** Reality, **8388/tcp and udp** Shadowsocks-2022, **8389/tcp** Snell (`moav-singbox`)
- **2096/tcp** XHTTP (`moav-xray`), **993/tcp** Telegram MTProxy (`moav-telemt`)
- **8080/tcp** AmneziaWG over wstunnel (`moav-wstunnel`), **51821/udp** AmneziaWG (`moav-awg`)

If your router supports UPnP, DappNode forwards them for you. If not, forward them to your DappNode by hand. **Do not change the host ports in the Network tab**: the bundles would point at the wrong one. Reality is on 4443 because DappNode's HTTPS package holds 443. AmneziaWG is not DappNode's WireGuard (51820/udp stays your private way into the node); `moav-awg` is the one service with `NET_ADMIN`, which a tunnel needs.

There is no fallback: if a censor blocks your home IP address, no CDN or second route stands in front of it. You need a public IP address. Behind carrier-grade NAT nobody can connect from outside, and this package cannot work; Snowflake still can.

## Is it working, and can people reach it?

The admin page's **Status** page shows, per protocol, whether it is on, configured, listening and serving, and for AmneziaWG the peers and their last handshake. It tries every port on your public address from outside the package: with everything reachable it says so in one line; otherwise it lists the ports to forward and says if it looks like CGNAT (ask your provider for a public address) or if your router does not loop traffic back (test from a phone on mobile data). A one-line summary is also on this page as **`reachability`**. A UDP port counts as reachable when nothing refuses it: a probe cannot confirm more.

## Settings

Under the **Config** tab. DappNode restarts `moav-admin` when you save and the change applies at once; keys and users stay.

- **Protocols** (all default on): Reality, XHTTP, Shadowsocks-2022, Snell, AmneziaWG, Telegram MTProxy, and AmneziaWG over wstunnel (needs AmneziaWG).
- **Reality target** (default `dl.google.com:443`): the website Reality imitates. Changing it changes the bundles: hand out new ones.
- **Telegram proxy front domain** (default `dl.google.com`): changing it changes the Telegram links.
- **Users to create** (default 1): a first-start value you can raise; lowering it removes nobody.

## Egress isolation: users cannot reach your network

People on your server reach the public internet and nothing else. Your home network, your DappNode and its other packages, and carrier-grade NAT, link-local and loopback addresses are refused, and this is always on. **One gap:** for UDP through sing-box (Shadowsocks over UDP) the check is made when a session opens, not on every packet, so treat it as weaker than TCP. Xray, AmneziaWG and the Telegram proxy are not affected.

## Dashboards

With the **DMS** package installed, four dashboards appear within a minute: open Grafana at `http://dms.dappnode`, folder **moav.public dashboards**: **MoaV - sing-box**, **Xray (XHTTP)**, **AmneziaWG**, **Telegram MTProxy**. They show connections, traffic and active users. Country panels use a free country database (db-ip.com, downloaded monthly; nothing about your users is sent). DMS is optional.

## Privacy

Metrics are readable by other packages on your node and include user names and per-user connection counts, never the sites your users visit. The **Backup** tab saves keys, users and configs, so a restore keeps every issued bundle working.

## Links and help

- MoaV: https://moav.sh, documentation: https://moav.sh/docs, protocols: https://moav.sh/docs/protocols/
- Clients: [moav-client](https://github.com/MotherofallVPNs/moav-client) and https://moav.sh/docs/client/
- Source: https://github.com/MotherofallVPNs/MoaV
- Report a problem for this package: https://github.com/MotherofallVPNs/moav-dappnode/issues
