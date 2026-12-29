"""Read IPv4 interfaces to validate a manually supplied reader address."""

import ipaddress
import json
import subprocess


def networks():
    data = json.loads(
        subprocess.check_output(["ip", "-j", "-4", "addr", "show", "up"], timeout=2)
    )
    result = []
    for nic in data:
        for info in nic.get("addr_info", []):
            addr = ipaddress.ip_interface(f"{info['local']}/{info['prefixlen']}")
            if not any(
                addr.ip in ipaddress.ip_network(n)
                for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
            ):
                continue
            if nic["ifname"].startswith(
                ("docker", "br-", "virbr", "veth", "tun", "tailscale", "wg")
            ):
                continue
            result.append((nic["ifname"], addr))
    return sorted(result, key=lambda x: not x[0].startswith("wl"))
