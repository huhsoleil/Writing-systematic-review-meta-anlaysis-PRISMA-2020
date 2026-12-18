#!/usr/bin/env python3
"""Build the PRISMA 2020 flow diagram from the review's own files, so every number is traceable.

  python prisma_flow.py WORK/ [--studies N] [--lang en]

Reads WORK/prisma_counts.json, WORK/search_log.json and WORK/records.csv (screening decisions:
ta_decision, ft_retrieved, ft_decision, ft_reason) and writes
  WORK/prisma_flow.svg        Fig. 1 (PRISMA 2020 flow diagram)
  WORK/prisma_flow.mmd        the same diagram in Mermaid
  WORK/prisma_flow.json       every count used
  WORK/search_strategy.md     Supplementary table of the exact searches (PRISMA item 7)
  WORK/study_selection.md     a draft "Study selection" paragraph (PRISMA item 16a/16b)
Exit 1 when counts do not add up or decisions are missing (the problems are listed).
Standard library only.
"""
from __future__ import annotations

import argparse
import collections
import html
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from srma_search import read_csv  # noqa: E402


def compute(work: str, studies: int | None) -> tuple[dict, list[str]]:
    counts = json.load(open(os.path.join(work, "prisma_counts.json"), encoding="utf-8"))
    rows = read_csv(os.path.join(work, "records.csv"))
    problems: list[str] = []
    dbs = counts["identification"].get("databases", {})
    oth = counts["identification"].get("other_methods", {})
    removed = counts["removed_before_screening"]
    identified = sum(dbs.values()) + sum(oth.values())
    screened = len(rows)
    if identified - sum(removed.values()) != screened:
        problems.append(f"identified ({identified}) - removed ({sum(removed.values())}) = "
                        f"{identified - sum(removed.values())}, but records.csv holds {screened} records")
    ta = [r["ta_decision"].strip().lower() for r in rows]
    blank = sum(1 for x in ta if x == "")
    if blank:
        problems.append(f"{blank} records have no title/abstract decision (ta_decision)")
    unclear = sum(1 for x in ta if x in ("maybe", "unclear"))
    excluded_ta = sum(1 for x in ta if x == "exclude")
    sought_rows = [r for r in rows if r["ta_decision"].strip().lower() in ("include", "maybe", "unclear")]
    not_retrieved = [r for r in sought_rows if r["ft_retrieved"].strip().lower() != "yes"]
    assessed = [r for r in sought_rows if r["ft_retrieved"].strip().lower() == "yes"]
    ft_blank = [r["record_id"] for r in assessed if not r["ft_decision"].strip()]
    if ft_blank:
        problems.append(f"{len(ft_blank)} retrieved reports have no full-text decision: {', '.join(ft_blank[:10])}")
    ex = [r for r in assessed if r["ft_decision"].strip().lower() == "exclude"]
    no_reason = [r["record_id"] for r in ex if not r["ft_reason"].strip()]
    if no_reason:
        problems.append(f"full-text exclusions without a reason: {', '.join(no_reason[:10])}")
    reasons = collections.Counter(r["ft_reason"].strip() or "reason not recorded" for r in ex)
    included = [r for r in assessed if r["ft_decision"].strip().lower() == "include"]
    n_reports = len(included)
    n_studies = studies if studies is not None else n_reports
    if n_studies > n_reports:
        problems.append("more studies than reports included")
    flow = {"databases": dbs, "other_methods": oth, "identified": identified, "removed_before_screening": removed,
            "screened": screened, "excluded_title_abstract": excluded_ta, "unresolved_title_abstract": unclear,
            "reports_sought": len(sought_rows), "reports_not_retrieved": len(not_retrieved),
            "reports_assessed": len(assessed), "reports_excluded": dict(reasons),
            "reports_included": n_reports, "studies_included": n_studies,
            "excluded_report_ids": {r["record_id"]: r["ft_reason"] for r in ex}}
    return flow, problems


def wrap(s: str, width: int = 38) -> list[str]:
    out, line = [], ""
    for w in s.split():
        if len(line) + len(w) + 1 > width:
            out.append(line)
            line = w
        else:
            line = (line + " " + w).strip()
    if line:
        out.append(line)
    return out


def box(x, y, w, lines, bold_first=False) -> tuple[str, int]:
    h = 16 * len(lines) + 16
    parts = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="#000" stroke-width="1.2"/>']
    for i, ln in enumerate(lines):
        weight = ' font-weight="bold"' if bold_first and i == 0 else ""
        parts.append(f'<text x="{x + 10}" y="{y + 22 + 16 * i}" font-size="12.5"{weight}>{html.escape(ln)}</text>')
    return "\n".join(parts), h


def arrow(x1, y1, x2, y2) -> str:
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#000" stroke-width="1.2" marker-end="url(#a)"/>'


def svg(flow: dict) -> str:
    L, R, W, GAP = 150, 520, 330, 34
    els: list[str] = []

    def lines_for(title, items):
        ls = [title]
        for k, v in items:
            ls += wrap(f"{k} (n = {v})", 44)
        return ls

    ident = lines_for(f"Records identified (n = {flow['identified']}):",
                      list(flow["databases"].items()) + [(f"{k} (other methods)", v) for k, v in flow["other_methods"].items()])
    rows = [
        ("Identification", ident, lines_for("Records removed before screening:", flow["removed_before_screening"].items())),
        ("Screening", [f"Records screened (n = {flow['screened']})"],
         [f"Records excluded (n = {flow['excluded_title_abstract']})"]),
        ("Screening", wrap(f"Reports sought for retrieval (n = {flow['reports_sought']})", 44),
         wrap(f"Reports not retrieved (n = {flow['reports_not_retrieved']})", 44)),
        ("Screening", wrap(f"Reports assessed for eligibility (n = {flow['reports_assessed']})", 44),
         lines_for(f"Reports excluded (n = {sum(flow['reports_excluded'].values())}):", flow["reports_excluded"].items())),
        ("Included", [f"Studies included in review (n = {flow['studies_included']})",
                      f"Reports of included studies (n = {flow['reports_included']})"], None),
    ]
    y, prev_bottom = 20, None
    spans: dict[str, list[float]] = {}
    for stage, left, right in rows:
        hl = 16 * len(left) + 16
        hr = 16 * len(right) + 16 if right else 0
        row_h = max(hl, hr, 92 if stage == "Included" else 0)
        ly = y + (row_h - hl) / 2
        b, _ = box(L, ly, W, left)
        els.append(b)
        if right:
            ry = y + (row_h - hr) / 2
            b2, _ = box(R, ry, W, right)
            els += [b2, arrow(L + W, ly + hl / 2, R, ly + hl / 2)]
        if prev_bottom is not None:
            els.append(arrow(L + W / 2, prev_bottom, L + W / 2, ly))
        prev_bottom = ly + hl
        sp = spans.setdefault(stage, [y, y + row_h])
        sp[1] = y + row_h
        y += row_h + GAP
    total_h = y - GAP + 20
    for name, (sy, ey) in spans.items():
        sh = ey - sy
        els.append(f'<rect x="20" y="{sy}" width="34" height="{sh}" fill="#cfe2f3" stroke="#000"/>')
        cx, cy = 37, sy + sh / 2
        els.append(f'<text x="{cx}" y="{cy + 4}" font-size="13" font-weight="bold" text-anchor="middle" '
                   f'transform="rotate(-90 {cx} {cy})">{name}</text>')
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="880" height="{total_h}" viewBox="0 0 880 {total_h}" '
            f'font-family="Arial, Helvetica, sans-serif"><defs><marker id="a" markerWidth="10" markerHeight="8" '
            f'refX="9" refY="4" orient="auto"><path d="M0,0 L10,4 L0,8 z"/></marker></defs>'
            f'<rect width="100%" height="100%" fill="#fff"/>')
    return head + "\n".join(els) + "</svg>\n"


def mermaid(flow: dict) -> str:
    ids = "<br/>".join(f"{k} (n = {v})" for k, v in {**flow["databases"], **flow["other_methods"]}.items())
    rem = "<br/>".join(f"{k} (n = {v})" for k, v in flow["removed_before_screening"].items())
    exc = "<br/>".join(f"{k} (n = {v})" for k, v in flow["reports_excluded"].items())
    return f"""flowchart TD
  A["Records identified (n = {flow['identified']})<br/>{ids}"] --> B["Records removed before screening<br/>{rem}"]
  A --> C["Records screened (n = {flow['screened']})"]
  C --> D["Records excluded (n = {flow['excluded_title_abstract']})"]
  C --> E["Reports sought for retrieval (n = {flow['reports_sought']})"]
  E --> F["Reports not retrieved (n = {flow['reports_not_retrieved']})"]
  E --> G["Reports assessed for eligibility (n = {flow['reports_assessed']})"]
  G --> H["Reports excluded (n = {sum(flow['reports_excluded'].values())})<br/>{exc}"]
  G --> I["Studies included in review (n = {flow['studies_included']})<br/>Reports of included studies (n = {flow['reports_included']})"]
"""


def search_table(log: list[dict]) -> str:
    rows = ["**Supplementary Table S1.** Search strategies for each information source", "",
            "| Source | Platform | Date searched | Hits | Records retrieved | Limits | Search string |",
            "|---|---|---|---|---|---|---|"]
    for e in log:
        q = str(e.get("query", "")).replace("|", "\\|").replace("\n", " ")
        rows.append(f"| {e.get('source', '')} | {e.get('platform', '')} | {e.get('date_run', '')} | {e.get('hits', '')} | "
                    f"{e.get('retrieved', '')} | {e.get('limits', '')} | `{q}` |")
    return "\n".join(rows) + "\n"


def selection_text(flow: dict, log: list[dict]) -> str:
    srcs = ", ".join(f"{k} (n = {v})" for k, v in {**flow["databases"], **flow["other_methods"]}.items())
    rem = "; ".join(f"{k}, {v}" for k, v in flow["removed_before_screening"].items())
    exc = "; ".join(f"{k}, {v}" for k, v in sorted(flow["reports_excluded"].items(), key=lambda x: -x[1]))
    return (f"The searches identified {flow['identified']} records: {srcs}. Before screening, records were removed "
            f"for the following reasons: {rem}. Of the {flow['screened']} records screened by title and abstract, "
            f"{flow['excluded_title_abstract']} were excluded. Of the {flow['reports_sought']} reports sought for retrieval, "
            f"{flow['reports_not_retrieved']} could not be retrieved, and {flow['reports_assessed']} were assessed in full text. "
            f"Reports were excluded for the following reasons: {exc or 'none'}. Finally, {flow['studies_included']} studies "
            f"({flow['reports_included']} reports) were included (Fig. 1). [TO VERIFY: cite here the excluded studies that "
            f"might appear to meet the inclusion criteria, with the reason for each (PRISMA item 16b).]\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--studies", type=int, help="number of studies when several reports belong to one study")
    ap.add_argument("--force", action="store_true", help="write the outputs even if problems are found")
    a = ap.parse_args(argv)
    flow, problems = compute(a.work, a.studies)
    log = json.load(open(os.path.join(a.work, "search_log.json"), encoding="utf-8"))
    for e in log:
        if e.get("error"):
            problems.append(f"search for {e['source']} failed ({e['error']}); rerun it or remove it from the plan")
    if problems:
        print("PROBLEMS:\n- " + "\n- ".join(problems), file=sys.stderr)
        if not a.force:
            return 1
    w = lambda name, s: open(os.path.join(a.work, name), "w", encoding="utf-8").write(s)
    w("prisma_flow.svg", svg(flow))
    w("prisma_flow.mmd", mermaid(flow))
    w("prisma_flow.json", json.dumps(flow, ensure_ascii=False, indent=2))
    w("search_strategy.md", search_table(log))
    w("study_selection.md", selection_text(flow, log))
    print(json.dumps({k: v for k, v in flow.items() if k != "excluded_report_ids"}, ensure_ascii=False, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
