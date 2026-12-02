"""Exercise routed traffic inside isolated Linux network namespaces as root."""

from contextlib import ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import unittest
from uuid import uuid4


PROTOTYPE = Path(__file__).resolve().parents[1]

SERVER = """
from contextlib import ExitStack
import socket

with ExitStack() as listeners:
    endpoints = []
    for port in (8080, 8081):
        server = listeners.enter_context(socket.socket())
        server.bind(("198.51.100.2", port))
        server.listen(1)
        server.settimeout(5)
        endpoints.append(server)
    print("Listening", flush=True)
    for server in endpoints:
        connection, _ = server.accept()
        with connection:
            connection.sendall(b"ok")
"""

CLIENT = """
import socket
import sys
for port in map(int, sys.argv[1:]):
    with socket.create_connection(("198.51.100.2", port), timeout=2) as connection:
        if connection.recv(2, socket.MSG_WAITALL) != b"ok":
            raise RuntimeError(f"missing reply from test service on port {port}")
"""


def ip(*args):
    subprocess.run(["ip", *args], check=True, timeout=5)


def launch(stack, command, **options):
    process = stack.enter_context(subprocess.Popen(command, text=True, **options))
    stack.callback(process.terminate)
    return process


def build_lab(lab, include_controller=False):
    media, router, services, controller = [f"nm-{uuid4().hex[:10]}" for _ in range(4)]
    endpoints = [
        (media, "media0", "192.0.2.1/24", "192.0.2.2/24"),
        (services, "services0", "198.51.100.1/24", "198.51.100.2/24"),
    ]
    if include_controller:
        endpoints.append((controller, "control0", "203.0.113.1/24", "203.0.113.2/24"))
    for namespace in (router, *(endpoint[0] for endpoint in endpoints)):
        ip("netns", "add", namespace)
        lab.callback(ip, "netns", "delete", namespace)
    for endpoint, interface, gateway, address in endpoints:
        ip("-n", router, "link", "add", interface, "type", "veth",
           "peer", "name", "eth0", "netns", endpoint)
        ip("-n", router, "address", "add", gateway, "dev", interface)
        ip("-n", router, "link", "set", interface, "up")
        ip("-n", endpoint, "address", "add", address, "dev", "eth0")
        ip("-n", endpoint, "link", "set", "eth0", "up")
        ip("-n", endpoint, "route", "add", "default", "via", gateway.split("/")[0])
    ip("netns", "exec", router, "sysctl", "-qw", "net.ipv4.ip_forward=1")
    return media, router, services, controller


def start_server(lab, namespace):
    server = launch(lab, ["ip", "netns", "exec", namespace, sys.executable,
                          "-c", SERVER], stdout=subprocess.PIPE)
    if not select.select([server.stdout], [], [], 5)[0]:
        raise TimeoutError("test services did not become ready")
    if server.stdout.readline().strip() != "Listening":
        raise RuntimeError("test services exited before listening")
    return server


def lab_event(run_id, step, **data):
    print(json.dumps({
        "type": "enforcement-step",
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "step": step,
        **data,
    }), flush=True)


@unittest.skipUnless(
    sys.platform.startswith("linux") and os.geteuid() == 0 and shutil.which("ip"),
    "requires root on Linux with iproute2",
)
class TransitFlowsTest(unittest.TestCase):
    def test_routed_connections(self):
        with ExitStack() as lab:
            media, router, services, _ = build_lab(lab)
            server = start_server(lab, services)
            reader = launch(lab, [
                "ip", "netns", "exec", router, sys.executable, "-B",
                str(PROTOTYPE / "read_transit_flows.py"),
                "--interface", "media0", "--peer-address", "192.0.2.2",
                "--destination-address", "198.51.100.2", "--source", "media-device",
                "--service", "8080=approved-media-service", "--service", "8081=test-lock",
                "--seconds", "3",
            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertTrue(select.select([reader.stderr], [], [], 5)[0])
            self.assertEqual(reader.stderr.readline().strip(), "Listening")
            ip("netns", "exec", media, sys.executable, "-c", CLIENT, "8080", "8081")
            self.assertEqual(server.wait(timeout=5), 0)
            records, errors = reader.communicate(timeout=5)
            self.assertEqual(reader.returncode, 0, errors)

        self.assertEqual([json.loads(line)["destination"] for line in records.splitlines()],
                         ["approved-media-service", "test-lock"])
        alerts = subprocess.check_output([
            sys.executable, str(PROTOTYPE / "check_flows.py"),
            str(PROTOTYPE / "policy.json"), "-",
        ], input=records, text=True, timeout=5)
        alert = json.loads(alerts)
        self.assertEqual(alert["reason"], "destination_not_allowed")
        self.assertEqual(alert["destination"], "test-lock")
        self.assertIsNone(alert["bytes"])


    @unittest.skipUnless(shutil.which("nft"), "requires nftables")
    def test_isolated_firewall_enforcement(self):
        run_id = uuid4().hex
        lab_event(run_id, "started")
        try:
            self.verify_firewall_enforcement(run_id)
        except Exception:
            lab_event(run_id, "failed")
            raise
        lab_event(run_id, "passed")

    def verify_firewall_enforcement(self, run_id):
        with ExitStack() as lab:
            media, router, services, controller = build_lab(lab, include_controller=True)
            nft = ["ip", "netns", "exec", router, "nft"]
            subprocess.run(nft + ["-f", "-"], input="""
table ip neuromancer_lab {
    counter media_to_lock_denied {}
    chain forward {
        type filter hook forward priority filter; policy accept;
        ip saddr 192.0.2.2 ip daddr 198.51.100.2 tcp dport 8081 counter name media_to_lock_denied reject with tcp reset
    }
}
""", text=True, check=True, timeout=5)

            def denied_packets():
                output = subprocess.check_output(
                    nft + ["-j", "list", "counter", "ip", "neuromancer_lab", "media_to_lock_denied"],
                    text=True, timeout=5,
                )
                return next(item["counter"]["packets"] for item in json.loads(output)["nftables"]
                            if "counter" in item)

            self.assertEqual(denied_packets(), 0)
            server = start_server(lab, services)
            ip("netns", "exec", media, sys.executable, "-c", CLIENT, "8080")
            self.assertEqual(denied_packets(), 0)
            lab_event(run_id, "streaming_replied")
            ip("netns", "exec", media, sys.executable, "-c", """
import socket
try:
    with socket.create_connection(("198.51.100.2", 8081), timeout=2):
        raise RuntimeError("the media device reached the simulated lock")
except ConnectionRefusedError:
    pass
""")
            self.assertEqual(denied_packets(), 1)
            lab_event(run_id, "lock_rejected", matched_packets=1)
            ip("netns", "exec", controller, sys.executable, "-c", CLIENT, "8081")
            self.assertEqual(server.wait(timeout=5), 0)
            self.assertEqual(denied_packets(), 1)
            lab_event(run_id, "controller_replied")
            print(json.dumps({
                "media_to_streaming": "replied",
                "media_to_lock": "rejected",
                "controller_to_lock": "replied",
                "firewall_rule_counter": "media_to_lock_denied",
                "matched_packets": 1,
            }), flush=True)
