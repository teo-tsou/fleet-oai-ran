#!/usr/bin/env python3
"""The CSSL v1.0 obligations of the files this repository redistributes (section 5): the licence's text ships with them,
every modified OAI file says it was changed and points at the licence, NOTICE names them all.
Run: python3 tests/test_licences.py"""
import glob, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    cond or FAILS.append(name)


lic = os.path.join(ROOT, "LICENSES", "LicenseRef-CSSL-1.0.txt")
text = open(lic).read() if os.path.exists(lic) else ""
check("the licence text ships with the repository (5.1)", "Collaborative Standards Software License v1.0" in text
      and "5. Redistribution" in text)
confs = sorted(glob.glob(os.path.join(ROOT, "*", "chart", "conf", "*.conf")))
check("five modified OAI configurations (du-fhi72 since 2026-12-01)", len(confs) == 5, confs)
for c in confs:
    head = open(c).read(1200)
    rel = os.path.relpath(c, ROOT)
    check(f"{rel}: marked modified, with what changed and the original's SHA-256 (5.2)",
          head.startswith("# MODIFIED by fleet-oai-ran") and "original sha256" in head and "changed:" in head)
    check(f"{rel}: points at the licence text and keeps OAI's SPDX line (5.3)",
          "LICENSES/LicenseRef-CSSL-1.0.txt" in head and "SPDX-License-Identifier: LicenseRef-CSSL-1.0" in head)
notice = open(os.path.join(ROOT, "NOTICE")).read()
check("NOTICE names every modified file and the licence file",
      all(os.path.relpath(c, ROOT) in notice for c in confs) and "LICENSES/LicenseRef-CSSL-1.0.txt" in notice)
check("NOTICE states the patent terms (3.1 research, 3.2 FRAND) and the images' third-party licences",
      "3.1" in notice and "FRAND" in notice and "GPL" in notice)
print(f"\n{'FAILED: ' + ', '.join(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
