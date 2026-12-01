# fleet-oai-ran

OpenAirInterface 5G RAN as IntEdge built-in edge apps, split as O-RAN splits it: **CU-CP**, **CU-UP**, **DU**. The 5G
core is the platform's built-in free5GC (`fleet-free5gc-control` and `fleet-free5gc-upf`). One repository, one
directory per app (the catalog pins every app to the same commit and names its directory in `paths`):

| App (catalog id) | Directory | Runs next to | Talks to |
|---|---|---|---|
| `oai-cu-cp` | `cu-cp/` | free5GC control plane (user cluster A) | N2 to the AMF (`amf` binding); serves E1 (`e1`) and F1-C (`f1c`) |
| `oai-cu-up` | `cu-up/` | free5GC UPF (user cluster B) | E1 to the CU-CP (`e1` binding); N3 to the UPF on the local ipvlan; F1-U to the DU |
| `oai-du-rfsim` | `du-rfsim/` | the CU-UP (user cluster B) | F1-C to the CU-CP (`f1c` binding); F1-U to the CU-UP; RF simulator to its test UE |
| `oai-du-fhi72` | `du-fhi72/` | the CU-UP, on a radio pool (user cluster B) | F1-C to the CU-CP (`f1c` binding); F1-U to the CU-UP; the O-RAN 7.2 fronthaul to a Benetel RAN550 over an SR-IOV VF |

Nothing names a cluster, a site or an address: the platform's service bindings resolve `amf`, `e1` and `f1c` to the
producer wherever it runs (another user cluster, another site over the interconnect), and the CU-UP and DU find each
other's F1-U addresses in the E1 and F1 signalling. Full design: IntEdge `docs/edge-apps-oai.md`.

## Source and versions

- OAI **v3.0.0** (tag of gitlab.eurecom.fr/oai/openairinterface5g, the same commit 6f89078b in the
  github.com/duranta-project/openairinterface5g fork). The configurations in `*/chart/conf/` are OAI's
  `ci-scripts/conf_files` at that tag, derived by `tools/derive-conf.py`: the PLMN, slice and tracking area become chart
  values (free5GC's 208/93, SST 1 SD 010203, TAC 1); the test UE's SIM is read from a Secret at start. Every other line
  is OAI's (each file's header names its source and SHA-256). Addresses are command-line overrides, as OAI's CI does.
- Images: the official OAI v3.0.0 release images, by digest (`oai-gnb`, `oai-nr-cuup`, `oai-nr-ue`). They are built by
  OAI from the same tag. Building them on the platform's own pipeline (signed, with an SBOM) is the next step for a
  production site; the Benetel 7.2 DU uses `oai-gnb-fhi72:v3.0.0` (DPDK 22.11.11, xran 11.1.8 "K release").
- Charts: minimal charts of this repository (the official OAI charts run the CU-CP privileged and every pod as root with
  debugging sidecars; these run every RAN function with no capability, as OAI's own CI does, and only the test UE with
  NET_ADMIN, NET_RAW and MKNOD for its tun interface).

## The O-RAN 7.2 DU (du-fhi72, 2026-12-01)

OAI's Benetel 550 DU configuration (`tools/derive-conf.py`), its radio values set at deploy (IntEdge checks them and
writes them as the cluster's Fleet template values, `fleet.yaml`). It runs only on a radio pool: dedicated cores, whole
vCPUs for pods (the worker's static CPU manager), 1 GiB pages for pods, an SR-IOV VF of a ConnectX card on the fronthaul
network, the machine's PTP clock. The chart brings the SR-IOV network device plugin (each VF one unit of
`intedge.io/fronthaul_vf`, with its RDMA device) and a Multus attachment of that resource (host-device: the VF's
interface moves into the DU pod; tuning: its MTU), so the VF reaches exactly the DU pod. DPDK's mlx5 driver keeps the
kernel driver (no vfio in the guest). At start the DU lays its threads on its own vCPUs and refuses in words when a piece
is missing. The DU pod holds OAI CI's IPC_LOCK and SYS_NICE plus NET_RAW and NET_ADMIN (in its own network namespace);
no privileged container, no host path, no host network. The device plugin runs as upstream's least-privilege shape
(NET_ADMIN, the host's /sys read-only, host network). Tests: `python3 tests/test_du_fhi72.py [<OAI conf_files dir>]`.

## Deploy order and restarts

OAI connects N2, E1 and F1-C once, at start, and does not retry. Each RAN pod's liveness probe checks that its SCTP
association is up (CU-CP: N2 to port 38412; CU-UP: E1 to 38462; DU: F1-C to 38472) and the test UE's that its PDU
session interface exists; the kubelet restarts what lost its peer. So the apps can be deployed in any order and recover
on their own when a peer restarts or moves (drill: a CU-CP restart healed in 215 s, UE attached and pinging again).

## Security

- No pod mounts a Kubernetes API token; no privileged container; the CU-CP, CU-UP and simulated DU use no host path
  and run as a non-root user with a read-only root file system and every capability dropped. The O-RAN 7.2 DU and its
  device plugin hold exactly what the hardware needs (section "The O-RAN 7.2 DU" above).
- Each app's NetworkPolicy admits only its RAN interfaces (E1/F1-C on the CU-CP, F1-U on the CU-UP and DU, the RF
  simulator from the app's own UE). N3 rides an ipvlan outside Kubernetes' network policies, on the cluster's own node.
- The test UE's SIM (free5GC's public test keys) is a Secret, rendered at start into a memory-backed file; a real SIM
  never belongs in this repository. Its subscriber (imsi-208930000000004) must be deleted from the core before any
  radio is on air: `ran_status` warns when a DU other than the RF simulator is connected.
- N3 is the node's ipvlan segment: the CU-UP has a required pod affinity to free5GC's UPF pod (same node), and is Ready
  only while N3 reaches the UPF (a GTP-U Echo Request, then the neighbour entry); a broken N3 never reads as healthy.
- `ran_status` returns only plain DU names (`[A-Za-z0-9._-]`, at most 32 characters; others withheld) and at most 16
  DUs: a DU's free text from its F1 Setup never reaches the assistant's model.
- `oai-cu-cp` serves one read-only MCP tool, `ran_status` (`cu-cp/mcp-manifest.json`), from a sidecar that reads only
  the pod's own SCTP associations and the CU-CP's statistics file; no Kubernetes API access. On IntEdge the platform's
  MCP guard sits in front of it.

## Tests

    python3 tests/test_oai_ran_mcp.py      # the MCP server: OAI's file formats, the verdict, HTTP, platform tokens
    python3 tests/test_du_fhi72.py         # the O-RAN 7.2 DU: its configuration, chart and start script
    helm lint cu-cp/chart && helm lint cu-up/chart && helm lint du-rfsim/chart && helm lint du-fhi72/chart

## Licences

The charts and the MCP server: Apache-2.0 (see LICENSE). The configurations under `*/chart/conf/` are modified
OpenAirInterface files under the OAI Collaborative Standards Software License v1.0, whose text is in
`LICENSES/LicenseRef-CSSL-1.0.txt`; each file's header says what changed (see NOTICE). Its patent licence covers study,
testing and research (section 3.1); any other use commits to negotiate FRAND terms for the essential patents (3.2). The
OAI images also hold third-party components under their own licences, GPL among them (NOTICE).
