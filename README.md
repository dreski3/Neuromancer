# Neuromancer

Neuromancer is an EAE Madrid master's thesis (TFM) project for **active LAN protection in short-term rentals and small hotels**. It proposes a local gateway that separates guest Wi-Fi, entertainment devices, and critical equipment such as locks and thermostats. The gateway would block prohibited connections, flag unusual device activity using network metadata, and give staff a checkout report showing what needs attention before the next guest arrives.

The pilot will measure whether a suspicious media device can be contained while guest Wi-Fi and normal lock operation continue. Detection time, false alerts, and service continuity are the main measures. Compromised streaming devices are a documented use case. Dormant on-device AI is an emerging threat scenario for later testing.

The current prototype checks connection summaries and emits JSON events. It accepts synthetic records and can collect a snapshot of selected TCP connections on the Raspberry Pi. The isolated Raspberry Pi lab also detects routed connection attempts and verifies a firewall rule that protects a simulated lock. Physical LAN deployment and turnover reporting are planned pilot work.

## Repository layout

| Path | Purpose |
| --- | --- |
| [`prototype/check_flows.py`](prototype/check_flows.py) | Python CLI and policy evaluation logic. |
| [`prototype/read_socket_flows.py`](prototype/read_socket_flows.py) | Linux collector for selected established IPv4 TCP sockets on the local machine. |
| [`prototype/read_transit_flows.py`](prototype/read_transit_flows.py) | Observes initial IPv4 TCP connections at a Linux router interface. |
| [`prototype/tests/test_transit_flows.py`](prototype/tests/test_transit_flows.py) | Routed detection and firewall enforcement tests in separate Linux network namespaces. |
| [`prototype/tests/test_socket_flows.py`](prototype/tests/test_socket_flows.py) | Linux smoke test using real loopback connections. |
| [`prototype/policy.json`](prototype/policy.json) | Allowed destinations by device and the large-transfer threshold. |
| [`prototype/sample-flows.jsonl`](prototype/sample-flows.jsonl) | Three synthetic connection records used for the smoke test. |
| [`prototype/lab_workloads.py`](prototype/lab_workloads.py) | Local media download and authenticated lock workloads for the isolated lab. |
| [`prototype/read_firewall_evidence.py`](prototype/read_firewall_evidence.py) | Reads named packet and byte counters directly from nftables. |
| [`prototype/tests/test_workload_enforcement.py`](prototype/tests/test_workload_enforcement.py) | Verifies containment, service continuity, quarantine, and recovery with HTTP workloads. |
| [`prototype/serve_lab.py`](prototype/serve_lab.py) | Local dashboard server that forwards lab events to the browser. |
| [`apartment-kit-simulation.html`](apartment-kit-simulation.html) | Live firewall dashboard and incident walkthrough. |
| [`apartment-renderer.js`](apartment-renderer.js) | Three.js apartment viewer, device selection, and event paths. |
| [`assets/apartment.blend`](assets/apartment.blend) | Editable Blender apartment with named device anchors. |
| [`assets/apartment.glb`](assets/apartment.glb) | Browser model exported from Blender. |
| [`scripts/build_overview_pdf.py`](scripts/build_overview_pdf.py) | Generates the thesis overview PDF using the floor plan in [`figures/`](figures/). |

## Test the detector

Run from the repository root on the Mac or Raspberry Pi. Python 3 is the only requirement for the detector.

```sh
python3 prototype/check_flows.py prototype/policy.json prototype/sample-flows.jsonl
```

The command should print **two JSON lines**, in fixture order:

| Fixture | Expected result |
| --- | --- |
| Ordinary connection to the approved media service | No event |
| Large transfer to the approved media service | `info` with reason `large_allowed_transfer` |
| Connection from the media device to the simulated lock | `alert` with reason `destination_not_allowed` |

To exercise the same policy with your own synthetic data, pass a different JSON Lines file as the second argument. Each line is a connection summary with `timestamp`, `source`, `destination`, and `bytes`. Device and destination labels must match the policy for the intended test.

To try the original scenario, open `apartment-kit-simulation.html` and select **Incident walkthrough**.

## Test live detection on the Pi

From the repository root on the Pi, run the Linux smoke test. It uses the installed `ss` command from iproute2 and creates two temporary loopback connections. The test checks the byte counts and verifies that only the simulated lock produces an alert.

```sh
python3 -m unittest discover -s prototype/tests -v
```

For a manual test, run a benign client against test services you control on the Pi and keep the connections open while you take a snapshot. Replace the example addresses and ports below with the Pi's local IPv4 address, the test client's IPv4 address, and your two test service ports.

```sh
python3 prototype/read_socket_flows.py \
  --local-address 192.0.2.10 --peer-address 192.0.2.20 \
  --source media-device \
  --service 8080=approved-media-service --service 8081=test-lock |
  python3 prototype/check_flows.py prototype/policy.json -
```

The collector reads kernel socket metadata, including bytes received by the Pi. It takes a single snapshot, so it can miss connections that have already closed. Its coverage is limited to TCP connections terminating on the Pi at the specified ports. Observing traffic between other LAN devices will require a router log feed or a capture point with access to that traffic.

## Test traffic forwarded through the Pi

On the Pi, run the routed lab with Python 3, iproute2 and nftables. Root access is used to create temporary network namespaces connected by virtual Ethernet. Forwarding and firewall rules are configured inside the router namespace. The physical LAN interfaces and host routing remain outside the lab.

```sh
sudo python3 -B -m unittest discover -s prototype/tests -p test_transit_flows.py -v
```

- **Passive detection.** Both listening test services reply. The collector observes both TCP connection attempts and the policy checker emits one alert for the simulated lock. It reads IPv4 TCP SYN metadata on one interface and reports transfer size as unknown.
- **Firewall enforcement.** A separate controller namespace is added. An nftables rule rejects the media endpoint's TCP connection to the simulated lock. The rule's named counter must move from zero to one on the rejected attempt and stay at one while the authorized controller reaches the lock. The approved media service must also reply. The test prints a JSON record of all three outcomes and the rule counter.

Both tests remove their virtual network after they finish.

## Test containment under an HTTP workload

Run the following on the Pi from the repository root with Python 3, iproute2 and nftables. The test puts the media client, HTTP server, lock, controller and guest on five separate virtual links to an isolated router namespace.

```sh
sudo python3 -B -m unittest discover -s prototype/tests -p test_workload_enforcement.py -v
```

- Download and verify an 8 MiB payload at a fixed application pace. Run the same transfer again while exercising the lock and guest services.
- Attempt to change the lock state from the media endpoint. The TCP connection must be refused, the Pi's named firewall counter must increase, and the lock's own audit must show zero requests from the media endpoint.
- Use the authorized controller to unlock during the transfer and relock during quarantine. The service audit must confirm both state changes.
- Apply media quarantine, verify that a new media connection is blocked, and confirm the guest service still responds. Remove quarantine and verify media access returns.

The dashboard reports the transfer durations, service audit result, and named firewall counters observed during the test. The paced downloads measure service continuity in this lab. A physical throughput benchmark and testing of open connections during quarantine are separate follow-up tests.

## Watch the Pi lab in the 3D apartment

Run the local dashboard server from the repository root on the Mac. Install the pinned Three.js dependency once with npm. The server serves the JavaScript and the Blender-exported model locally.

```sh
npm ci
python3 prototype/serve_lab.py
```

Open [the dashboard](http://127.0.0.1:8765/) and choose **Run demo** for a staged run. Choose a device to filter its event history or an event to inspect its route. The rejected path stops at the Pi firewall. Opening the HTML file directly uses the simplified canvas view.

For Pi events, open [the live dashboard](http://127.0.0.1:8765/?live=1). In another terminal, run the lab on a Pi with the repository checked out. Replace `user@pi` and the checkout path as needed.

```sh
ssh user@pi 'cd ~/Neuromancer && sudo -n python3 -B -m unittest discover -s prototype/tests -p test_workload_enforcement.py -v' | tee -a .lab-events.jsonl
```

The browser receives events as the Pi verifies each reply or rejection. It displays the latest run and replays the paths in order so closely spaced connections can still be inspected. The dashboard server binds to loopback. Keep the event file append-only while it is running, and use `--events PATH` to select a different file. The 3D positions represent lab roles. The live timestamps and firewall counter come from the test.

## Pilot roadmap

1. **Isolated workload lab.** Repeat the firewall, service continuity and recovery test on the Pi using the recorded HTTP and nftables evidence.
2. **Physical trial.** Put the Pi on an independent test network with separate routed zones and physical clients. Repeat the workload suite and capture throughput and latency independently of the paced HTTP fixture. Verify both IP families if IPv6 is available.
3. **Firmware behavior emulation.** Add a sandboxed device emulator for one representative firmware image that can be used in the lab. Capture normal startup, discovery, update checks, reconnects and reset behavior to test the detector against realistic device lifecycles.

## Edit the Blender apartment

Open `assets/apartment.blend` in Blender. Collections group the shell, living room, entry, adjacent rooms, and lab devices. The five empties named `anchor_*` map the lab roles to positions in the GLB. Keep their names when moving devices. Export the scene as **glTF Binary (.glb)** to `assets/apartment.glb` to update the browser view.

To regenerate the initial model from its source script, run the following from the repository root on a Mac with Blender in Applications. This rebuilds both model files.

```sh
/Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 --python scripts/build_apartment_model.py
```

## Thesis materials

- [Project overview and implementation plan (PDF)](IoT-Security-Kit-Against-Sleeper-AI-Agents.pdf)
- [Cybersecurity evidence compendium](cybersecurity-evidence-compendium.md)
- [Editable project overview](iot-security-kit-ai-sleeper-agents-overview.md)
- [Apartment simulation](apartment-kit-simulation.html), which can be opened locally in a browser

To rebuild the PDF on macOS, install the dependencies in a virtual environment and run the generator from the repository root. The builder uses system Avenir and Charter fonts and the checked-in floor plan.

```sh
python3 -m venv .venv-pdf
.venv-pdf/bin/python -m pip install matplotlib fonttools pillow reportlab
.venv-pdf/bin/python scripts/build_overview_pdf.py
```
