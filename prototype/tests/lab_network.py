"""Temporary routed lab infrastructure shared by the Pi integration tests."""

from datetime import datetime, timezone
import json
import subprocess
from uuid import uuid4


NETWORKS = {
    # router interface, router address, endpoint address
    "media": ("media0", "192.0.2.1/24", "192.0.2.2/24"),
    "services": ("services0", "198.51.100.1/24", "198.51.100.2/24"),
    "controller": ("control0", "203.0.113.1/24", "203.0.113.2/24"),
    "lock": ("lock0", "10.77.0.1/24", "10.77.0.2/24"),
    "guest": ("guest0", "10.78.0.1/24", "10.78.0.2/24"),
}


def ip(*args):
    subprocess.run(["ip", *args], check=True, timeout=5)


def launch(stack, command, **options):
    process = stack.enter_context(subprocess.Popen(command, text=True, **options))
    stack.callback(process.terminate)
    return process


def network_namespaces(lab, roles):
    router = f"nm-{uuid4().hex[:10]}"
    endpoints = {role: f"nm-{uuid4().hex[:10]}" for role in roles}
    for namespace in (router, *endpoints.values()):
        ip("netns", "add", namespace)
        lab.callback(ip, "netns", "delete", namespace)
    for role, endpoint in endpoints.items():
        interface, gateway, address = NETWORKS[role]
        ip("-n", router, "link", "add", interface, "type", "veth",
           "peer", "name", "eth0", "netns", endpoint)
        ip("-n", router, "address", "add", gateway, "dev", interface)
        ip("-n", router, "link", "set", interface, "up")
        ip("-n", endpoint, "address", "add", address, "dev", "eth0")
        ip("-n", endpoint, "link", "set", "eth0", "up")
        ip("-n", endpoint, "route", "add", "default", "via", gateway.split("/")[0])
    ip("netns", "exec", router, "sysctl", "-qw", "net.ipv4.ip_forward=1")
    return router, endpoints


def lab_event(run_id, step, **data):
    print(json.dumps({
        "type": "enforcement-step",
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "step": step,
        **data,
    }), flush=True)
