#!/usr/bin/env python3
"""Retrieve full texts for records that passed title/abstract screening.

  python fetch_fulltext.py WORK/ [--email you@x.org] [--all]

* PMC records: the JATS XML is downloaded with NCBI E-utilities and converted to plain text
  (sections, table captions and table cells kept) -> WORK/fulltext/<record_id>_<PMCID>.xml / .txt
* Other records (KoreaMed Synapse, publisher open access, Crossref links): listed in
  WORK/fulltext/download_list.csv with the URL and the file name to save the PDF under
  (<record_id>.pdf). Put the PDFs in WORK/fulltext/ and run the script again: they are
  detected and converted to text when `pdftotext` (poppler) is installed.
* PDFs the researcher already has (e.g. the 3-5 workshop PDFs) can be dropped into WORK/fulltext/
  with the record_id as the file name.

records.csv is updated: ft_retrieved = yes / no. Records with no retrievable report are later
counted as "Reports not retrieved" in the PRISMA flow.
Standard library only.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srma_search import FIELDS, Net, read_csv, write_csv  # noqa: E402


def jats_to_text(xml_bytes: bytes) -> str:
    root = ET.fromstring(xml_bytes)
    art = root.find(".//article") if root.tag != "article" else root
    if art is None:
        art = root
    out: list[str] = []

    def t(el) -> str:
        return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""

    out.append("TITLE: " + t(art.find(".//article-meta/title-group/article-title")))
    ab = art.find(".//article-meta/abstract")
    if ab is not None:
        out.append("\nABSTRACT\n" + t(ab))
    body = art.find(".//body")
    if body is None:
        out.append("\n[No body text in the PMC XML: this article may not be in the PMC open-access subset. "
                   "Open the PMC page and save the PDF instead.]")
    else:
        def walk(sec, depth=1):
            title = t(sec.find("title"))
            if title:
                out.append("\n" + "#" * min(depth, 4) + " " + title)
            for ch in sec:
                if ch.tag == "p":
                    out.append(t(ch))
                elif ch.tag == "sec":
                    walk(ch, depth + 1)
                elif ch.tag in ("table-wrap", "fig"):
                    out.append(f"\n[{ch.tag.upper()} {t(ch.find('label'))}] {t(ch.find('caption'))}")
                    for tr in ch.iter("tr"):
                        out.append(" | ".join(t(c) for c in tr if c.tag in ("td", "th")))
                elif ch.tag == "list":
                    out.extend("- " + t(li) for li in ch.iter("list-item"))
        for sec in body:
            if sec.tag == "sec":
                walk(sec)
            elif sec.tag == "p":
                out.append(t(sec))
    for tw in art.findall(".//back//table-wrap") + art.findall(".//floats-group//table-wrap"):
        out.append(f"\n[TABLE {t(tw.find('label'))}] {t(tw.find('caption'))}")
        for tr in tw.iter("tr"):
            out.append(" | ".join(t(c) for c in tr if c.tag in ("td", "th")))
    return "\n".join(x for x in out if x is not None) + "\n"


def pdf_to_text(pdf: str) -> str | None:
    if not shutil.which("pdftotext"):
        return None
    txt = pdf[:-4] + ".txt"
    try:
        subprocess.run(["pdftotext", "-layout", pdf, txt], check=True, capture_output=True, timeout=120)
        return txt
    except Exception:
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--email", default="")
    ap.add_argument("--api-key", default="")
    ap.add_argument("--all", action="store_true", help="retrieve every record, not only ta_decision=include")
    ap.add_argument("--offline", action="store_true", help="only scan WORK/fulltext for PDFs already saved")
    a = ap.parse_args(argv)
    path = os.path.join(a.work, "records.csv")
    rows = read_csv(path)
    ft_dir = os.path.join(a.work, "fulltext")
    os.makedirs(ft_dir, exist_ok=True)
    net = Net(a.email, a.api_key)
    todo = [r for r in rows if a.all or r["ta_decision"].strip().lower() in ("include", "maybe", "unclear")]
    if not todo:
        print("No records with ta_decision = include/maybe. Screen titles/abstracts first (or use --all).")
        return 1
    manual = []
    got = 0
    for r in todo:
        rid = r["record_id"]
        existing = [f for f in os.listdir(ft_dir) if f.startswith(rid + "_") or f.startswith(rid + ".")]
        pdfs = [f for f in existing if f.lower().endswith(".pdf")]
        txts = [f for f in existing if f.lower().endswith(".txt")]
        if pdfs and not txts:
            pdf_to_text(os.path.join(ft_dir, pdfs[0]))
        if pdfs or txts:
            r["ft_retrieved"] = "yes"
            got += 1
            continue
        if r["pmcid"] and not a.offline:
            try:
                xmlb = net.eutils("efetch.fcgi", {"db": "pmc", "id": r["pmcid"].upper().replace("PMC", ""),
                                                  "retmode": "xml"})
                base = os.path.join(ft_dir, f"{rid}_{r['pmcid']}")
                open(base + ".xml", "wb").write(xmlb)
                txt = jats_to_text(xmlb)
                open(base + ".txt", "w", encoding="utf-8").write(txt)
                if "[No body text" in txt:
                    manual.append(r)
                    r["ft_retrieved"] = "partial"
                else:
                    r["ft_retrieved"] = "yes"
                    got += 1
                continue
            except Exception as e:
                print(f"{rid}: PMC download failed ({e})", file=sys.stderr)
        manual.append(r)
        r["ft_retrieved"] = r["ft_retrieved"] if r["ft_retrieved"] == "partial" else "no"
    with open(os.path.join(ft_dir, "download_list.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["record_id", "save_as", "url", "route", "title", "doi"])
        for r in manual:
            w.writerow([r["record_id"], r["record_id"] + ".pdf", r["fulltext_url"] or (f"https://doi.org/{r['doi']}" if r["doi"] else ""),
                        r["fulltext_route"], r["title"], r["doi"]])
    write_csv(path, rows)
    print(f"retrieved automatically or found on disk: {got}; to download by hand: {len(manual)} "
          f"(see {os.path.join(ft_dir, 'download_list.csv')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
