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
