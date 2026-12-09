# MoaV Snowflake is running

Your DappNode is now a [Tor Snowflake](https://snowflake.torproject.org/) proxy. People in countries that block Tor connect to it, and it relays their traffic into the Tor network. Nothing to claim, nothing to share: Tor finds your proxy on its own.

**Your home IP is not an exit.** The traffic goes on to a Tor bridge and leaves the Tor network somewhere else. Websites never see your address. You are donating bandwidth, nothing more.

## Ports

UDP **28000 to 28063**. If your router supports UPnP, DappNode forwards them for you. If not, forward 28000 to 28063/udp to your DappNode by hand. Do not change the host ports in the **Network** tab: clients would be sent to the wrong one. Without forwarded ports the proxy still works, but fewer people can use it; behind CGNAT it still helps, at a lower rate.

## Settings

Under the **Config** tab. They apply to this package only: your validators, nodes and other packages keep their full speed.

- **Maximum clients** (default 20): people served at the same time. The highest value is 32.
- **Upload limit, in Mbit/s** (default 5): a cap on Snowflake's upload. Enter 0 for no limit.

## Check that it works

Open the **Logs** tab and choose `snowflake-proxy`.

- `NAT type: unrestricted` is the best result. Any other value means the ports are not reachable from outside: check the forwarding above.
- Every 90 seconds the proxy prints how many connections it completed and how much traffic it relayed. Zero is normal for the first hours.
- If it keeps restarting and the log says `could not install the bandwidth limiter`, your machine lacks a kernel feature the limit needs. Set **Upload limit** to 0.

## Dashboard

With the **DMS** package installed, a dashboard appears within a minute: open Grafana at `http://dms.dappnode`, folder **moav-snowflake.public dashboards**, **MoaV - Snowflake**. It shows the people you have helped, by country, and the bandwidth you have donated. All-time totals are kept by this package, so they survive restarts and updates. DMS is optional.

## Privacy and good to know

- Metrics hold totals and per-country counts only: no addresses of the people you help are stored or shown. Other packages on your node can read them.
- This replaces DappNode's own Snowflake package; the two cannot be installed together. Remove `snowflake.public.dappnode.eth` first.

## Links and help

- MoaV: https://moav.sh, documentation: https://moav.sh/docs, this protocol: https://moav.sh/docs/protocols/#tor-snowflake
- Source: https://github.com/MotherofallVPNs/MoaV and Snowflake: https://snowflake.torproject.org/
- Report a problem for this package: https://github.com/MotherofallVPNs/moav-dappnode/issues
