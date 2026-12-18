#!/usr/bin/env python3
"""Check a systematic review manuscript (Markdown) against the JACS PRISMA template and PRISMA 2020,
and write the completed PRISMA checklist (Material S1).

  python check_manuscript.py manuscript.md [--work WORK/] [--years 5] [--today YYYY-MM-DD]

Checks
  * JACS front matter: title names the design at the end, running title <= 50 characters,
    structured abstract (Purpose/Methods/Results/Conclusion) <= 250 words without citations,
    3-6 keywords
  * every JACS/PRISMA section heading present and in order, no unfilled guidance or placeholders
  * registration (PRISMA 24a), AI-use disclosure, CRediT contributions, COI, funding, data availability
  * citations in square brackets, numbered in order of first citation, every reference cited
  * references <= 100; reference recency: background references (not included studies and not
    method standards such as PRISMA, RoB 2 or GRADE) should be published within the last N years
  * tables + figures <= 10
  * with --work: flow-diagram numbers from prisma_flow.json appear in the Results text, and the
    included studies are recognised in the reference list
Writes, next to the manuscript:
  <name>_check.md                 the report
  <name>_PRISMA_checklist.md      completed PRISMA 2020 checklist with the location of each item
Exit code 1 if any ERROR is found. Standard library only.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys

SECTIONS = [
    ("ABSTRACT", 0), ("INTRODUCTION", 0), ("Background", 1), ("Objectives", 1),
    ("METHODS", 0), ("Eligibility criteria", 1), ("Information sources", 1), ("Search strategy", 1),
    ("Selection process", 1), ("Data collection process", 1), ("Data items", 1),
    ("Study risk of bias assessment", 1), ("Effect measures", 1), ("Synthesis methods", 1),
    ("Reporting bias assessment", 1), ("Certainty assessment", 1),
    ("RESULTS", 0), ("Study selection", 1), ("Study characteristics", 1), ("Risk of bias in studies", 1),
    ("Results of individual studies", 1), ("Results of syntheses", 1), ("Reporting biases", 1),
    ("Certainty of evidence", 1),
    ("DISCUSSION", 0), ("Limitations", 1), ("Conclusions", 1),
    ("ARTICLE INFORMATION", 0), ("Author contributions", 1), ("Conflicts of interest", 1), ("Funding", 1),
    ("Data availability", 1), ("Acknowledgments", 1), ("Supplementary materials", 1),
    ("REFERENCES", 0),
]
ALIASES = {"certainty if evidence": "certainty of evidence", "acknowledgements": "acknowledgments",
           "conclusion": "conclusions", "data availability statement": "data availability"}

# PRISMA 2020 item -> (topic, JACS section where it is normally reported)
PRISMA = [
    ("1", "Title", "Identify the report as a systematic review.", "TITLE"),
    ("2", "Abstract", "See the PRISMA 2020 for Abstracts checklist.", "ABSTRACT"),
    ("3", "Rationale", "Describe the rationale for the review in the context of existing knowledge.", "Background"),
    ("4", "Objectives", "Provide an explicit statement of the objective(s) or question(s) the review addresses.", "Objectives"),
    ("5", "Eligibility criteria", "Specify the inclusion and exclusion criteria for the review and how studies were grouped for the syntheses.", "Eligibility criteria"),
    ("6", "Information sources", "Specify all databases, registers, websites, organisations, reference lists and other sources searched or consulted to identify studies. Specify the date when each source was last searched or consulted.", "Information sources"),
    ("7", "Search strategy", "Present the full search strategies for all databases, registers and websites, including any filters and limits used.", "Search strategy"),
    ("8", "Selection process", "Specify the methods used to decide whether a study met the inclusion criteria of the review, including how many reviewers screened each record and each report retrieved, whether they worked independently, and if applicable, details of automation tools used in the process.", "Selection process"),
    ("9", "Data collection process", "Specify the methods used to collect data from reports, including how many reviewers collected data from each report, whether they worked independently, any processes for obtaining or confirming data from study investigators, and if applicable, details of automation tools used in the process.", "Data collection process"),
    ("10a", "Data items", "List and define all outcomes for which data were sought.", "Data items"),
    ("10b", "Data items", "List and define all other variables for which data were sought. Describe any assumptions made about any missing or unclear information.", "Data items"),
    ("11", "Study risk of bias assessment", "Specify the methods used to assess risk of bias in the included studies.", "Study risk of bias assessment"),
    ("12", "Effect measures", "Specify for each outcome the effect measure(s) used in the synthesis or presentation of results.", "Effect measures"),
    ("13a", "Synthesis methods", "Describe the processes used to decide which studies were eligible for each synthesis.", "Synthesis methods"),
    ("13b", "Synthesis methods", "Describe any methods required to prepare the data for presentation or synthesis.", "Synthesis methods"),
    ("13c", "Synthesis methods", "Describe any methods used to tabulate or visually display results of individual studies and syntheses.", "Synthesis methods"),
    ("13d", "Synthesis methods", "Describe any methods used to synthesize results and provide a rationale for the choice(s); model, heterogeneity methods and software.", "Synthesis methods"),
    ("13e", "Synthesis methods", "Describe any methods used to explore possible causes of heterogeneity among study results.", "Synthesis methods"),
    ("13f", "Synthesis methods", "Describe any sensitivity analyses conducted to assess robustness of the synthesized results.", "Synthesis methods"),
    ("14", "Reporting bias assessment", "Describe any methods used to assess risk of bias due to missing results in a synthesis.", "Reporting bias assessment"),
    ("15", "Certainty assessment", "Describe any methods used to assess certainty (or confidence) in the body of evidence for an outcome.", "Certainty assessment"),
    ("16a", "Study selection", "Describe the results of the search and selection process, ideally using a flow diagram.", "Study selection"),
    ("16b", "Study selection", "Cite studies that might appear to meet the inclusion criteria, but which were excluded, and explain why.", "Study selection"),
    ("17", "Study characteristics", "Cite each included study and present its characteristics.", "Study characteristics"),
    ("18", "Risk of bias in studies", "Present assessments of risk of bias for each included study.", "Risk of bias in studies"),
    ("19", "Results of individual studies", "For all outcomes, present for each study summary statistics and an effect estimate with its precision.", "Results of individual studies"),
    ("20a", "Results of syntheses", "For each synthesis, briefly summarise the characteristics and risk of bias among contributing studies.", "Results of syntheses"),
    ("20b", "Results of syntheses", "Present results of all statistical syntheses conducted.", "Results of syntheses"),
    ("20c", "Results of syntheses", "Present results of all investigations of possible causes of heterogeneity.", "Results of syntheses"),
    ("20d", "Results of syntheses", "Present results of all sensitivity analyses conducted.", "Results of syntheses"),
    ("21", "Reporting biases", "Present assessments of risk of bias due to missing results for each synthesis assessed.", "Reporting biases"),
    ("22", "Certainty of evidence", "Present assessments of certainty (or confidence) in the body of evidence for each outcome assessed.", "Certainty of evidence"),
    ("23a", "Discussion", "Provide a general interpretation of the results in the context of other evidence.", "DISCUSSION"),
    ("23b", "Discussion", "Discuss any limitations of the evidence included in the review.", "Limitations"),
    ("23c", "Discussion", "Discuss any limitations of the review processes used.", "Limitations"),
    ("23d", "Discussion", "Discuss implications of the results for practice, policy, and future research.", "Conclusions"),
    ("24a", "Registration and protocol", "Provide registration information for the review, or state that the review was not registered.", "REGISTRATION"),
    ("24b", "Registration and protocol", "Indicate where the review protocol can be accessed, or state that a protocol was not prepared.", "REGISTRATION"),
    ("24c", "Registration and protocol", "Describe and explain any amendments to information provided at registration or in the protocol.", "REGISTRATION"),
    ("25", "Support", "Describe sources of financial or non-financial support for the review, and the role of the funders or sponsors.", "Funding"),
    ("26", "Competing interests", "Declare any competing interests of review authors.", "Conflicts of interest"),
    ("27", "Availability of data, code and other materials", "Report which data, code and other materials are publicly available and where.", "Data availability"),
]

METHOD_STANDARDS = re.compile(
    r"PRISMA|Cochrane Handbook|RoB ?2|risk-of-bias tool|ROBINS|Newcastle|QUADAS|GRADE|DerSimonian|"
    r"Hartung|Knapp|Higgins|I2|I\^2|heterogeneity in (a )?meta-analys|Egger|Begg|Harbord|Peters|trim and fill|"
    r"Duval|Sterne|PROSPERO|SWiM|Synthesis without meta-analysis|metafor|meta: an R package|R Core Team|"
    r"Viechtbauer|Balduzzi|Schwarzer|Hozo|Wan X|Luo D|McGrath|IntHout|Riley|prediction interval|"
    r"Veroniki|Page MJ|Moher D|McKenzie JE|Guyatt|Schünemann|Schunemann|Wells GA", re.I)

PLACEHOLDER = re.compile(r"\[TO VERIFY[^\]]*\]|\[TODO[^\]]*\]|\bTBD\b|\bXX+\b|\[\s*\]|\[insert[^\]]*\]|0000-0000-0000-000\b", re.I)
GUIDANCE = re.compile(r"^(Explain the scientific background|State specific objectives|Specify the inclusion|"
                      r"Specify all databases|Present the full search|Specify the methods|List and define|"
                      r"Describe the processes|Describe any methods|Describe the results|Cite each included|"
                      r"Present assessments|For all outcomes, present|For each synthesis|Provide a general|"
                      r"Discuss any limitations|Examine implications|※)", re.I)


def heading_of(line: str) -> str | None:
    s = line.strip()
    m = re.match(r"^#{1,6}\s+(.*)$", s)
    if m:
        s = m.group(1)
    else:
        m = re.match(r"^\*\*(.+?)\*\*\s*$", s)
        if not m:
            return None
        s = m.group(1)
    s = re.sub(r"[*_\\]", "", s).strip().rstrip(":").strip()
    return s if 0 < len(s) < 60 else None


def norm(h: str) -> str:
    h = re.sub(r"\s+", " ", h.lower()).strip()
    return ALIASES.get(h, h)


def split_sections(lines: list[str]) -> tuple[dict[str, str], list[tuple[str, int]]]:
    wanted = {norm(s): s for s, _ in SECTIONS}
    found: list[tuple[str, int]] = []
    for i, ln in enumerate(lines):
        h = heading_of(ln)
        if h and norm(h) in wanted:
            found.append((wanted[norm(h)], i))
    body: dict[str, str] = {}
    for j, (name, i) in enumerate(found):
        end = found[j + 1][1] if j + 1 < len(found) else len(lines)
        body[name] = "\n".join(lines[i + 1:end]).strip()
    return body, found


def words(s: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’\-.%/=<>±·]*", s))


def content_text(s: str) -> str:
    keep = [ln for ln in s.splitlines() if ln.strip() and not GUIDANCE.match(ln.strip().lstrip("*"))]
    return "\n".join(keep)


def parse_refs(ref_block: str) -> list[str]:
    refs, cur = [], None
    for ln in ref_block.splitlines():
        m = re.match(r"^\s*(\d{1,3})[.)]\s+(.*)$", ln)
        if m:
            if cur is not None:
                refs.append(cur)
            cur = m.group(2).strip()
        elif cur is not None and ln.strip() and not ln.strip().startswith(("※", "**")):
            cur += " " + ln.strip()
        elif ln.strip().startswith("**") and cur is not None:
            refs.append(cur)
            cur = None
            break
    if cur:
        refs.append(cur)
    return refs


def ref_year(r: str) -> int | None:
    m = re.search(r"\b(19|20)\d{2}(?=\s*[;:\s(\[]|\s*Jan|\s*Feb|\s*Mar|\s*Apr|\s*May|\s*Jun|\s*Jul|\s*Aug|\s*Sep|\s*Oct|\s*Nov|\s*Dec)", r)
    if not m:
        m = re.search(r"\b(19|20)\d{2}\b", r)
    return int(m.group(0)) if m else None


def citation_numbers(text_: str) -> list[int]:
    seq = []
    for grp in re.findall(r"\[(\d[\d,\s–\-]*)\]", text_):
        for part in grp.split(","):
            part = part.strip()
            m = re.match(r"^(\d+)\s*[–\-]\s*(\d+)$", part)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                seq.extend(range(a, b + 1))
            elif part.isdigit():
                seq.append(int(part))
    return seq


def included_keys(work: str) -> tuple[set[str], set[str]]:
    path = os.path.join(work, "records.csv")
    dois, titles = set(), set()
    if not os.path.exists(path):
        return dois, titles
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("ft_decision") or "").strip().lower() == "include":
                if r.get("doi"):
                    dois.add(r["doi"].lower())
                t = re.sub(r"[^a-z0-9]", "", (r.get("title") or "").lower())
                if t:
                    titles.add(t[:60])
    return dois, titles


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manuscript")
    ap.add_argument("--work", help="work folder with records.csv and prisma_flow.json")
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--today", default=dt.date.today().isoformat())
    a = ap.parse_args(argv)
    raw = open(a.manuscript, encoding="utf-8-sig").read()
    lines = raw.splitlines()
    errors, warns, notes = [], [], []
    body, found = split_sections(lines)

    # ---- title & running title
    title = ""
    for ln in lines[:40]:
        s = re.sub(r"[*#_\\]", "", ln).strip()
        if s and not s.startswith(("[", "※")) and "Template" not in s and len(s) > 20:
            title = s
            break
    ma_done = bool(re.search(r"meta-analys", body.get("Synthesis methods", "") + body.get("Results of syntheses", ""), re.I))
    if not re.search(r"systematic review", title, re.I):
        errors.append(f"Title does not identify the report as a systematic review (PRISMA 1): '{title}'")
    else:
        tail = "a systematic review and meta-analysis" if ma_done else "a systematic review"
        if not title.lower().rstrip(". ").endswith(tail):
            warns.append(f"JACS asks for the design at the end of the title, e.g. '...: {tail}'.")
    caps = [w for w in re.findall(r"\b[A-Za-z][a-z]{3,}\b", title.split(":")[0])[1:] if w[0].isupper()]
    if len(caps) >= 3:
        warns.append("Title looks like Title Case; JACS uses sentence case (capitalise only the first word and proper nouns).")
    m = re.search(r"Running title:\**\s*(.+)", raw)
    if not m or not m.group(1).strip() or "exceed" in m.group(1):
        errors.append("Running title missing.")
    else:
        rt = re.sub(r"[*\\]", "", m.group(1)).strip()
        if len(rt) > 50:
            errors.append(f"Running title has {len(rt)} characters (limit 50 including spaces): '{rt}'")

    # ---- abstract
    abs_txt = body.get("ABSTRACT", "")
    abs_main = re.split(r"\*\*Keywords", abs_txt)[0]
    abs_main = content_text("\n".join(l for l in abs_main.splitlines() if not l.startswith("The abstract should")))
    wc = words(re.sub(r"\*\*(Purpose|Methods|Results|Conclusion)s?:\*\*", "", abs_main))
    if not abs_main:
        errors.append("Abstract missing.")
    else:
        for lab in ("Purpose", "Methods", "Results", "Conclusion"):
            if not re.search(rf"\*?\*?{lab}s?:", abs_main):
                errors.append(f"Abstract lacks the '{lab}:' heading (JACS structured abstract).")
        if wc > 250:
            errors.append(f"Abstract has about {wc} words (limit 250).")
        if re.search(r"\[\d", abs_main):
            errors.append("Abstract contains reference citations (not allowed).")
        if re.search(r"\b(Fig\.|Figure|Table)\s*\d", abs_main):
            errors.append("Abstract refers to figures or tables (not allowed).")
        for need, item in ((r"\b(19|20)\d{2}\b", "date of last search (abstract item 4)"),
                           (r"risk of bias|RoB|ROBINS|Newcastle|QUADAS", "risk-of-bias method (abstract item 5)"),
                           (r"95%|CI\b|confidence", "summary estimate with CI (abstract item 8)"),
                           (r"PROSPERO|CRD\d|regist", "registration (abstract item 12)"),
                           (r"fund|support", "funding (abstract item 11)")):
            if not re.search(need, raw[:raw.find("INTRODUCTION")] if "INTRODUCTION" in raw else abs_main, re.I):
                warns.append(f"PRISMA 2020 for Abstracts: no {item} found in the abstract or front matter.")
    km = re.search(r"Keywords:\**\s*(.+)", raw)
    if not km or "Three to six" in km.group(1):
        errors.append("Keywords missing.")
    else:
        kws = [k for k in re.split(r"[;,]", re.sub(r"[*\\]", "", km.group(1))) if k.strip()]
        if not 3 <= len(kws) <= 6:
            errors.append(f"{len(kws)} keywords given (JACS: 3-6, MeSH terms recommended).")

    # ---- sections
    present = [n for n, _ in found]
    for name, lvl in SECTIONS:
        if name not in present:
            (errors if lvl == 0 or name in ("Eligibility criteria", "Information sources", "Search strategy",
                                             "Study selection", "Limitations") else warns).append(
                f"Section '{name}' not found.")
    order = [n for n, _ in SECTIONS if n in present]
    if present and [p for p in present if p in order] != order:
        warns.append("Sections are not in the JACS template order.")
    for name, txt in body.items():
        if name in ("REFERENCES", "ARTICLE INFORMATION", "METHODS", "RESULTS", "INTRODUCTION"):
            continue
        ct = content_text(txt)
        if words(ct) < 8:
            warns.append(f"Section '{name}' is empty or contains only template guidance.")
    ph = PLACEHOLDER.findall(raw)
    if ph:
        warns.append(f"{len(ph)} placeholders still to resolve (e.g. {', '.join(sorted(set(ph))[:5])}).")
    left = [ln.strip()[:70] for ln in lines if ln.strip().startswith("※")]
    if left:
        warns.append(f"{len(left)} template guidance lines (※ ...) still in the file; delete them before submission.")

    # ---- other information
    if not re.search(r"PROSPERO|CRD42|OSF Regist|INPLASY|\bregistered\b|registration number|not registered", raw, re.I):
        errors.append("No registration statement (PRISMA 24a): give register and number, or state the review was not registered.")
    if not re.search(r"protocol", raw, re.I):
        warns.append("No statement on protocol access (PRISMA 24b).")
    if not re.search(r"amendment|deviat|changes? (to|from) the (protocol|registration)", raw, re.I):
        warns.append("No statement on amendments to the registration/protocol (PRISMA 24c); say 'none' if none.")
    if not re.search(r"generative (AI|artificial intelligence)|large language model|ChatGPT|Claude|Gemini|Antigravity|"
                     r"artificial intelligence", raw, re.I):
        warns.append("No AI-use disclosure. State which AI tools were used, for what, and that the authors verified the output.")
    for need in ("Conceptualization", "Writing–original draft|Writing-original draft|Writing – original draft"):
        if not re.search(need, body.get("Author contributions", "")):
            warns.append(f"CRediT role '{need.split('|')[0]}' not filled in Author contributions.")

    # ---- citations and references
    refs = parse_refs(body.get("REFERENCES", ""))
    main_text = raw.split("**REFERENCES")[0] if "**REFERENCES" in raw else raw
    main_text = main_text.split("ABSTRACT", 1)[-1]
    seq = citation_numbers(main_text)
    if not refs:
        errors.append("No numbered references found.")
    else:
        if len(refs) > 100:
            errors.append(f"{len(refs)} references (JACS limit for systematic reviews: 100).")
        firsts = list(dict.fromkeys(seq))
        expected = list(range(1, len(firsts) + 1))
        if firsts != expected:
            bad = next((i for i, (x, y) in enumerate(zip(firsts, expected)) if x != y), None)
            errors.append("Citations are not numbered in order of first appearance"
                          + (f" (first out-of-order citation: [{firsts[bad]}] where [{expected[bad]}] was expected)." if bad is not None else "."))
        over = sorted({n for n in seq if n > len(refs)})
        if over:
            errors.append(f"Citations to references that do not exist: {over}")
        unc = [i for i in range(1, len(refs) + 1) if i not in set(seq)]
        if unc:
            warns.append(f"References never cited in the text: {unc[:20]}")
        if re.search(r"\[\d+-\d+\]", main_text):
            warns.append("Use an en dash (–) in citation ranges, e.g. [3–6].")
        if re.search(r"\(\d+(,\s*\d+)*\)\.", main_text) and not seq:
            warns.append("Citations seem to use parentheses; JACS uses square brackets.")
        # recency
        today = dt.date.fromisoformat(a.today)
        cutoff = today.year - a.years
        inc_dois, inc_titles = included_keys(a.work) if a.work else (set(), set())
        old, recent, nodate, exempt_m, exempt_i = [], 0, [], 0, 0
        for i, r in enumerate(refs, 1):
            rl = r.lower()
            rt = re.sub(r"[^a-z0-9]", "", rl)
            is_inc = any(d in rl for d in inc_dois) or any(t and t in rt for t in inc_titles)
            if is_inc:
                exempt_i += 1
                continue
            if METHOD_STANDARDS.search(r):
                exempt_m += 1
                continue
            y = ref_year(r)
            if y is None:
                nodate.append(i)
            elif y < cutoff:
                old.append((i, y, r[:90]))
            else:
                recent += 1
            if not re.search(r"doi\.org/|https?://", r):
                notes.append(f"Reference {i} has no DOI/URL (JACS: give an accessible URL whenever possible).")
        bg = recent + len(old)
        notes.append(f"Reference recency (background references only): {recent}/{bg} published {cutoff} or later; "
                     f"{exempt_i} included studies and {exempt_m} method standards exempted.")
        if old:
            warns.append(f"{len(old)} background references are older than {a.years} years (before {cutoff}). "
                         "Replace them with recent reviews/guidelines/trials where possible, or keep them only if they "
                         "are the original source: " + "; ".join(f"[{i}] {y}" for i, y, _ in old[:15]))
        if nodate:
            warns.append(f"No year found in references {nodate[:15]}.")

    # ---- tables and figures
    tabs = set(re.findall(r"\*\*Table (\d+)\.", raw))
    figs = set(re.findall(r"\*\*Fig\. (\d+)\.", raw))
    if len(tabs) + len(figs) > 10:
        errors.append(f"{len(tabs)} tables + {len(figs)} figures exceed the JACS limit of 10.")
    if not figs:
        warns.append("No figure legends found; Fig. 1 should be the PRISMA flow diagram.")

    # ---- numbers vs flow diagram
    if a.work and os.path.exists(os.path.join(a.work, "prisma_flow.json")):
        flow = json.load(open(os.path.join(a.work, "prisma_flow.json"), encoding="utf-8"))
        sel = body.get("Study selection", "") + body.get("ABSTRACT", "")
        for key in ("identified", "screened", "reports_assessed", "studies_included"):
            v = str(flow.get(key))
            if v and not re.search(rf"\b{re.escape(v)}\b", sel):
                warns.append(f"Flow-diagram count {key} = {v} is not stated in Study selection/Abstract.")

    # ---- PRISMA checklist
    sec_ok = {n: (words(content_text(t)) >= 8 and not PLACEHOLDER.search(t)) for n, t in body.items()}
    sec_ok["TITLE"] = bool(re.search(r"systematic review", title, re.I))
    reg = re.search(r"[^.\n]*(PROSPERO|CRD42|OSF Regist|INPLASY|\bregistered\b|not registered)[^.\n]*\.", raw, re.I)
    rows = ["**Material S1.** Completed PRISMA 2020 checklist", "",
            "| Section and topic | Item # | Checklist item | Location where item is reported |", "|---|---|---|---|"]
    missing_items = []
    for num, topic, item, where in PRISMA:
        if where == "REGISTRATION":
            loc = "Methods (registration statement)" if reg else ""
        elif where == "TITLE":
            loc = "Title" if sec_ok["TITLE"] else ""
        else:
            loc = where if sec_ok.get(where) else ""
        if not loc:
            missing_items.append(num)
        rows.append(f"| {topic} | {num} | {item} | {loc or '**NOT FOUND**'} |")
    rows += ["", "From: Page MJ, McKenzie JE, Bossuyt PM, et al. The PRISMA 2020 statement: an updated guideline for "
             "reporting systematic reviews. BMJ 2021;372:n71. https://doi.org/10.1136/bmj.n71 (CC BY 4.0). "
             "Replace section names with page numbers after typesetting if the journal asks for them."]
    if missing_items:
        warns.append("PRISMA items without a filled location: " + ", ".join(missing_items))
    base = os.path.splitext(a.manuscript)[0]
    open(base + "_PRISMA_checklist.md", "w", encoding="utf-8").write("\n".join(rows) + "\n")

    rep = [f"# Manuscript check: {os.path.basename(a.manuscript)}", "",
           f"Checked {a.today}. Abstract ≈ {wc} words; {len(refs)} references; {len(tabs)} tables; {len(figs)} figures.", ""]
    for label, items in (("ERRORS (fix before submission)", errors), ("WARNINGS", warns), ("NOTES", notes)):
        rep.append(f"## {label} ({len(items)})")
        rep += [f"- {x}" for x in items] or ["- none"]
        rep.append("")
    open(base + "_check.md", "w", encoding="utf-8").write("\n".join(rep))
    print("\n".join(rep))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
