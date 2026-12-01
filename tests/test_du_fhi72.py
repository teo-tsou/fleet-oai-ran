#!/usr/bin/env python3
"""The O-RAN 7.2 DU chart (du-fhi72, 2026-12-01): its configuration is OAI v3.0.0's Benetel 550 DU file with only the
placeholders tools/derive-conf.py says (re-derived from OAI's file when it is given, else from the committed copy); the
chart renders every deploy setting into it (4x4 and 2x2, 100/60/40 MHz, the PRACH offset or OAI's default), refuses a
value that is not of its type (no line, quote or word reaches the configuration or a manifest), gives the VF to exactly
the DU pod (one unit of the device plugin's resource, the host-device attachment of that resource), the DU is
Guaranteed with whole CPUs, 1 GiB pages and no privilege beyond OAI CI's plus NET_RAW and NET_ADMIN; and start.sh,
RUN against a fake worker, lays the DU's threads on its own cores, takes the plugin's VF and refuses in words when a
piece is missing.

    python3 tests/test_du_fhi72.py [<OAI v3.0.0 ci-scripts/conf_files dir>]     (helm on PATH for the chart checks)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
CHART = os.path.join(REPO, "du-fhi72", "chart")
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + (f"  [{str(detail)[:600]}]" if detail and not ok else ""))
    fails += 0 if ok else 1


conf = open(os.path.join(CHART, "conf", "gnb.conf")).read()
holes = set(re.findall(r"@[A-Z0-9_]+@", conf))
RUNTIME = {"@VF_PCI@", "@SYSTEM_CORE@", "@IO_CORE@", "@WORKER_CORE@", "@RU_CORE@", "@L1_RX_CORE@", "@L1_TX_CORE@"}
check("the configuration's placeholders: the deploy's settings and the DU's start", holes == RUNTIME | {
    "@MCC@", "@MNC@", "@MNC_LENGTH@", "@SST@", "@SD@", "@TAC@", "@DU_ID@", "@ANTENNAS@", "@PDSCH_N1@", "@SSB_ARFCN@",
    "@POINTA_ARFCN@", "@BAND@", "@PRBS@", "@BWP_RIV@", "@CORESET0@", "@RU_MAC@", "@MTU@", "@PRACH_CONFIG@"}, sorted(holes))
check("the accelerator block is gone (LDPC on the CPU); the licence header names the source and its SHA-256",
      "nrLDPC_coding_aal" not in conf and "original sha256 63ea1acacc29baec" in conf and "LicenseRef-CSSL-1.0" in conf)
if len(sys.argv) > 1:
    out = tempfile.mkdtemp()
    subprocess.run([sys.executable, "-I", os.path.join(REPO, "tools", "derive-conf.py"), sys.argv[1], out], check=True,
                   capture_output=True)
    check("re-derived from OAI's own file: byte for byte the committed configuration",
          open(os.path.join(out, "du-fhi72", "chart", "conf", "gnb.conf")).read() == conf)
    shutil.rmtree(out)
else:
    print("SKIP re-derivation: give OAI v3.0.0's ci-scripts/conf_files directory")

HELM = shutil.which("helm")


def render(**settings):
    args = [HELM, "template", "t", CHART]
    for k, v in settings.items():
        args += ["--set-string", f"{k}={v}"]
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def docs(text):
    import yaml
    return [d for d in yaml.safe_load_all(text) if d]


if not HELM:
    print("SKIP the chart checks: helm is not on PATH")
else:
    rc, out = render()
    check("helm template: the defaults render", rc == 0, out[-400:])
    D = docs(out)
    by = {(d["kind"], d["metadata"]["name"]): d for d in D}
    g = by[("ConfigMap", "oai-du-conf")]["data"]["gnb.conf"]
    check("4x4, 100 MHz: 273 resource blocks, BWP 1099, N1 2, 4 antennas, one VF and one RU MAC, no PRACH line",
          "dl_carrierBandwidth                                         = 273;" in g and "= 1099;" in g
          and "pdsch_AntennaPorts_N1 = 2;" in g and "nb_tx          = 4;" in g and 'ru_addr = ("8c:1f:64:d1:11:c0");' in g
          and "prach_config" not in g and "@PRACH_CONFIG@" not in g)
    rest = set(re.findall(r"@[A-Z0-9_]+@", g))
    check("only the start's placeholders are left for start.sh", rest == RUNTIME, sorted(rest))
    rc, out = render(**{"settings.antennas": "2", "settings.bandwidth": "40", "settings.eaxcPrachOffset": "8",
                        "settings.mnc": "001", "settings.band": "77", "platform.mtu": "9000"})
    g2 = next(d for d in docs(out) if d["metadata"]["name"] == "oai-du-conf")["data"]["gnb.conf"] if rc == 0 else ""
    check("2x2, 40 MHz, PRACH offset 8, a 3-digit MNC, band 77, MTU 9000",
          rc == 0 and "= 106;" in g2 and "= 28875;" in g2 and "pdsch_AntennaPorts_N1 = 1;" in g2 and "nb_rx          = 2;" in g2
          and "prach_config = { eAxC_offset = 8; };" in g2 and "mnc = 001; mnc_length = 3;" in g2 and "bands          = [77];" in g2
          and "mtu = 9000;" in g2, out[-400:])
    rc, out = render(**{"settings.bandwidth": "60"})
    check("60 MHz: 162 resource blocks, BWP 31624", rc == 0 and "= 162;" in out and "= 31624;" in out)
    for what, kv in [("a MAC with a quote", {"settings.ruMac": '8c:1f:64:d1:11:c0"; x'}),
                     ("a MAC with a new line", {"settings.ruMac": "8c:1f:64:d1:11:c0\nmtu = 1"}),
                     ("an ARFCN that is a word", {"settings.ssbArfcn": "641280; system_core = 0"}),
                     ("8 antennas", {"settings.antennas": "8"}),
                     ("a PCI address with a word", {"settings.vfPci": "0000:07:00.0 x"}),
                     ("another card's VF (not ConnectX)", {"platform.vfVendor": "8086"}),
                     ("a pool name with a slash", {"platform.pool": "radio/x"}),
                     ("fewer than 8 cores", {"settings.cores": "6"})]:
        rc, out = render(**kv)
        check(f"refused: {what}", rc != 0 and "Error" in out, out[-300:])

    rc, out = render(**{"settings.vfPci": "0000:07:00.0"})
    D = docs(out)
    by = {(d["kind"], d["metadata"]["name"]): d for d in D}
    cfg = json.loads(by[("ConfigMap", "oai-du-fronthaul-plugin")]["data"]["config.json"])
    sel = cfg["resourceList"][0]["selectors"][0]
    check("the device plugin: ConnectX VFs by vendor, device and driver, with their RDMA device; pinned to a PCI "
          "address when one is set", cfg["resourceList"][0]["resourcePrefix"] == "intedge.io"
          and cfg["resourceList"][0]["resourceName"] == "fronthaul_vf" and sel == {
              "vendors": ["15b3"], "devices": ["101e"], "drivers": ["mlx5_core"], "isRdma": True,
              "pciAddresses": ["0000:07:00.0"]}, sel)
    ds = by[("DaemonSet", "oai-du-fronthaul-plugin")]["spec"]["template"]["spec"]
    c = ds["containers"][0]
    check("the plugin: the radio pool only, not privileged, NET_ADMIN only, read-only /sys, no API token, by digest",
          ds["nodeSelector"] == {"intedge.io/pool": "radio"} and c["securityContext"]["privileged"] is False
          and c["securityContext"]["capabilities"] == {"drop": ["ALL"], "add": ["NET_ADMIN"]}
          and any(m["mountPath"] == "/sys" and m.get("readOnly") for m in c["volumeMounts"])
          and ds["automountServiceAccountToken"] is False and "@sha256:" in c["image"], c)
    nad = by[("NetworkAttachmentDefinition", "oai-du-fronthaul")]
    ncfg = json.loads(nad["spec"]["config"])
    check("the attachment: the plugin's resource, host-device (the VF's interface moved into the pod), then its MTU",
          nad["metadata"]["annotations"]["k8s.v1.cni.cncf.io/resourceName"] == "intedge.io/fronthaul_vf"
          and [p["type"] for p in ncfg["plugins"]] == ["host-device", "tuning"] and ncfg["plugins"][1]["mtu"] == 9216
          and "device" not in ncfg["plugins"][0] and "pciBusID" not in ncfg["plugins"][0], ncfg)
    dep = by[("Deployment", "oai-du")]["spec"]["template"]
    du = dep["spec"]["containers"][0]
    r = du["resources"]
    check("the DU: Guaranteed with whole CPUs (requests = limits), 10 GiB of 1 GiB pages, ONE VF",
          r["requests"] == r["limits"] and r["requests"]["cpu"] == "12" and r["requests"]["hugepages-1Gi"] == "10Gi"
          and r["requests"]["intedge.io/fronthaul_vf"] == "1", r)
    sc = du["securityContext"]
    check("the DU's privileges: OAI CI's IPC_LOCK and SYS_NICE, plus NET_RAW and NET_ADMIN; nothing privileged, no host "
          "path, no host network, no API token", sc["capabilities"] == {"drop": ["ALL"], "add": ["IPC_LOCK", "SYS_NICE",
                                                                                                 "NET_RAW", "NET_ADMIN"]}
          and not sc.get("privileged") and sc["allowPrivilegeEscalation"] is False and sc["readOnlyRootFilesystem"] is True
          and not dep["spec"].get("hostNetwork") and not any("hostPath" in v for v in dep["spec"]["volumes"])
          and dep["spec"]["automountServiceAccountToken"] is False, sc)
    check("the DU: the fronthaul attachment as fh0, the radio pool, the radio taint tolerated, 1 GiB pages mounted",
          json.loads(dep["metadata"]["annotations"]["k8s.v1.cni.cncf.io/networks"]) == [{"name": "oai-du-fronthaul",
                                                                                         "interface": "fh0"}]
          and dep["spec"]["nodeSelector"] == {"intedge.io/pool": "radio"}
          and {"key": "intedge.io/radio", "operator": "Exists", "effect": "NoSchedule"} in dep["spec"]["tolerations"]
          and any(v.get("emptyDir", {}).get("medium") == "HugePages-1Gi" for v in dep["spec"]["volumes"]))
    np_ = by[("NetworkPolicy", "oai-du")]["spec"]
    check("its NetworkPolicy admits F1-U only", np_["ingress"] == [{"ports": [{"port": 2153, "protocol": "UDP"}]}])
    fleet = open(os.path.join(REPO, "du-fhi72", "fleet.yaml")).read()
    keys = set(re.findall(r"ie_set_oai_du_fhi72_([a-z_]+) \| quote", fleet))
    check("fleet.yaml reads every setting and platform value, each quoted", keys == {
        "ru_mac", "antennas", "bandwidth", "numerology", "band", "ssb_arfcn", "pointa_arfcn", "coreset_zero",
        "eaxc_prach_offset", "mcc", "mnc", "tac", "du_id", "cores", "vf_pci", "vf_vendor", "vf_device", "mtu", "pool"},
        sorted(keys))

    # ── start.sh, RUN against a fake worker ──
    start = by[("ConfigMap", "oai-du-conf")]["data"]["start.sh"]
    gconf = by[("ConfigMap", "oai-du-conf")]["data"]["gnb.conf"]

    def run_start(cpus, vf="0000:07:00.0", rdma=True, huge=True, cores="12"):
        d = tempfile.mkdtemp()
        os.makedirs(f"{d}/conf"); os.makedirs(f"{d}/run"); os.makedirs(f"{d}/sys/{vf}"); os.makedirs(f"{d}/ib")
        open(f"{d}/conf/gnb.conf", "w").write(gconf)
        open(f"{d}/status", "w").write(f"Name:\tbash\nCpus_allowed_list:\t{cpus}\n")
        open(f"{d}/mounts", "w").write("hugetlbfs /dev/hugepages hugetlbfs rw,pagesize=1024M 0 0\n" if huge else "")
        if rdma:
            open(f"{d}/ib/uverbs0", "w").close()
        s = (start.replace("/proc/self/status", f"{d}/status").replace("/sys/bus/pci/devices", f"{d}/sys")
             .replace("/dev/infiniband", f"{d}/ib").replace("/proc/mounts", f"{d}/mounts")
             .replace("/conf/gnb.conf", f"{d}/conf/gnb.conf").replace("/run/oai", f"{d}/run")
             .replace("sleep 30", "true").replace("exec /opt/oai-gnb/bin/nr-softmodem", "echo nr-softmodem")
             .replace('getent ahostsv4 "$1"', 'echo "10.43.0.9 $1"'))
        env = dict(os.environ, F1C_HOST="f1c.upstream.svc.cluster.local", POD_IP="10.42.0.7", DU_CORES=cores,
                   PCIDEVICE_INTEDGE_IO_FRONTHAUL_VF=vf)
        p = subprocess.run(["bash", "-c", s], capture_output=True, text=True, env=env)
        conf_out = open(f"{d}/run/gnb.conf").read() if os.path.exists(f"{d}/run/gnb.conf") else ""
        shutil.rmtree(d)
        return p.returncode, p.stdout + p.stderr, conf_out

    rc, out, c = run_start("2-13")
    check("start: the DU's threads on its own vCPUs (system 2, io 3, worker 4, ru 5, L1 6/7), the rest a thread pool",
          rc == 0 and "system_core = 2;" in c and "io_core = 3;" in c and "worker_cores = (4);" in c and "ru_thread_core = 5;" in c
          and "L1_rx_thread_core = 6;" in c and "L1_tx_thread_core = 7;" in c and "--thread-pool 8,9,10,11,12,13" in out, out)
    check("start: the plugin's VF, F1-C to the binding's address, this pod's address; nothing left unfilled",
          'dpdk_devices = ("0000:07:00.0");' in c and "remote_n_address 10.43.0.9" in out and "local_n_address 10.42.0.7" in out
          and not re.search(r"@[A-Z0-9_]+@", c), out)
    rc, out, c = run_start("2,4,6,8-12")
    check("start: a CPU list with gaps", rc == 0 and "system_core = 2;" in c and "--thread-pool 11,12" in out, out)
    for what, kw, words in [("a shared-core worker (all 16 vCPUs, 12 asked)", {"cpus": "0-15"}, "no static CPU manager"),
                            ("fewer than 8 vCPUs", {"cpus": "2-7", "cores": "6"}, "at least 8 whole vCPUs"),
                            ("no VF from the plugin", {"cpus": "2-13", "vf": ""}, "no fronthaul VF"),
                            ("a VF value that is not a PCI address", {"cpus": "2-13", "vf": "0000:07:00.0;x"}, "no fronthaul VF"),
                            ("no RDMA device", {"cpus": "2-13", "rdma": False}, "mlx5_ib and ib_uverbs"),
                            ("no 1 GiB pages", {"cpus": "2-13", "huge": False}, "no 1 GiB hugepages")]:
        rc, out, c = run_start(**kw)
        check(f"start refuses in words: {what}", rc != 0 and words in out and "nr-softmodem -O" not in out, out[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
