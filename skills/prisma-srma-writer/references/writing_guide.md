# Writing guide: JACS template section by section (PRISMA 2020)

Write in formal academic English, past tense for what was done, sentence case for titles and headings,
numbers with units (n = 120; 95% CI, 0.85–1.06; P=0.03; I2=45%). Every sentence that states a number must be
traceable to a file in the work folder (search_log.json, prisma_flow.json, extraction.csv, rob.csv,
meta/meta_results.csv, grade.csv). Anything not yet known is written as `[TO VERIFY: ...]`, never invented.

## Front matter
* **Title** (PRISMA 1): population, intervention/exposure, comparator or outcome, then the design at the end after a colon:
  "Hydrocortisone for adults with septic shock after emergency surgery: a systematic review and meta-analysis".
  Use "a systematic review" alone when no meta-analysis was done.
* **Running title**: ≤ 50 characters including spaces.
* **Authors, ORCID, correspondence**: from the researcher; placeholders otherwise.
* **Abstract** (PRISMA for Abstracts, 12 items) ≤ 250 words, headings Purpose / Methods / Results / Conclusion,
  no references, no figure/table citations. Methods: eligibility criteria, sources with last search date, RoB tool,
  synthesis method. Results: number of studies and participants, main outcome with summary estimate and 95% CI and
  direction of effect. Conclusion: limitations of evidence (RoB, inconsistency, imprecision), interpretation,
  implications. Registration and funding: add one short sentence at the end of Conclusion or rely on Article
  information if the journal allows (PRISMA abstract items 11–12).
* **Keywords**: 3–6, MeSH terms (check at https://meshb.nlm.nih.gov/search).

## Introduction
* **Background** (item 3): current knowledge and uncertainty; why the review matters for acute care surgery;
  how the intervention might work; earlier systematic reviews on the same question and why a new one is needed
  (new trials, discordant results, surgical population not addressed). Cite recent (≤ 5 years) guidelines,
  trials and reviews found with `srma_search.py background`.
* **Objectives** (item 4): one explicit PICO question; no results here.

## Methods (opening sentence fixed by JACS)
"The systematic review is reported according to the PRISMA (Preferred Reporting Items for Systematic Reviews and
Meta-analyses) guidelines [n]." Then registration (item 24a–c): "The protocol was registered in PROSPERO
(CRDxxxxxxxxxx)" or "The review was not registered and no protocol was prepared"; amendments, or "none".

* **Eligibility criteria** (item 5): PICO + designs + setting + follow-up; report characteristics (years,
  language, publication status). State the full-text availability restriction here:
  "Only reports whose full text was accessible through PubMed Central, KoreaMed (KoreaMed Synapse or the
  publisher's open-access site) or an open licence registered in Crossref were eligible." Say how studies were
  grouped for each synthesis.
* **Information sources** (item 6): each source, platform/interface, coverage dates, date last searched
  (from search_log.json). Mention citation searching or other methods only if done.
* **Search strategy** (item 7): describe the concept blocks and limits; full strings in Supplementary Table S1
  (`search_strategy.md` produced by prisma_flow.py).
* **Selection process** (item 8): number of reviewers per record and per report, independence, disagreement
  resolution; automation: "Claude (Anthropic) or Gemini in Antigravity IDE suggested title/abstract decisions
  against the eligibility criteria; two reviewers independently confirmed or overturned every suggestion" —
  describe exactly what was done, never more.
* **Data collection process** (item 9): reviewers, piloted form, independence, contact with authors, AI-assisted
  extraction and how it was verified (every value checked against the source PDF).
* **Data items** (item 10a/b): define each outcome (measure, time point; which result was chosen when several
  were reported) and other variables (participants, intervention dose/timing, setting, funding); assumptions for
  missing data.
* **Study risk of bias assessment** (item 11): tool by design — RoB 2 (randomized trials; domains: randomization
  process, deviations from intended interventions, missing outcome data, measurement of the outcome, selection of
  the reported result; overall low / some concerns / high), ROBINS-I (non-randomized interventions), Newcastle-Ottawa
  Scale (cohort/case-control), QUADAS-2 (diagnostic accuracy), QUIPS (prognostic factors); reviewers and independence.
* **Effect measures** (item 12): RR (or OR) for binary, MD (same scale) or SMD (different scales) for continuous,
  HR for time-to-event.
* **Synthesis methods** (item 13a–f):
  13a which studies entered each synthesis; 13b conversions (median/IQR to mean/SD, zero-cell correction);
  13c tables and forest plots; 13d model and rationale — "Random-effects meta-analysis was performed because
  clinical and methodological diversity was expected. Effect estimates were pooled with the inverse-variance method;
  the between-study variance (τ2) was estimated with restricted maximum likelihood and 95% CIs with the
  Hartung-Knapp-Sidik-Jonkman method with an ad hoc variance correction. A continuity correction of 0.5 was applied
  to studies with zero events. Heterogeneity was quantified with τ2, I2 and Cochran Q, and Hartung-Knapp-based 95%
  prediction intervals were calculated when three or more studies were pooled. Analyses used R (version x) with the meta package (version y)" (versions from
  meta/software.txt); 13e subgroup analyses (pre-specified factors, interaction test); 13f sensitivity analyses
  (leave-one-out, excluding high risk of bias). Label post hoc analyses as post hoc.
* **Reporting bias assessment** (item 14): funnel plot and Egger test (Harbord for OR) only when ≥ 10 studies;
  comparison with registered outcomes for selective reporting.
* **Certainty assessment** (item 15): GRADE (risk of bias, inconsistency, indirectness, imprecision, publication
  bias; high/moderate/low/very low), reviewers, software (GRADEpro GDT) if used.

## Results
* **Study selection** (16a/16b): numbers from prisma_flow.json (draft in study_selection.md), Fig. 1 = flow
  diagram; name studies that nearly met criteria and why they were excluded.
* **Study characteristics** (17): Table 1 (study, country, design, n, intervention, comparator, outcomes,
  follow-up), each study cited with its reference number.
* **Risk of bias in studies** (18): Fig. 2 (traffic-light or summary plot) and a short text summary by domain.
* **Results of individual studies** (19): per study, group summaries and effect with CI (forest plots or table).
* **Results of syntheses** (20a–d): for each outcome — contributing studies and their RoB, pooled estimate with
  95% CI, P, τ2/I2, prediction interval, direction ("favouring hydrocortisone"); heterogeneity investigations;
  sensitivity analyses. Take sentences from meta/meta_results.md and check them against the forest plots.
* **Reporting biases** (21) and **Certainty of evidence** (22): funnel results or why not done; Summary of
  Findings table (outcome, studies, participants, effect, certainty, reasons for downgrading).

## Discussion
* Interpretation in the context of other evidence (23a) — compare with previous reviews and guidelines,
  explain differences; Limitations of the evidence (23b) and of the review process (23c) — always include the
  restriction to accessible full texts and the four sources, AI assistance, language; Conclusions with implications
  for practice, policy and research (23d). Do not claim more certainty than GRADE supports.

## Article information
CRediT roles for every author; conflicts of interest; funding (or "The authors received no financial support for
this study."); data availability (extraction sheet and R code are best shared as supplementary files or in a
repository — PRISMA 27); acknowledgments; AI-use statement (below); Material S1 = completed PRISMA checklist
(`*_PRISMA_checklist.md` from check_manuscript.py), Table S1 = search strategies.

**AI-use disclosure (example)**: "Generative artificial intelligence (Claude, Anthropic; Gemini, Google, in
Antigravity IDE) was used to draft search strings, suggest screening decisions, pre-fill the data extraction form
and draft parts of the manuscript. All suggestions were verified against the source articles by the authors, who
take full responsibility for the content. AI tools are not listed as authors." Adjust to what was actually done.

## References (JACS / Vancouver)
* Numbered in order of first citation, cited as [1], [3–6,8] with an en dash for ranges; ≤ 100 references.
* Format: `Kim YH, Cho HR, Ko BK, et al. Title in sentence case. J Acute Care Surg 2015;5:15–8. https://doi.org/...`
  (first three authors then "et al." when more than six; NLM journal abbreviations; DOI or URL whenever possible).
* **Recency rule for this skill**: background references (Introduction, Discussion, rationale) are limited where
  possible to the last 5 years. Included studies are cited whatever their year, and method sources (PRISMA 2020,
  RoB 2, ROBINS-I, GRADE, Cochrane Handbook, estimator papers, R packages) are cited as the original source.
  The review's included studies and the background references are different lists.
* Every reference must exist: run `verify_references.py`; never keep a reference that cannot be found.

## Tables and figures
Total tables + figures ≤ 10. Table title above the table; footnotes in the order: general note, abbreviations,
specific notes (a), b)...), significance symbols, source note. Figure legends below the reference list
("**Fig. 1.** PRISMA 2020 flow diagram of study selection.").
