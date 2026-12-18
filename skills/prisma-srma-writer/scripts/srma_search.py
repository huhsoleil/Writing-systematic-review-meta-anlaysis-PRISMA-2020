#!/usr/bin/env python3
"""Collect records for a systematic review from PubMed, PubMed Central, KoreaMed and Crossref,
keep only records whose full text can be obtained, deduplicate them, and log every search.

Standard library only (Python 3.9+). Run with `python srma_search.py ...` or `uv run srma_search.py ...`.

Subcommands
-----------
  plan-template                      Print a search_plan.json template to fill in.
  run PLAN.json --out WORK/          Run every search in the plan and write:
        WORK/records.csv                 deduplicated records WITH accessible full text (screening file)
        WORK/records_no_fulltext.csv     deduplicated records without verified full text (kept for later)
        WORK/search_log.json             exact query, date run, hits, retrieved, limits per source
        WORK/prisma_counts.json          identification / removal counts for prisma_flow.py
  import WORK/ FILE --source NAME --query "..." [--date YYYY-MM-DD]
                                     Merge records later found in another database (RIS, NBIB/MEDLINE,
                                     or CSV with title/doi/pmid/year columns) into WORK/ and update the logs.
  background "QUERY" --out FILE.csv [--years 5] [--max 40] [--email E]
                                     PubMed search restricted to the last N years for Introduction and
                                     Discussion references (these are NOT review records).

Full-text rule (one route is enough):
  * PubMed record with a PMCID, or in PubMed's "free full text" subset
  * PMC record (always full text; open-access subset when pmc_open_access_only is true)
  * KoreaMed record whose DOI resolves to an open-licensed record in Crossref or has a PMCID
  * Crossref record with a Creative Commons (or other open) licence and a full-text link
Records that fail the rule are not discarded silently: they go to records_no_fulltext.csv and are
counted in the PRISMA flow as "removed before screening: no accessible full text".
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
CROSSREF = "https://api.crossref.org/works"
KOREAMED = "https://koreamed.org/"
UA = "prisma-srma-writer/1.0 (systematic review skill; mailto:{email})"
TODAY = dt.date.today().isoformat()

FIELDS = ["record_id", "sources", "title", "authors", "journal", "year", "doi", "pmid", "pmcid", "kmid",
          "publication_type", "abstract", "fulltext_route", "fulltext_url", "fulltext_status",
          "ta_decision", "ta_reason", "ft_retrieved", "ft_decision", "ft_reason", "notes"]

PLAN_TEMPLATE = {
    "objective": "State the review question in one sentence (PICO).",
    "email": "your.email@example.com",
    "ncbi_api_key": "",
    "date_from": "2000-01-01",
    "date_to": TODAY,
    "languages": "any",
    "pubmed": {"query": "(\"Shock, Septic\"[Mesh] OR \"septic shock\"[tiab]) AND (\"Adrenal Cortex Hormones\"[Mesh] OR hydrocortisone[tiab] OR corticosteroid*[tiab]) AND (randomized controlled trial[pt] OR randomi*[tiab])",
               "max": 2000},
    "pmc": {"query": "(\"septic shock\"[Abstract] OR \"septic shock\"[Title]) AND (hydrocortisone OR corticosteroid*) AND randomi*",
            "open_access_only": True, "max": 1000},
    "koreamed": {"query": "septic[ALL] AND shock[ALL] AND (hydrocortisone[ALL] OR corticosteroid[ALL])", "max": 500},
    "crossref": {"query": "septic shock hydrocortisone corticosteroid randomized trial", "max": 200},
}


# --------------------------------------------------------------------------- HTTP helpers
class Net:
    def __init__(self, email: str, api_key: str = "", delay: float = 0.35):
        self.email = email or "anonymous@example.com"
        self.api_key = api_key
        self.delay = 0.11 if api_key else delay
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self._last = 0.0

    def get(self, url: str, params: dict | None = None, data: dict | None = None, tries: int = 4) -> bytes:
        if params:
            url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
        body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
        for attempt in range(tries):
            wait = self.delay - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            req = urllib.request.Request(url, data=body, headers={"User-Agent": UA.format(email=self.email)})
            try:
                with self.opener.open(req, timeout=60) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise
            except urllib.error.URLError:
                if attempt < tries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("unreachable")

    def eutils(self, tool: str, params: dict, post: bool = False) -> bytes:
        p = dict(params, tool="prisma-srma-writer", email=self.email)
        if self.api_key:
            p["api_key"] = self.api_key
        if post:
            return self.get(EUTILS + tool, data=p)
        return self.get(EUTILS + tool, params=p)


# --------------------------------------------------------------------------- normalisation
def norm_doi(d: str | None) -> str:
    d = (d or "").strip().lower()
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", d)
    return d.rstrip(".")


def norm_title(t: str | None) -> str:
    t = html.unescape(t or "").lower()
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"[^a-z0-9]+", "", t)


def text(el) -> str:
    return "" if el is None else re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def empty_record(**kw) -> dict:
    r = {k: "" for k in FIELDS}
    r.update({k: ("" if v is None else str(v)) for k, v in kw.items()})
    return r


# --------------------------------------------------------------------------- PubMed
def parse_pubmed_xml(xml_bytes: bytes) -> list[dict]:
    out = []
    root = ET.fromstring(xml_bytes)
    for art in root.iter("PubmedArticle"):
        mc = art.find("MedlineCitation")
        a = mc.find("Article") if mc is not None else None
        if a is None:
            continue
        pmid = text(mc.find("PMID"))
        ids = {i.get("IdType"): text(i) for i in art.iter("ArticleId")}
        doi = ids.get("doi", "")
        if not doi:
            for e in a.iter("ELocationID"):
                if e.get("EIdType") == "doi":
                    doi = text(e)
        year = text(a.find("Journal/JournalIssue/PubDate/Year"))
        if not year:
            md = text(a.find("Journal/JournalIssue/PubDate/MedlineDate"))
            m = re.search(r"(19|20)\d{2}", md)
            year = m.group(0) if m else ""
        authors = []
        for au in a.iter("Author"):
            ln, ini = text(au.find("LastName")), text(au.find("Initials"))
            if ln:
                authors.append(f"{ln} {ini}".strip())
            elif au.find("CollectiveName") is not None:
                authors.append(text(au.find("CollectiveName")))
        abst = " ".join(((t.get("Label") + ": ") if t.get("Label") else "") + text(t)
                        for t in a.iter("AbstractText"))
        ptypes = "; ".join(text(p) for p in a.iter("PublicationType"))
        out.append(empty_record(
            sources="PubMed", title=text(a.find("ArticleTitle")), authors=", ".join(authors),
            journal=text(a.find("Journal/ISOAbbreviation")) or text(a.find("Journal/Title")), year=year,
            doi=norm_doi(doi), pmid=pmid, pmcid=ids.get("pmc", ""), publication_type=ptypes, abstract=abst))
    return out


def esearch_all(net: Net, db: str, term: str, date_from: str, date_to: str, cap: int) -> tuple[int, list[str]]:
    base = {"db": db, "term": term, "retmode": "json", "datetype": "pdat",
            "mindate": date_from.replace("-", "/"), "maxdate": date_to.replace("-", "/")}
    first = json.loads(net.eutils("esearch.fcgi", dict(base, retmax=0)))
    count = int(first["esearchresult"]["count"])
    ids: list[str] = []
    step = 5000
    while len(ids) < min(count, cap):
        res = json.loads(net.eutils("esearch.fcgi", dict(base, retstart=len(ids),
                                                         retmax=min(step, cap - len(ids)))))
        batch = res["esearchresult"].get("idlist", [])
        if not batch:
            break
        ids.extend(batch)
    return count, ids


def search_pubmed(net: Net, cfg: dict, plan: dict) -> tuple[dict, list[dict]]:
    q = cfg["query"]
    count, ids = esearch_all(net, "pubmed", q, plan["date_from"], plan["date_to"], int(cfg.get("max", 2000)))
    _, free_ids = esearch_all(net, "pubmed", f"({q}) AND free full text[sb]", plan["date_from"],
                              plan["date_to"], int(cfg.get("max", 2000)))
    free = set(free_ids)
    recs: list[dict] = []
    for i in range(0, len(ids), 200):
        xmlb = net.eutils("efetch.fcgi", {"db": "pubmed", "id": ",".join(ids[i:i + 200]),
                                          "retmode": "xml"}, post=True)
        recs.extend(parse_pubmed_xml(xmlb))
    for r in recs:
        if r["pmcid"]:
            r["fulltext_route"], r["fulltext_status"] = "PMC", "yes"
            r["fulltext_url"] = f"https://pmc.ncbi.nlm.nih.gov/articles/{r['pmcid']}/"
        elif r["pmid"] in free:
            r["fulltext_route"], r["fulltext_status"] = "PubMed free full text", "yes"
            r["fulltext_url"] = f"https://doi.org/{r['doi']}" if r["doi"] else f"https://pubmed.ncbi.nlm.nih.gov/{r['pmid']}/"
        else:
            r["fulltext_status"] = "no"
    log = {"source": "PubMed", "platform": "NCBI E-utilities (pubmed)", "query": q, "date_run": TODAY,
           "hits": count, "retrieved": len(recs),
           "limits": f"publication date {plan['date_from']} to {plan['date_to']}; full text: PMCID or free full text[sb]"}
    return log, recs


# --------------------------------------------------------------------------- PMC
def search_pmc(net: Net, cfg: dict, plan: dict) -> tuple[dict, list[dict]]:
    q = cfg["query"]
    term = f"({q}) AND open access[filter]" if cfg.get("open_access_only", True) else q
    count, ids = esearch_all(net, "pmc", term, plan["date_from"], plan["date_to"], int(cfg.get("max", 1000)))
    recs = []
    for i in range(0, len(ids), 200):
        js = json.loads(net.eutils("esummary.fcgi", {"db": "pmc", "id": ",".join(ids[i:i + 200]),
                                                      "retmode": "json"}, post=True))
        recs.extend(parse_pmc_esummary(js))
    log = {"source": "PubMed Central", "platform": "NCBI E-utilities (pmc)", "query": term, "date_run": TODAY,
           "hits": count, "retrieved": len(recs),
           "limits": f"publication date {plan['date_from']} to {plan['date_to']}"
                     + ("; open access subset" if cfg.get("open_access_only", True) else "")}
    return log, recs


def parse_pmc_esummary(js: dict) -> list[dict]:
    out = []
    res = js.get("result", {})
    for uid in res.get("uids", []):
        d = res.get(uid, {})
        ids = {a.get("idtype"): a.get("value", "") for a in d.get("articleids", [])}
        pmcid = ids.get("pmcid", "") or f"PMC{uid}"
        pmcid = re.sub(r"^pmc-id:\s*", "", pmcid).split(";")[0].strip()
        if not pmcid.upper().startswith("PMC"):
            pmcid = "PMC" + pmcid
        pmid = ids.get("pmid", "")
        if pmid in ("0", "-"):
            pmid = ""
        year = (re.search(r"(19|20)\d{2}", d.get("pubdate", "") or d.get("epubdate", "")) or [""])[0]
        out.append(empty_record(
            sources="PubMed Central", title=d.get("title", ""),
            authors=", ".join(a.get("name", "") for a in d.get("authors", [])),
            journal=d.get("source", "") or d.get("fulljournalname", ""), year=year,
            doi=norm_doi(ids.get("doi", "")), pmid=pmid, pmcid=pmcid,
            fulltext_route="PMC", fulltext_status="yes",
            fulltext_url=f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/"))
    return out


# --------------------------------------------------------------------------- KoreaMed
KM_BLOCK = re.compile(r"&lt;ArticleSet&gt;(.*?)&lt;/ArticleSet&gt;", re.S)


def parse_koreamed_html(page: str) -> list[dict]:
    out = []
    for blk in KM_BLOCK.findall(page):
        raw = html.unescape(re.sub(r"<br\s*/?>", "", blk))
        raw = re.sub(r"&(?!(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", raw)
        try:
            art = ET.fromstring("<ArticleSet>" + raw + "</ArticleSet>").find("Article")
        except ET.ParseError:
            continue
        if art is None:
            continue
        ids = {i.get("IdType"): text(i) for i in art.iter("ArticleId")}
        doi = ids.get("doi", "") or text(art.find("ELocationID"))
        authors = [f"{text(a.find('LastName'))} {''.join(w[0] for w in text(a.find('FirstName')).replace('-', ' ').split())}".strip()
                   for a in art.iter("Author")]
        out.append(empty_record(
            sources="KoreaMed", title=text(art.find("ArticleTitle")), authors=", ".join(x for x in authors if x),
            journal=text(art.find("Journal/JournalTitle")), year=text(art.find("Journal/PubDate/Year")),
            doi=norm_doi(doi), pmid=ids.get("pubmed", ""), pmcid=ids.get("pmc", ""),
            kmid=text(art.find("KMID")), publication_type=text(art.find("PublicationType")),
            abstract=" ".join(text(t) for t in art.iter("AbstractText"))))
    return out


def search_koreamed(net: Net, cfg: dict, plan: dict) -> tuple[dict, list[dict]]:
    q = cfg["query"]
    cap = int(cfg.get("max", 500))
    net.get(KOREAMED)
    first = net.get(KOREAMED + "SearchBasic.php", data={"query_search": q}).decode("utf-8", "replace")
    m = re.search(r"([\d,]+)\s+results", first)
    total = int(m.group(1).replace(",", "")) if m else 0
    recs: list[dict] = []
    page, per = 1, 500
    while len(recs) < min(total, cap):
        html_page = net.get(KOREAMED + "SearchBasic.php", data={
            "search_type": "page_search", "sub_query_search": q, "s_direct_page": str(page),
            "s_totalRecord": str(total), "s_display_type": "xml", "s_num_per_page": str(per),
            "s_display_sort": "3"}).decode("utf-8", "replace")
        seen = {r["kmid"] for r in recs}
        batch = [r for r in parse_koreamed_html(html_page) if r["kmid"] not in seen]
        if not batch:
            break
        recs.extend(batch)
        page += 1
    recs = recs[:cap]
    y0, y1 = int(plan["date_from"][:4]), int(plan["date_to"][:4])
    in_range = [r for r in recs if not r["year"].isdigit() or y0 <= int(r["year"]) <= y1]
    log = {"source": "KoreaMed", "platform": "koreamed.org basic search (XML display)", "query": q,
           "date_run": TODAY, "hits": total, "retrieved": len(in_range),
           "limits": f"publication year {y0}-{y1} applied after retrieval"
                     + (f"; first {cap} records by best match" if total > cap else "")}
    return log, in_range


# --------------------------------------------------------------------------- Crossref
OPEN_LICENCE = re.compile(r"creativecommons\.org|/licenses/by|open-?access|publicdomain", re.I)


def crossref_item_to_record(it: dict) -> dict:
    yr = ""
    for k in ("published-print", "published-online", "issued", "created"):
        parts = (it.get(k) or {}).get("date-parts") or [[None]]
        if parts and parts[0] and parts[0][0]:
            yr = str(parts[0][0])
            break
    lic = [l.get("URL", "") for l in it.get("license", []) or []]
    links = it.get("link", []) or []
    ft = next((l.get("URL") for l in links if "pdf" in (l.get("content-type") or "")), "") or \
        (links[0].get("URL") if links else "")
    open_ok = any(OPEN_LICENCE.search(u) for u in lic)
    abst = re.sub(r"<[^>]+>", " ", it.get("abstract", "") or "")
    return empty_record(
        sources="Crossref", title=" ".join(it.get("title", []) or []),
        authors=", ".join(f"{a.get('family', '')} {''.join(w[0] for w in (a.get('given') or '').replace('-', ' ').split())}".strip()
                          for a in it.get("author", []) or []),
        journal=" ".join(it.get("container-title", []) or []), year=yr, doi=norm_doi(it.get("DOI")),
        publication_type=it.get("type", ""), abstract=re.sub(r"\s+", " ", abst).strip(),
        fulltext_route="Crossref (open licence)" if open_ok else "",
        fulltext_url=ft or (f"https://doi.org/{norm_doi(it.get('DOI'))}" if open_ok else ""),
        fulltext_status="yes" if open_ok else "no", notes="licence: " + "; ".join(lic) if lic else "")


def search_crossref(net: Net, cfg: dict, plan: dict) -> tuple[dict, list[dict]]:
    q, cap = cfg["query"], int(cfg.get("max", 200))
    filt = f"type:journal-article,has-license:true,from-pub-date:{plan['date_from']},until-pub-date:{plan['date_to']}"
    params = {"query.bibliographic": q, "filter": filt, "rows": min(100, cap), "cursor": "*",
              "mailto": net.email, "select": "DOI,title,author,container-title,issued,published-print,"
                                              "published-online,created,license,link,abstract,type"}
    recs, total = [], 0
    while len(recs) < cap:
        js = json.loads(net.get(CROSSREF, params=params))["message"]
        total = js.get("total-results", 0)
        items = js.get("items", [])
        if not items:
            break
        recs.extend(crossref_item_to_record(i) for i in items)
        params["cursor"] = js.get("next-cursor")
        if not params["cursor"]:
            break
    recs = recs[:cap]
    log = {"source": "Crossref", "platform": "Crossref REST API (query.bibliographic, relevance order)",
           "query": q, "date_run": TODAY, "hits": total, "retrieved": len(recs),
           "limits": f"journal articles with a licence record, {plan['date_from']} to {plan['date_to']}; first {cap} by relevance; "
                     "full text: open licence"}
    return log, recs


def crossref_licence(net: Net, doi: str) -> tuple[bool, str]:
    try:
        js = json.loads(net.get(f"{CROSSREF}/{urllib.parse.quote(doi)}", params={"mailto": net.email}))
    except Exception:
        return False, ""
    rec = crossref_item_to_record(js.get("message", {}))
    return rec["fulltext_status"] == "yes", rec["fulltext_url"]


def idconv_pmcids(net: Net, dois: list[str]) -> dict[str, str]:
    """Map DOIs to PMCIDs with the PMC ID converter."""
    out: dict[str, str] = {}
    for i in range(0, len(dois), 150):
        try:
            js = json.loads(net.get("https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/",
                                    params={"ids": ",".join(dois[i:i + 150]), "format": "json",
                                            "tool": "prisma-srma-writer", "email": net.email}))
        except Exception:
            continue
        for rec in js.get("records", []):
            if rec.get("pmcid") and rec.get("doi"):
                out[norm_doi(rec["doi"])] = rec["pmcid"]
    return out


def verify_koreamed_fulltext(net: Net, recs: list[dict]) -> None:
    dois = [r["doi"] for r in recs if r["doi"] and not r["pmcid"]]
    pmc = idconv_pmcids(net, dois) if dois else {}
    for r in recs:
        if not r["pmcid"] and r["doi"] in pmc:
            r["pmcid"] = pmc[r["doi"]]
        if r["pmcid"]:
            r["fulltext_route"], r["fulltext_status"] = "PMC", "yes"
            r["fulltext_url"] = f"https://pmc.ncbi.nlm.nih.gov/articles/{r['pmcid']}/"
        elif r["doi"]:
            ok, url = crossref_licence(net, r["doi"])
            r["fulltext_route"] = "KoreaMed Synapse/publisher (open licence)" if ok else ""
            r["fulltext_url"] = f"https://doi.org/{r['doi']}" if ok else ""
            r["fulltext_status"] = "yes" if ok else "check"
            if not ok:
                r["notes"] = "DOI present but no open licence in Crossref; check KoreaMed Synapse manually"
        else:
            r["fulltext_status"] = "no"


# --------------------------------------------------------------------------- dedupe
def keys(r: dict) -> list[str]:
    k = []
    if r.get("doi"):
        k.append("doi:" + norm_doi(r["doi"]))
    if r.get("pmid"):
        k.append("pmid:" + r["pmid"])
    if r.get("pmcid"):
        k.append("pmc:" + r["pmcid"].upper())
    if r.get("kmid"):
        k.append("kmid:" + r["kmid"])
    t = norm_title(r.get("title"))
    if len(t) > 25:
        k.append(f"ti:{t}:{r.get('year', '')}")
    return k


STATUS_RANK = {"yes": 3, "check": 2, "no": 1, "": 0}


def merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for f in FIELDS:
        if f == "sources":
            s = [x for x in (a["sources"] + "; " + b["sources"]).split("; ") if x]
            out["sources"] = "; ".join(dict.fromkeys(s))
        elif f in ("fulltext_status", "fulltext_route", "fulltext_url"):
            continue
        elif not out.get(f) and b.get(f):
            out[f] = b[f]
        elif f == "abstract" and len(b.get(f, "")) > len(out.get(f, "")):
            out[f] = b[f]
    best = a if STATUS_RANK[a.get("fulltext_status", "")] >= STATUS_RANK[b.get("fulltext_status", "")] else b
    for f in ("fulltext_status", "fulltext_route", "fulltext_url"):
        out[f] = best.get(f, "")
    return out


def dedupe(records: list[dict]) -> tuple[list[dict], int]:
    index: dict[str, int] = {}
    merged: list[dict | None] = []
    for r in records:
        hits = sorted({index[k] for k in keys(r) if k in index})
        if not hits:
            merged.append(r)
            pos = len(merged) - 1
        else:
            pos = hits[0]
            merged[pos] = merge(merged[pos], r)
            for other in hits[1:]:
                if merged[other] is not None:
                    merged[pos] = merge(merged[pos], merged[other])
                    merged[other] = None
                    for kk, v in list(index.items()):
                        if v == other:
                            index[kk] = pos
        for k in keys(merged[pos]):
            index[k] = pos
    final = [m for m in merged if m is not None]
    return final, len(records) - len(final)


# --------------------------------------------------------------------------- I/O
def write_csv(path: str, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_csv(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [dict({k: "" for k in FIELDS}, **{k: (v or "") for k, v in row.items() if k}) for row in csv.DictReader(f)]


def number(rows: list[dict], prefix: str = "R") -> None:
    used = {r["record_id"] for r in rows if r.get("record_id")}
    n = 1
    for r in rows:
        if not r.get("record_id"):
            while f"{prefix}{n:04d}" in used:
                n += 1
            r["record_id"] = f"{prefix}{n:04d}"
            used.add(r["record_id"])


def save_all(out: str, log: list[dict], available: list[dict], other: list[dict], dup: int, extra: dict) -> None:
    number(available + other)
    write_csv(os.path.join(out, "records.csv"), available)
    write_csv(os.path.join(out, "records_no_fulltext.csv"), other)
    with open(os.path.join(out, "search_log.json"), "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    counts = {
        "identification": {"databases": {e["source"]: e["retrieved"] for e in log if e.get("kind", "database") == "database"},
                           "other_methods": {e["source"]: e["retrieved"] for e in log if e.get("kind") == "other"}},
        "removed_before_screening": {"duplicates": dup,
                                     "no accessible full text (PMC, KoreaMed, Crossref)": len(other)},
        "records_screened": len(available),
        **extra,
    }
    with open(os.path.join(out, "prisma_counts.json"), "w", encoding="utf-8") as f:
        json.dump(counts, f, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- commands
def cmd_run(args) -> int:
    plan = json.load(open(args.plan, encoding="utf-8"))
    os.makedirs(args.out, exist_ok=True)
    net = Net(plan.get("email", ""), plan.get("ncbi_api_key", ""))
    plan.setdefault("date_from", "1900-01-01")
    plan.setdefault("date_to", TODAY)
    log, allrecs = [], []
    runners = [("pubmed", search_pubmed), ("pmc", search_pmc), ("koreamed", search_koreamed), ("crossref", search_crossref)]
    for key, fn in runners:
        cfg = plan.get(key)
        if not cfg or not cfg.get("query"):
            continue
        print(f"[{key}] searching ...", file=sys.stderr)
        try:
            entry, recs = fn(net, cfg, plan)
        except Exception as e:  # keep going, but record the failure honestly
            print(f"[{key}] FAILED: {e}", file=sys.stderr)
            log.append({"source": key, "query": cfg["query"], "date_run": TODAY, "hits": None, "retrieved": 0,
                        "error": str(e)})
            continue
        if key == "koreamed":
            print("[koreamed] verifying full-text access via PMC ID converter and Crossref licence ...", file=sys.stderr)
            verify_koreamed_fulltext(net, recs)
        print(f"[{key}] hits={entry['hits']} retrieved={entry['retrieved']}", file=sys.stderr)
        log.append(entry)
        allrecs.extend(recs)
    uniq, dup = dedupe(allrecs)
    available = [r for r in uniq if r["fulltext_status"] == "yes"]
    other = [r for r in uniq if r["fulltext_status"] != "yes"]
    save_all(args.out, log, available, other, dup, {"objective": plan.get("objective", "")})
    print(json.dumps({"identified": len(allrecs), "duplicates": dup, "with_full_text": len(available),
                      "without_full_text": len(other)}, indent=2))
    return 0


def parse_ris(txt: str) -> list[dict]:
    recs, cur = [], {}
    for line in txt.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])  - ?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            recs.append(cur)
            cur = {}
        else:
            cur.setdefault(tag, []).append(val)
    if cur:
        recs.append(cur)
    out = []
    for c in recs:
        g = lambda *t: next((c[x][0] for x in t if x in c), "")
        yr = (re.search(r"(19|20)\d{2}", g("PY", "Y1", "DA")) or [""])[0]
        out.append(empty_record(title=g("TI", "T1"), authors=", ".join(c.get("AU", []) + c.get("A1", [])),
                                journal=g("T2", "JO", "JF", "JA"), year=yr, doi=norm_doi(g("DO")),
                                abstract=g("AB", "N2"), pmid=g("AN") if g("AN").isdigit() else ""))
    return out


def parse_nbib(txt: str) -> list[dict]:
    out = []
    for blk in re.split(r"\n\s*\n(?=PMID-)", txt.strip()):
        tags: dict[str, list[str]] = {}
        cur = None
        for line in blk.splitlines():
            m = re.match(r"^([A-Z]{2,4})\s*- (.*)$", line)
            if m:
                cur = m.group(1)
                tags.setdefault(cur, []).append(m.group(2).strip())
            elif cur and line.startswith("      "):
                tags[cur][-1] += " " + line.strip()
        g = lambda t: tags.get(t, [""])[0]
        doi = next((x.split(" ")[0] for x in tags.get("AID", []) + tags.get("LID", []) if "[doi]" in x), "")
        pmc = g("PMC")
        out.append(empty_record(title=g("TI"), authors=", ".join(tags.get("AU", [])), journal=g("TA") or g("JT"),
                                year=(re.search(r"(19|20)\d{2}", g("DP")) or [""])[0], doi=norm_doi(doi),
                                pmid=g("PMID"), pmcid=pmc, abstract=g("AB")))
    return out


def parse_csv_records(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = []
    for row in rows:
        low = {k.lower().strip(): (v or "") for k, v in row.items() if k}
        g = lambda *t: next((low[x] for x in t if low.get(x)), "")
        out.append(empty_record(title=g("title", "article title"), authors=g("authors", "author"),
                                journal=g("journal", "source title", "source"),
                                year=(re.search(r"(19|20)\d{2}", g("year", "publication year", "py")) or [""])[0],
                                doi=norm_doi(g("doi")), pmid=g("pmid", "pubmed id"), pmcid=g("pmcid"),
                                abstract=g("abstract")))
    return out


def cmd_import(args) -> int:
    txt = open(args.file, encoding="utf-8-sig", errors="replace").read()
    if args.file.lower().endswith(".csv"):
        recs = parse_csv_records(args.file)
    elif "PMID-" in txt[:2000]:
        recs = parse_nbib(txt)
    else:
        recs = parse_ris(txt)
    for r in recs:
        r["sources"] = args.source
    plan_email = args.email or "anonymous@example.com"
    net = Net(plan_email)
    for r in recs:  # decide full-text access with the same rule as the main search
        if r["pmcid"]:
            r["fulltext_route"], r["fulltext_status"] = "PMC", "yes"
            r["fulltext_url"] = f"https://pmc.ncbi.nlm.nih.gov/articles/{r['pmcid']}/"
    if not args.offline:
        need = [r for r in recs if r["fulltext_status"] != "yes" and r["doi"]]
        pmc = idconv_pmcids(net, [r["doi"] for r in need])
        for r in need:
            if r["doi"] in pmc:
                r["pmcid"] = pmc[r["doi"]]
                r["fulltext_route"], r["fulltext_status"] = "PMC", "yes"
                r["fulltext_url"] = f"https://pmc.ncbi.nlm.nih.gov/articles/{r['pmcid']}/"
            else:
                ok, url = crossref_licence(net, r["doi"])
                if ok:
                    r["fulltext_route"], r["fulltext_status"], r["fulltext_url"] = "Crossref (open licence)", "yes", url
    for r in recs:
        if r["fulltext_status"] != "yes":
            r["fulltext_status"] = "check" if args.offline else "no"
    work = args.work
    log = json.load(open(os.path.join(work, "search_log.json"), encoding="utf-8"))
    old_av, old_no = read_csv(os.path.join(work, "records.csv")), read_csv(os.path.join(work, "records_no_fulltext.csv"))
    counts = json.load(open(os.path.join(work, "prisma_counts.json"), encoding="utf-8"))
    before = len(old_av) + len(old_no)
    uniq, _ = dedupe(old_av + old_no + recs)
    new_dup = before + len(recs) - len(uniq)
    log.append({"source": args.source, "platform": args.platform or "export file", "query": args.query,
                "date_run": args.date or TODAY, "hits": args.hits if args.hits is not None else len(recs),
                "retrieved": len(recs), "limits": args.limits or "", "kind": args.kind,
                "file": os.path.basename(args.file)})
    available = [r for r in uniq if r["fulltext_status"] == "yes"]
    other = [r for r in uniq if r["fulltext_status"] != "yes"]
    dup = counts["removed_before_screening"].get("duplicates", 0) + new_dup
    extra = {k: v for k, v in counts.items() if k not in ("identification", "removed_before_screening", "records_screened")}
    save_all(work, log, available, other, dup, extra)
    print(json.dumps({"imported": len(recs), "new_duplicates": new_dup, "records_with_full_text": len(available)}, indent=2))
    return 0


def cmd_background(args) -> int:
    net = Net(args.email, args.api_key)
    start = dt.date.today().replace(year=dt.date.today().year - args.years).isoformat()
    count, ids = esearch_all(net, "pubmed", args.query, start, TODAY, args.max)
    recs = []
    for i in range(0, len(ids), 200):
        recs.extend(parse_pubmed_xml(net.eutils("efetch.fcgi", {"db": "pubmed", "id": ",".join(ids[i:i + 200]),
                                                                "retmode": "xml"}, post=True)))
    number(recs, "B")
    write_csv(args.out, recs)
    print(json.dumps({"query": args.query, "from": start, "hits": count, "saved": len(recs), "file": args.out}, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan-template")
    r = sub.add_parser("run")
    r.add_argument("plan")
    r.add_argument("--out", default="work")
    i = sub.add_parser("import")
    i.add_argument("work")
    i.add_argument("file")
    i.add_argument("--source", required=True, help="e.g. Embase, Cochrane CENTRAL, Scopus, KMbase")
    i.add_argument("--query", required=True, help="exact search string run in that database")
    i.add_argument("--date", help="date the search was run (YYYY-MM-DD)")
    i.add_argument("--hits", type=int, help="number of hits shown by the database")
    i.add_argument("--platform", default="")
    i.add_argument("--limits", default="")
    i.add_argument("--kind", choices=["database", "other"], default="database",
                   help="'other' for citation searching, websites, experts")
    i.add_argument("--email", default="")
    i.add_argument("--offline", action="store_true", help="do not check full-text access online")
    b = sub.add_parser("background")
    b.add_argument("query")
    b.add_argument("--out", default="background_refs.csv")
    b.add_argument("--years", type=int, default=5)
    b.add_argument("--max", type=int, default=40)
    b.add_argument("--email", default="")
    b.add_argument("--api-key", default="")
    a = ap.parse_args(argv)
    if a.cmd == "plan-template":
        print(json.dumps(PLAN_TEMPLATE, indent=2, ensure_ascii=False))
        return 0
    return {"run": cmd_run, "import": cmd_import, "background": cmd_background}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
