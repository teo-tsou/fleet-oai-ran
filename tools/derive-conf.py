#!/usr/bin/env python3
"""Derive the RAN configurations of fleet-oai-ran from OAI v3.0.0's ci-scripts/conf_files (identical in
gitlab.eurecom.fr/oai/openairinterface5g and github.com/duranta-project/openairinterface5g at tag v3.0.0, commit
6f89078b409e671fa566782f67aae9de52fd55d8). Only the identity changes: the PLMN, the slice and the tracking area become
placeholders the chart fills from its values (the built-in free5GC core's 208/93, slice 1/010203, TAC 1); the UE's SIM
becomes placeholders filled at start from a Kubernetes Secret. Every other line is OAI's, unchanged; addresses are set
at start by command-line overrides (as OAI's own CI does in ci-scripts/yaml_files/5g_rfsimulator_e1).

    derive-conf.py <conf_files dir> <fleet-oai-ran dir>
"""
import hashlib
import os
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
PLMN = re.compile(r"plmn_list\s*=\s*\(\{[^\n]*\}\);")
PLMN_NEW = ("plmn_list = ({ mcc = @MCC@; mnc = @MNC@; mnc_length = @MNC_LENGTH@; "
            "snssaiList = ({ sst = @SST@; sd = @SD@; }) });")
JOBS = [
    ("gnb-cucp.sa.f1.conf", "cu-cp/chart/conf/gnb.conf"),
    ("gnb-cuup.sa.f1.conf", "cu-up/chart/conf/gnb.conf"),
    ("gnb-du.sa.band78.106prb.rfsim.conf", "du-rfsim/chart/conf/gnb.conf"),
    ("nrue.uicc.conf", "du-rfsim/chart/conf/nr-ue.conf"),
]
for name, out in JOBS:
    raw = open(os.path.join(src, name), "rb").read()
    text = raw.decode()
    sha = hashlib.sha256(raw).hexdigest()
    changes = []
    if name.startswith("gnb"):
        text, n = PLMN.subn(PLMN_NEW, text)
        assert n == 1, (name, n)
        text, n = re.subn(r"tracking_area_code\s*=\s*1;", "tracking_area_code  =  @TAC@;", text)
        assert n == 1, (name, n)
        changes.append("plmn_list and tracking_area_code: the core's identity (chart values)")
    else:
        text, n = re.subn(r'imsi = "[0-9]+";', 'imsi = "@IMSI@";', text)
        assert n == 1
        text, n = re.subn(r'key = "[0-9A-Fa-f]+";', 'key = "@KEY@";', text)
        assert n == 1
        text, n = re.subn(r'opc= "[0-9A-Fa-f]+";', 'opc= "@OPC@";', text)
        assert n == 1
        text, n = re.subn(r'pdu_sessions = \(\{ dnn = "oai"; nssai_sst = 1; \}\);',
                          'pdu_sessions = ({ dnn = "@DNN@"; nssai_sst = @SST@; nssai_sd = @SD@; });', text)
        assert n == 1
        changes.append("uicc0 imsi, key, opc (a Secret, at start) and the PDU session's DNN and slice (chart values)")
    head = (f"# MODIFIED by fleet-oai-ran (tools/derive-conf.py) from OpenAirInterface v3.0.0 ci-scripts/conf_files/{name}\n"
            f"#   original sha256 {sha}\n"
            f"#   changed: {'; '.join(changes)}; everything else is OAI's.\n"
            "#   Licence: OAI Collaborative Standards Software License v1.0 (LicenseRef-CSSL-1.0), its text in\n"
            "#   LICENSES/LicenseRef-CSSL-1.0.txt at the root of this repository (see NOTICE).\n")
    os.makedirs(os.path.dirname(os.path.join(dst, out)), exist_ok=True)
    open(os.path.join(dst, out), "w").write(head + text)
    print(f"{out}: from {name} ({sha[:16]})")

# ── the O-RAN 7.2 DU for a Benetel RAN550 (du-fhi72, 2026-12-01) ─────────────────────────────────────────────────────
# OAI's own Benetel 550 DU configuration; the radio values a deploy sets (IntEdge app_settings: the RU's MAC, the
# antennas, the bandwidth, the band and frequencies, CORESET 0, the PRACH eAxC offset, the PLMN, the DU's identity) and
# what the DU's pod learns at start (its whole vCPUs, its VF) become placeholders. The accelerator block (an AccelerComm
# T2 card in OAI's CI) is removed: this DU decodes LDPC on the CPU. Everything else is OAI's.
FHI72 = ("gnb-du.sa.band77.273prb.fhi72.4x4-4L-benetel550.conf", "du-fhi72/chart/conf/gnb.conf")
SUBS = [
    (r"gNB_DU_ID\s*=\s*0xe00;", "gNB_DU_ID =  @DU_ID@;"),
    (r"pdsch_AntennaPorts_N1\s*=\s*2;", "pdsch_AntennaPorts_N1 = @PDSCH_N1@;"),
    (r"pusch_AntennaPorts\s*=\s*4;", "pusch_AntennaPorts    = @ANTENNAS@;"),
    (r"absoluteFrequencySSB\s*=\s*663360;", "absoluteFrequencySSB = @SSB_ARFCN@;"),
    (r"dl_frequencyBand\s*=\s*77;", "dl_frequencyBand     = @BAND@;"),
    (r"dl_absoluteFrequencyPointA\s*=\s*660084;", "dl_absoluteFrequencyPointA = @POINTA_ARFCN@;"),
    (r"dl_carrierBandwidth(\s*)=\s*273;", r"dl_carrierBandwidth\1= @PRBS@;"),
    (r"initialDLBWPlocationAndBandwidth(\s*)=\s*1099;", r"initialDLBWPlocationAndBandwidth\1= @BWP_RIV@;"),
    (r"initialDLBWPcontrolResourceSetZero(\s*)=\s*10;", r"initialDLBWPcontrolResourceSetZero\1= @CORESET0@;"),
    (r"ul_frequencyBand(\s*)=\s*77;", r"ul_frequencyBand\1= @BAND@;"),
    (r"ul_carrierBandwidth(\s*)=\s*273;", r"ul_carrierBandwidth\1= @PRBS@;"),
    (r"initialULBWPlocationAndBandwidth(\s*)=\s*1099;", r"initialULBWPlocationAndBandwidth\1= @BWP_RIV@;"),
    (r"L1_rx_thread_core\s*=\s*10;", "L1_rx_thread_core = @L1_RX_CORE@;"),
    (r"L1_tx_thread_core\s*=\s*11;", "L1_tx_thread_core = @L1_TX_CORE@;"),
    (r"nb_tx\s*=\s*4;", "nb_tx          = @ANTENNAS@;"),
    (r"nb_rx\s*=\s*4;", "nb_rx          = @ANTENNAS@;"),
    (r"bands\s*=\s*\[77\];", "bands          = [@BAND@];"),
    (r"ru_thread_core\s*=\s*12;", "ru_thread_core = @RU_CORE@;"),
    (r'dpdk_devices\s*=\s*\("0000:41:11.0", "0000:41:11.1"\);', 'dpdk_devices = ("@VF_PCI@");'),
    (r"system_core\s*=\s*7;", "system_core = @SYSTEM_CORE@;"),
    (r"io_core\s*=\s*8;", "io_core = @IO_CORE@;"),
    (r"worker_cores\s*=\s*\(9\);", "worker_cores = (@WORKER_CORE@);"),
    (r'ru_addr\s*=\s*\("8c:1f:64:d1:11:c0","8c:1f:64:d1:11:c0"\);', 'ru_addr = ("@RU_MAC@");'),
    (r"mtu\s*=\s*9216;[^\n]*", "mtu = @MTU@;"),
    (r'file_prefix\s*=\s*"fhi_72";', 'file_prefix = "fhi_72";\n  @PRACH_CONFIG@'),
    (r"\nnrLDPC_coding_aal : \{[^}]*\};\n", "\n"),
]
raw = open(os.path.join(src, FHI72[0]), "rb").read()
text, sha = raw.decode(), hashlib.sha256(raw).hexdigest()
text, n = PLMN.subn(PLMN_NEW, text)
assert n == 1, n
text, n = re.subn(r"tracking_area_code\s*=\s*1;", "tracking_area_code  =  @TAC@;", text)
assert n == 1, n
for pat, new in SUBS:
    text, n = re.subn(pat, new, text)
    assert n == 1, (pat, n)
head = (f"# MODIFIED by fleet-oai-ran (tools/derive-conf.py) from OpenAirInterface v3.0.0 ci-scripts/conf_files/{FHI72[0]}\n"
        f"#   original sha256 {sha}\n"
        "#   changed: plmn_list and tracking_area_code (the core's identity), gNB_DU_ID, the antennas, the band, the\n"
        "#   frequencies, the bandwidth and its initial BWPs, CORESET 0, the fronthaul VF, the RU's MAC, the MTU and the\n"
        "#   PRACH eAxC offset (the deploy's settings); the DU's cores (its whole vCPUs, at start); the accelerator block\n"
        "#   removed (LDPC on the CPU); everything else is OAI's.\n"
        "#   Licence: OAI Collaborative Standards Software License v1.0 (LicenseRef-CSSL-1.0), its text in\n"
        "#   LICENSES/LicenseRef-CSSL-1.0.txt at the root of this repository (see NOTICE).\n")
os.makedirs(os.path.dirname(os.path.join(dst, FHI72[1])), exist_ok=True)
open(os.path.join(dst, FHI72[1]), "w").write(head + text)
print(f"{FHI72[1]}: from {FHI72[0]} ({sha[:16]})")
