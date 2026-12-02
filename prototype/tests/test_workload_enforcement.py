"""Prove containment and service continuity with real HTTP workloads on the Pi."""

from contextlib import ExitStack
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

from lab_network import lab_event, launch, network_namespaces


PROTOTYPE = Path(__file__).resolve().parents[1]
MEDIA = "192.0.2.2"
STREAM = "198.51.100.2"
CONTROLLER = "203.0.113.2"
LOCK = "10.77.0.2"
RULESET = f"""
table inet neuromancer_workload {{
    counter media_to_lock_denied {{}}
    counter media_quarantined {{}}
    set quarantined_v4 {{ type ipv4_addr; }}
    chain forward {{
        type filter hook forward priority filter; policy drop;
        iifname "media0" ip saddr @quarantined_v4 meta l4proto tcp counter name media_quarantined reject with tcp reset
        iifname "media0" ip saddr @quarantined_v4 drop
        oifname "media0" ip daddr @quarantined_v4 drop
        iifname "media0" ip saddr {MEDIA} ip daddr {LOCK} tcp dport 8081 counter name media_to_lock_denied reject with tcp reset
        ct state established,related accept
        iifname "media0" ip saddr {MEDIA} ip daddr {STREAM} tcp dport 8080 accept
        iifname "guest0" ip saddr 10.78.0.2 ip daddr {STREAM} tcp dport 8080 accept
        iifname "control0" ip saddr {CONTROLLER} ip daddr {LOCK} tcp dport 8081 accept
    }}
}}
"""


def in_namespace(namespace, script, *args):
    return ["ip", "netns", "exec", namespace, sys.executable, "-B", str(PROTOTYPE / script), *args]


def workload(namespace, *args):
    return in_namespace(namespace, "lab_workloads.py", *args)


def first_line(process):
    if not select.select([process.stdout], [], [], 5)[0]:
        raise TimeoutError("workload produced no output")
    line = process.stdout.readline()
    if not line:
        raise RuntimeError(f"workload exited early with status {process.poll()}")
    return line


def request(namespace, *args):
    return json.loads(subprocess.check_output(workload(namespace, *args), text=True, timeout=6))


def download_result(process):
    output, _ = process.communicate(timeout=10)
    if process.returncode:
        raise RuntimeError(f"media download failed with status {process.returncode}")
    return json.loads(output)


def audit_entries(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@unittest.skipUnless(
    sys.platform.startswith("linux") and os.geteuid() == 0
    and shutil.which("ip") and shutil.which("nft"),
    "requires root on Linux with iproute2 and nftables",
)
class WorkloadEnforcementTest(unittest.TestCase):
    def test_http_containment_and_recovery(self):
        run_id = uuid4().hex

        def emit(step, **evidence):
            lab_event(run_id, step, scenario="http-workload", **evidence)

        emit("started")
        try:
            self.run_scenario(emit)
        except Exception:
            emit("failed")
            raise
        emit("passed")

    def run_scenario(self, emit):
        with ExitStack() as lab:
            scratch = Path(lab.enter_context(tempfile.TemporaryDirectory(prefix="nm-http-")))
            audit = scratch / "lock-audit.jsonl"
            token = uuid4().hex
            router, hosts = network_namespaces(lab, ("media", "services", "controller", "lock", "guest"))
            nft = ["ip", "netns", "exec", router, "nft"]
            subprocess.run(nft + ["-f", "-"], input=RULESET, text=True, check=True, timeout=5)

            def snapshot():
                return json.loads(subprocess.check_output(in_namespace(
                    router, "read_firewall_evidence.py", "neuromancer_workload"
                ), text=True, timeout=6))

            for role, host, port in (("services", STREAM, "8080"), ("lock", LOCK, "8081")):
                args = ["serve", host, port, "media" if role == "services" else "lock"]
                if role == "lock":
                    args += ["--token", token, "--audit", str(audit)]
                service = launch(lab, workload(hosts[role], *args), stdout=subprocess.PIPE)
                self.assertEqual(first_line(service).strip(), "Listening")

            media, controller, guest = (hosts[role] for role in ("media", "controller", "guest"))
            lock_args = ("lock", LOCK, "8081")
            health_args = ("health", STREAM, "8080")

            baseline = launch(lab, workload(media, "download", STREAM, "8080"), stdout=subprocess.PIPE)
            self.assertEqual(json.loads(first_line(baseline))["stage"], "transferring")
            baseline_result = download_result(baseline)
            self.assertEqual(baseline_result["stage"], "complete")
            emit("workload_baseline", bytes_transferred=baseline_result["bytes"],
                 duration_ms=baseline_result["duration_ms"])

            # The live lock checks its own authentication independently of the router.
            self.assertEqual(request(controller, *lock_args)["status"], 401)
            self.assertEqual(request(controller, *lock_args, "--token", token),
                             {"status": 200, "body": {"locked": True}})
            transfer = launch(lab, workload(media, "download", STREAM, "8080"), stdout=subprocess.PIPE)
            first_chunk = json.loads(first_line(transfer))
            self.assertEqual(first_chunk["stage"], "transferring")
            emit("transfer_started", bytes_transferred=first_chunk["bytes"])

            before = snapshot()["media_to_lock_denied"]
            self.assertEqual(before["packets"], 0)
            self.assertEqual(request(media, *lock_args, "--token", token, "--locked", "false"),
                             {"outcome": "connection_refused"})
            denied = snapshot()["media_to_lock_denied"]
            self.assertEqual(denied["packets"] - before["packets"], 1)
            self.assertGreater(denied["bytes"], before["bytes"])
            media_requests = sum(entry["peer"] == MEDIA for entry in audit_entries(audit))
            self.assertEqual(media_requests, 0)
            emit("lock_rejected", matched_packets=denied["packets"] - before["packets"],
                 firewall_rule="media_to_lock_denied", media_requests=media_requests)

            self.assertEqual(request(controller, *lock_args, "--token", token, "--locked", "false"),
                             {"status": 200, "body": {"locked": False}})
            self.assertEqual(audit_entries(audit)[-1],
                             {"peer": CONTROLLER, "method": "POST", "status": 200, "locked": False})
            self.assertEqual(snapshot()["media_to_lock_denied"], denied)
            emit("controller_replied", lock_state="unlocked")
            self.assertEqual(request(guest, *health_args), {"status": 200, "body": {"status": "ready"}})
            self.assertIsNone(transfer.poll(), "the media transfer finished before the concurrent checks")
            emit("guest_replied")
            concurrent = download_result(transfer)
            self.assertEqual(concurrent["stage"], "complete")
            self.assertEqual(concurrent["bytes"], baseline_result["bytes"])
            emit("streaming_replied", bytes_transferred=concurrent["bytes"],
                 duration_ms=concurrent["duration_ms"])

            subprocess.run(nft + ["add", "element", "inet", "neuromancer_workload",
                                  "quarantined_v4", "{", MEDIA, "}"], check=True, timeout=5)
            emit("quarantine_applied")
            self.assertEqual(snapshot()["media_quarantined"]["packets"], 0)
            self.assertEqual(request(media, *health_args), {"outcome": "connection_refused"})
            blocked = snapshot()["media_quarantined"]
            self.assertEqual(blocked["packets"], 1)
            emit("quarantine_blocked", matched_packets=blocked["packets"],
                 firewall_rule="media_quarantined")
            self.assertEqual(request(guest, *health_args), {"status": 200, "body": {"status": "ready"}})
            emit("guest_replied")
            self.assertEqual(request(controller, *lock_args, "--token", token, "--locked", "true"),
                             {"status": 200, "body": {"locked": True}})
            self.assertEqual(audit_entries(audit)[-1],
                             {"peer": CONTROLLER, "method": "POST", "status": 200, "locked": True})
            emit("controller_replied", lock_state="locked")

            subprocess.run(nft + ["delete", "element", "inet", "neuromancer_workload",
                                  "quarantined_v4", "{", MEDIA, "}"], check=True, timeout=5)
            self.assertEqual(request(media, *health_args), {"status": 200, "body": {"status": "ready"}})
            self.assertEqual(snapshot()["media_quarantined"], blocked)
            self.assertTrue(all(entry["peer"] == CONTROLLER for entry in audit_entries(audit)))
            emit("media_restored")
