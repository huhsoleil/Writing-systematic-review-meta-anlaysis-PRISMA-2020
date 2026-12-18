#!/usr/bin/env python3
"""Offline tests for the skill scripts (no network). Run: python tests/test_offline.py"""
import csv
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import srma_search as S  # noqa: E402
import prisma_flow as P  # noqa: E402
import check_manuscript as C  # noqa: E402
import fetch_fulltext as F  # noqa: E402

PUBMED_XML = b"""<?xml version="1.0"?><PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>29490185</PMID>
<Article><Journal><JournalIssue><PubDate><Year>2018</Year></PubDate></JournalIssue><Title>N Engl J Med</Title>
<ISOAbbreviation>N Engl J Med</ISOAbbreviation></Journal><ArticleTitle>Adjunctive glucocorticoid therapy in patients with septic shock.</ArticleTitle>
<ELocationID EIdType="doi">10.1056/NEJMoa1705835</ELocationID><Abstract><AbstractText Label="BACKGROUND">Whether hydrocortisone reduces mortality is unclear.</AbstractText></Abstract>
<AuthorList><Author><LastName>Venkatesh</LastName><Initials>B</Initials></Author><Author><CollectiveName>ADRENAL Trial Investigators</CollectiveName></Author></AuthorList>
<PublicationTypeList><PublicationType>Randomized Controlled Trial</PublicationType></PublicationTypeList></Article></MedlineCitation>
<PubmedData><ArticleIdList><ArticleId IdType="pubmed">29490185</ArticleId><ArticleId IdType="doi">10.1056/NEJMoa1705835</ArticleId></ArticleIdList></PubmedData></PubmedArticle>
<PubmedArticle><MedlineCitation><PMID>11111111</PMID><Article><Journal><JournalIssue><PubDate><MedlineDate>2021 Jan-Feb</MedlineDate></PubDate></JournalIssue><Title>X</Title></Journal>
<ArticleTitle>An open access trial of hydrocortisone and fludrocortisone</ArticleTitle></Article></MedlineCitation>
<PubmedData><ArticleIdList><ArticleId IdType="pmc">PMC7654321</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>"""

PMC_SUMMARY = {"result": {"uids": ["7654321", "999"], "7654321": {"title": "An open access trial of hydrocortisone and fludrocortisone",
               "pubdate": "2021 Feb", "source": "X", "authors": [{"name": "Kim A"}],
               "articleids": [{"idtype": "pmid", "value": "11111111"}, {"idtype": "pmcid", "value": "PMC7654321"}]},
               "999": {"title": "Steroids in shock: a Korean cohort", "pubdate": "2023", "source": "Acute Crit Care",
                       "authors": [], "articleids": [{"idtype": "doi", "value": "10.4266/acc.2023.0001"},
                                                     {"idtype": "pmid", "value": "0"}]}}}

CROSSREF_ITEMS = [
    {"DOI": "10.4266/ACC.2023.0001", "title": ["Steroids in shock: a Korean cohort"], "issued": {"date-parts": [[2023]]},
     "license": [{"URL": "https://creativecommons.org/licenses/by-nc/4.0/"}], "link": [{"URL": "https://x/pdf", "content-type": "application/pdf"}]},
    {"DOI": "10.1000/closed", "title": ["A closed-access paper on steroids"], "issued": {"date-parts": [[2022]]},
     "license": [{"URL": "https://www.elsevier.com/tdm/userlicense/1.0/"}]},
]


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("ok -", msg)


def test_parsers():
    pm = S.parse_pubmed_xml(PUBMED_XML)
    check(len(pm) == 2 and pm[0]["doi"] == "10.1056/nejmoa1705835", "PubMed XML parsed with DOI")
    check(pm[1]["year"] == "2021" and pm[1]["pmcid"] == "PMC7654321", "MedlineDate year and PMCID")
    check("ADRENAL Trial Investigators" in pm[0]["authors"], "collective author kept")
    pmc = S.parse_pmc_esummary(PMC_SUMMARY)
    check(pmc[1]["pmid"] == "" and pmc[1]["pmcid"] == "PMC999", "PMC esummary: pmid 0 dropped, PMCID built")
    km = S.parse_koreamed_html(open(os.path.join(HERE, "fixtures", "koreamed_xml_page.html"), encoding="utf-8").read())
    check(len(km) == 1 and km[0]["kmid"] == "2569433" and km[0]["doi"] == "10.4266/acc.003576", "KoreaMed XML block parsed")
    check("P<0.001" in km[0]["abstract"] and "R&D" in km[0]["abstract"], "KoreaMed double-escaped entities decoded")
    check(km[0]["authors"].startswith("Thang NVV"), "KoreaMed author initials")
    cr = [S.crossref_item_to_record(i) for i in CROSSREF_ITEMS]
    check(cr[0]["fulltext_status"] == "yes" and cr[1]["fulltext_status"] == "no", "Crossref open-licence rule")
    return pm, pmc, km, cr


def test_dedupe(pm, pmc, km, cr):
    for r in pm:
        r["fulltext_status"] = "yes" if r["pmcid"] else "no"
    allr = pm + pmc + km + cr
    uniq, dup = S.dedupe(allr)
    check(dup == 2, f"two duplicates merged (got {dup})")
    m = [u for u in uniq if u["doi"] == "10.4266/acc.2023.0001"][0]
    check("PubMed Central" in m["sources"] and "Crossref" in m["sources"], "sources combined on merge")
    return uniq


def test_pipeline(uniq):
    work = tempfile.mkdtemp()
    log = [{"source": "PubMed", "query": "q", "date_run": "2026-12-18", "hits": 2, "retrieved": 2},
           {"source": "PubMed Central", "query": "q", "date_run": "2026-12-18", "hits": 2, "retrieved": 2},
           {"source": "KoreaMed", "query": "q", "date_run": "2026-12-18", "hits": 1, "retrieved": 1},
           {"source": "Crossref", "query": "q", "date_run": "2026-12-18", "hits": 999, "retrieved": 2}]
    av = [r for r in uniq if r["fulltext_status"] == "yes"]
    no = [r for r in uniq if r["fulltext_status"] != "yes"]
    S.save_all(work, log, av, no, 2, {})
    rows = S.read_csv(os.path.join(work, "records.csv"))
    check(all(r["record_id"] for r in rows), "record ids assigned")
    rc = P.main([work])
    check(rc == 1, "prisma_flow refuses when screening decisions are missing")
    for i, r in enumerate(rows):
        r["ta_decision"] = "include" if i < 2 else "exclude"
        if i < 2:
            r["ft_retrieved"] = "yes"
            r["ft_decision"] = "include" if i == 0 else "exclude"
            r["ft_reason"] = "" if i == 0 else "wrong comparator"
    S.write_csv(os.path.join(work, "records.csv"), rows)
    rc = P.main([work])
    check(rc == 0 and os.path.exists(os.path.join(work, "prisma_flow.svg")), "flow diagram written when counts add up")
    flow = json.load(open(os.path.join(work, "prisma_flow.json")))
    check(flow["studies_included"] == 1 and flow["reports_excluded"] == {"wrong comparator": 1}, "flow counts")
    ris = os.path.join(work, "embase.ris")
    open(ris, "w").write("TY  - JOUR\nTI  - Adjunctive glucocorticoid therapy in patients with septic shock\nPY  - 2018\n"
                         "DO  - 10.1056/NEJMoa1705835\nER  - \nTY  - JOUR\nTI  - A new Embase-only randomised trial of hydrocortisone\n"
                         "PY  - 2024\nDO  - 10.1234/emb.1\nER  - \n")
    S.main(["import", work, ris, "--source", "Embase", "--query", "'septic shock'/exp", "--date", "2026-12-20", "--offline"])
    counts = json.load(open(os.path.join(work, "prisma_counts.json")))
    check(counts["identification"]["databases"]["Embase"] == 2 and counts["removed_before_screening"]["duplicates"] == 3,
          "import from another database updates counts and duplicates")
    shutil.rmtree(work)


def test_jats():
    x = (b"<pmc-articleset><article><front><article-meta><title-group><article-title>T</article-title></title-group>"
         b"<abstract><p>Abs.</p></abstract></article-meta></front><body><sec><title>Methods</title><p>We did X.</p>"
         b"<table-wrap><label>Table 1</label><caption><p>Baseline</p></caption><table><tr><th>A</th><th>B</th></tr>"
         b"<tr><td>1</td><td>2</td></tr></table></table-wrap></sec></body></article></pmc-articleset>")
    t = F.jats_to_text(x)
    check("# Methods" in t and "1 | 2" in t and "ABSTRACT" in t, "JATS converted to text with tables")


def test_manuscript():
    tmp = tempfile.mkdtemp()
    ms = os.path.join(tmp, "ms.md")
    open(ms, "w").write(SAMPLE)
    rc = C.main([ms, "--today", "2026-12-18"])
    rep = open(os.path.join(tmp, "ms_check.md")).read()
    check("older than 5 years" in rep and "[3] 2015" in rep, "old background reference flagged")
    check("PRISMA 2020 statement" not in rep.split("older than")[1][:200] if "older than" in rep else True,
          "method standard exempt")
    check("Running title has" not in rep and "Abstract has about" not in rep, "front matter within limits")
    cl = open(os.path.join(tmp, "ms_PRISMA_checklist.md")).read()
    check("| Title | 1 |" in cl and "Eligibility criteria |" in cl, "PRISMA checklist written")
    print(rep)
    shutil.rmtree(tmp)


SAMPLE = """**Hydrocortisone for adults with septic shock after surgery: a systematic review and meta-analysis**

**Running title:** Hydrocortisone in surgical septic shock

**ABSTRACT**

**Purpose:** To assess whether hydrocortisone reduces 28-day mortality in surgical patients with septic shock.

**Methods:** We searched PubMed, PubMed Central, KoreaMed and Crossref on December 18, 2026 for randomized trials. Risk of bias was assessed with RoB 2. Risk ratios were pooled with random-effects models.

**Results:** Five trials with 2,100 participants were included. Hydrocortisone did not reduce mortality (risk ratio 0.95; 95% CI, 0.85-1.06).

**Conclusion:** Evidence of moderate certainty shows little or no effect on mortality. Registration: PROSPERO CRD420261234567. Funding: none.

**Keywords:** Septic shock; Hydrocortisone; Surgery; Meta-analysis

**INTRODUCTION**

**Background**

Septic shock after surgery remains common and lethal [1]. Corticosteroids are recommended in guidelines [2], but older trials were small [3].

**Objectives**

We assessed the effect of hydrocortisone versus placebo on mortality in adults with septic shock after surgery.

**METHODS**

The systematic review is reported according to the PRISMA guidelines [4]. The protocol was registered in PROSPERO (CRD420261234567); there were no amendments to the protocol.

**Eligibility criteria**

Randomized trials of adults with septic shock comparing hydrocortisone with placebo or usual care were eligible.

**Information sources**

PubMed, PubMed Central, KoreaMed and Crossref were searched on December 18, 2026 without language limits.

**Search strategy**

The full search strings for each source are given in Supplementary Table S1 with filters and limits.

**Selection process**

Two reviewers independently screened titles and abstracts; Claude (Anthropic) suggested decisions that both reviewers verified.

**Data collection process**

Two reviewers extracted data independently using a piloted form and resolved disagreements by discussion.

**Data items**

The primary outcome was 28-day all-cause mortality; secondary outcomes were shock reversal and adverse events.

**Study risk of bias assessment**

Two reviewers used the RoB 2 tool independently for each outcome and resolved disagreements by consensus [5].

**Effect measures**

Risk ratios with 95% confidence intervals were used for binary outcomes in all analyses.

**Synthesis methods**

Random-effects meta-analysis with REML and Hartung-Knapp adjustment was done in R with the meta package [6].

**Reporting bias assessment**

Funnel plots were planned when ten or more studies contributed to a meta-analysis.

**Certainty assessment**

The certainty of evidence for each outcome was rated with the GRADE approach by two reviewers [7].

**RESULTS**

**Study selection**

The searches identified 120 records; 100 were screened and 5 studies were included (Fig. 1).

**Study characteristics**

The five trials enrolled 2,100 participants in eight countries between 2008 and 2024 (Table 1).

**Risk of bias in studies**

Two trials were at low risk of bias and three raised some concerns in the randomization domain.

**Results of individual studies**

Study-level risk ratios and confidence intervals are shown in the forest plot for every outcome.

**Results of syntheses**

Hydrocortisone did not reduce mortality (risk ratio 0.95; 95% CI, 0.85–1.06; I2=0%) across five trials.

**Reporting biases**

Funnel plots were not drawn because fewer than ten studies contributed to each analysis.

**Certainty of evidence**

The certainty of evidence was moderate for mortality, downgraded once for imprecision of the estimate.

**DISCUSSION**

Our findings agree with recent large trials and guideline updates on corticosteroids in septic shock [2].

**Limitations**

Only reports with accessible full text were included, which may introduce availability bias in this review.

**Conclusions**

Hydrocortisone probably has little effect on mortality but may speed shock reversal in surgical patients.

**ARTICLE INFORMATION**

**Author contributions**

Conceptualization: GDH. Writing–original draft: GDH. Writing–review & editing: all authors.

**Conflicts of interest**

The authors have no conflicts of interest to declare.

**Funding**

The authors received no financial support for this study.

**Data availability**

The data used in this study are available in the supplementary materials of this article.

**Acknowledgments**

Generative AI (Claude, Anthropic) was used to draft text; the authors verified all content and take responsibility.

**Supplementary materials**

**Material S1.** Completed PRISMA checklist and search strategies for each database.

**REFERENCES**

1. Kim A, Lee B. Postoperative sepsis outcomes. J Acute Care Surg 2024;14:1–8. https://doi.org/10.1/a
2. Evans L, Rhodes A. Surviving sepsis campaign guideline update. Crit Care Med 2025;53:1–20. https://doi.org/10.1/b
3. Old C. A small trial of steroids. Lancet 2015;1:1–2. https://doi.org/10.1/c
4. Page MJ, McKenzie JE, Bossuyt PM, et al. The PRISMA 2020 statement: an updated guideline for reporting systematic reviews. BMJ 2021;372:n71. https://doi.org/10.1136/bmj.n71
5. Sterne JAC, Savovic J, Page MJ, et al. RoB 2: a revised tool for assessing risk of bias in randomised trials. BMJ 2019;366:l4898. https://doi.org/10.1136/bmj.l4898
6. Balduzzi S, Rucker G, Schwarzer G. How to perform a meta-analysis with R: a practical tutorial. Evid Based Ment Health 2019;22:153–60. https://doi.org/10.1136/ebmental-2019-300117
7. Guyatt GH, Oxman AD, Vist GE, et al. GRADE: an emerging consensus on rating quality of evidence. BMJ 2008;336:924–6. https://doi.org/10.1136/bmj.39489.470347.AD

**FIGURE LEGENDS**

**Fig. 1.** PRISMA 2020 flow diagram of study selection.

**Table 1.** Characteristics of included studies
"""

if __name__ == "__main__":
    pm, pmc, km, cr = test_parsers()
    uniq = test_dedupe(pm, pmc, km, cr)
    test_pipeline(uniq)
    test_jats()
    test_manuscript()
    print("\nALL OFFLINE TESTS PASSED")
