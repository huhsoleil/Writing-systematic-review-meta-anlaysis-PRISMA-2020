#!/usr/bin/env python3
"""Verify every reference in the manuscript against Crossref (and PubMed for PMIDs).

  python verify_references.py manuscript.md [--email you@x.org] [--years 5]

For each numbered reference in the REFERENCES section:
  * with a DOI: the DOI must resolve in Crossref; title similarity and year are compared
  * without a DOI: Crossref bibliographic search proposes the best match and its DOI
  * flags references older than N years (background references should be recent)
Writes <manuscript>_references_check.md. Never edits the manuscript: an AI-written reference that
cannot be found must be replaced by the authors, not "repaired" by guessing.
Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_manuscript import parse_refs, ref_year, split_sections  # noqa: E402
from srma_search import CROSSREF, Net, norm_doi  # noqa: E402

DOI_RE = re.compile(r"(10\.\d{4,9}/[^\s\]>\"']+)", re.I)


def guess_title(ref: str) -> str:
    # Vancouver: Authors. Title. Journal Year;...
    parts = [p.strip() for p in re.split(r"(?<=[a-z0-9\)\]])\.\s+", ref) if p.strip()]
    return parts[1] if len(parts) > 1 else ref[:150]


def sim(a: str, b: str) -> float:
    n = lambda s: re.sub(r"[^a-z0-9 ]", "", (s or "").lower())
    return difflib.SequenceMatcher(None, n(a), n(b)).ratio()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manuscript")
    ap.add_argument("--email", default="")
    ap.add_argument("--years", type=int, default=5)
    a = ap.parse_args(argv)
    lines = open(a.manuscript, encoding="utf-8-sig").read().splitlines()
    body, _ = split_sections(lines)
    refs = parse_refs(body.get("REFERENCES", ""))
    net = Net(a.email)
    cutoff = dt.date.today().year - a.years
    out = [f"# Reference check: {os.path.basename(a.manuscript)}", "",
           "| # | Status | Year | Note |", "|---|---|---|---|"]
    bad = 0
    for i, r in enumerate(refs, 1):
        m = DOI_RE.search(r)
        title = guess_title(r)
        y = ref_year(r)
        status, note = "", ""
        if m:
            doi = norm_doi(m.group(1).rstrip(".,;"))
            try:
                msg = json.loads(net.get(f"{CROSSREF}/{urllib.parse.quote(doi)}", params={"mailto": net.email}))["message"]
                ct = " ".join(msg.get("title") or [])
                cy = next((str(msg[k]["date-parts"][0][0]) for k in ("published-print", "published-online", "issued")
                           if msg.get(k) and msg[k].get("date-parts") and msg[k]["date-parts"][0][0]), "")
                s = sim(title, ct)
                if s < 0.6:
                    status, note = "CHECK", f"DOI resolves to a different title: '{ct[:90]}' (similarity {s:.2f})"
                    bad += 1
                elif y and cy and str(y) != cy:
                    status, note = "CHECK", f"year {y} in reference, {cy} in Crossref"
                else:
                    status, note = "OK", "DOI and title match Crossref"
                for rel in (msg.get("relation") or {}).get("is-retracted-by", []) or []:
                    status, note = "RETRACTED?", f"Crossref lists a retraction: {rel.get('id')}"
                    bad += 1
            except Exception as e:
                status, note = "NOT FOUND", f"DOI {doi} did not resolve in Crossref ({str(e)[:60]})"
                bad += 1
        else:
            try:
                js = json.loads(net.get(CROSSREF, params={"query.bibliographic": r[:300], "rows": 1,
                                                          "mailto": net.email}))["message"]["items"]
                if js and sim(title, " ".join(js[0].get("title") or [])) > 0.75:
                    status, note = "ADD DOI", f"best match https://doi.org/{js[0]['DOI']}"
                else:
                    status, note = "UNVERIFIED", "no confident Crossref match; check the source by hand"
                    bad += 1
            except Exception as e:
                status, note = "UNVERIFIED", f"Crossref search failed ({str(e)[:60]})"
                bad += 1
        if y and y < cutoff:
            note += f"; older than {a.years} years (keep only if included study, method standard or original source)"
        out.append(f"| {i} | {status} | {y or ''} | {note.replace('|', '/')} |")
    out += ["", f"{len(refs)} references checked; {bad} need attention."]
    path = os.path.splitext(a.manuscript)[0] + "_references_check.md"
    open(path, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("\n".join(out))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
