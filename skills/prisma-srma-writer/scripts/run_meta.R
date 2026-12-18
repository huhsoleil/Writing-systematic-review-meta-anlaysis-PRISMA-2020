# run_meta.R — pairwise random-effects meta-analysis for every outcome in an extraction table
#
# Usage (RStudio Console or terminal):
#   Rscript run_meta.R extraction.csv out_dir [binary_sm] [continuous_sm]
#   e.g. Rscript run_meta.R work/extraction.csv work/meta RR MD
#
# Input: one row per study per outcome (see assets/extraction_template.csv)
#   outcome, study, year, ref, design, subgroup, rob_overall, type,
#   event_e, n_e, event_c, n_c,            (type = binary)
#   mean_e, sd_e, mean_c, sd_c,            (type = continuous; n_e and n_c as well)
#   te, se_te, sm                          (type = generic: log scale for HR/RR/OR)
#
# Output in out_dir:
#   meta_results.csv          one row per outcome (k, N, pooled effect, 95% CI, P, I2, tau2, PI,
#                             small-study test, leave-one-out range, sensitivity without high RoB,
#                             subgroup interaction P)
#   meta_results.md           the same results written as Results-ready sentences
#   forest_<outcome>.png      forest plot, 300 dpi
#   funnel_<outcome>.png      funnel plot (only when k >= 10)
#   software.txt              R and package versions for the Methods section
#
# Model (state these in Synthesis methods, PRISMA item 13d):
#   random-effects inverse-variance model; REML estimator of tau^2; Hartung-Knapp(-Sidik-Jonkman)
#   adjustment of the CI with the ad hoc variance correction (never narrower than the Wald CI);
#   0.5 continuity correction for zero cells; I^2, tau^2 and Cochran Q for heterogeneity;
#   95% prediction interval (HK-based, t distribution with k-1 df) when k >= 3;
#   Egger test (Harbord for odds ratios) for small-study effects when k >= 10.

suppressPackageStartupMessages({
  if (!requireNamespace("meta", quietly = TRUE)) {
    install.packages("meta", repos = "https://cloud.r-project.org")
  }
  library(meta)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2) stop("Usage: Rscript run_meta.R extraction.csv out_dir [binary_sm] [continuous_sm]")
infile <- args[1]
outdir <- args[2]
sm_bin <- if (length(args) >= 3) args[3] else "RR"
sm_cont <- if (length(args) >= 4) args[4] else "MD"
dir.create(outdir, showWarnings = FALSE, recursive = TRUE)

dat <- read.csv(infile, stringsAsFactors = FALSE, check.names = FALSE, fileEncoding = "UTF-8-BOM")
names(dat) <- tolower(trimws(names(dat)))
need <- c("outcome", "study", "type")
miss <- setdiff(need, names(dat))
if (length(miss)) stop("Missing columns: ", paste(miss, collapse = ", "))
for (cc in c("year", "subgroup", "rob_overall", "sm", "ref")) if (!cc %in% names(dat)) dat[[cc]] <- NA
num <- c("event_e", "n_e", "event_c", "n_c", "mean_e", "sd_e", "mean_c", "sd_c", "te", "se_te")
for (cc in num) {
  if (!cc %in% names(dat)) dat[[cc]] <- NA
  dat[[cc]] <- suppressWarnings(as.numeric(dat[[cc]]))
}
dat$label <- ifelse(is.na(dat$year) | dat$year == "", dat$study, paste0(dat$study, " (", dat$year, ")"))

relative <- function(sm) sm %in% c("RR", "OR", "HR", "IRR", "ROM")
fmt <- function(x, d = 2) ifelse(is.na(x), "NA", formatC(x, format = "f", digits = d))
fmt_tau <- function(x) ifelse(is.na(x), "NA", ifelse(x > 0 & x < 0.001, "<0.001", formatC(x, format = "f", digits = 3)))
ci <- function(lo, hi) if (!is.na(lo) && lo < 0) paste0(fmt(lo), " to ", fmt(hi)) else paste0(fmt(lo), "\u2013", fmt(hi))
fmtp <- function(p) ifelse(is.na(p), "NA", ifelse(p < 0.001, "<0.001", formatC(p, format = "f", digits = 3)))
safe <- function(expr) tryCatch(expr, error = function(e) NULL)
slug <- function(s) gsub("[^A-Za-z0-9]+", "_", s)

fit_one <- function(d) {
  type <- tolower(d$type[1])
  common_args <- list(studlab = d$label, data = d, common = FALSE, random = TRUE,
                      method.tau = "REML", method.random.ci = "HK", adhoc.hakn.ci = "se",
                      prediction = nrow(d) >= 3)
  if (packageVersion("meta") >= "7.0-0") {  # HK-based prediction interval (meta >= 7)
    common_args$method.predict <- "HK"
    common_args$adhoc.hakn.pi <- "se"
  }
  if (type == "binary") {
    do.call(metabin, c(list(event.e = d$event_e, n.e = d$n_e, event.c = d$event_c, n.c = d$n_c,
                            sm = sm_bin, method = "MH"), common_args))
  } else if (type == "continuous") {
    do.call(metacont, c(list(n.e = d$n_e, mean.e = d$mean_e, sd.e = d$sd_e,
                             n.c = d$n_c, mean.c = d$mean_c, sd.c = d$sd_c, sm = sm_cont), common_args))
  } else if (type == "generic") {
    sm <- ifelse(is.na(d$sm[1]) || d$sm[1] == "", "HR", d$sm[1])
    do.call(metagen, c(list(TE = d$te, seTE = d$se_te, sm = sm), common_args))
  } else stop("Unknown type '", type, "' (use binary, continuous or generic)")
}

back <- function(m, x) if (relative(m$sm)) exp(x) else x

rows <- list()
md <- c("# Meta-analysis results", "",
        paste0("Generated ", format(Sys.time(), "%Y-%m-%d %H:%M"), " from ", basename(infile), ". ",
               "Verify every number against the forest plots before using it in the manuscript."), "")

for (oc in unique(dat$outcome)) {
  d <- dat[dat$outcome == oc, ]
  k <- nrow(d)
  m <- safe(fit_one(d))
  if (is.null(m)) {
    md <- c(md, paste0("## ", oc), "", "Model could not be fitted: check the extracted numbers.", "")
    next
  }
  ntot <- sum(c(d$n_e, d$n_c), na.rm = TRUE)
  est <- back(m, m$TE.random); lo <- back(m, m$lower.random); hi <- back(m, m$upper.random)
  pil <- if (k >= 3) back(m, m$lower.predict) else NA
  piu <- if (k >= 3) back(m, m$upper.predict) else NA
  # small-study effects
  egger <- NA
  if (k >= 10) {
    mb <- safe(metabias(m, method.bias = ifelse(m$sm == "OR", "Harbord", "Egger"), k.min = 10))
    if (!is.null(mb)) egger <- mb$pval
    png(file.path(outdir, paste0("funnel_", slug(oc), ".png")), width = 1800, height = 1500, res = 300)
    funnel(m, studlab = FALSE)
    dev.off()
  }
  # leave-one-out
  loo_min <- NA; loo_max <- NA
  if (k >= 3) {
    li <- safe(metainf(m, pooled = "random"))
    if (!is.null(li)) {
      te <- li$TE[seq_len(k)]
      loo_min <- back(m, min(te, na.rm = TRUE)); loo_max <- back(m, max(te, na.rm = TRUE))
    }
  }
  # sensitivity: exclude high risk of bias
  sens <- c(NA, NA, NA, NA)
  hr <- tolower(trimws(as.character(d$rob_overall))) %in% c("high", "high risk", "serious", "critical")
  if (any(hr) && sum(!hr) >= 2) {
    ms <- safe(update(m, subset = !hr))
    if (!is.null(ms)) sens <- c(sum(!hr), back(m, ms$TE.random), back(m, ms$lower.random), back(m, ms$upper.random))
  }
  # subgroup
  p_sub <- NA
  sg <- as.character(d$subgroup)
  if (sum(!is.na(sg) & sg != "") == k && length(unique(sg)) >= 2) {
    msg <- safe(update(m, subgroup = sg))
    if (!is.null(msg)) p_sub <- msg$pval.Q.b.random
  }
  # forest plot
  h <- max(1500, 600 + 160 * k)
  png(file.path(outdir, paste0("forest_", slug(oc), ".png")), width = 3000, height = h, res = 300)
  safe(forest(m, prediction = k >= 3, print.tau2 = TRUE, print.I2 = TRUE,
              label.e = "Intervention", label.c = "Control",
              label.left = "Favours intervention", label.right = "Favours control"))
  dev.off()

  rows[[length(rows) + 1]] <- data.frame(
    outcome = oc, type = d$type[1], sm = m$sm, k = k, participants = ntot,
    estimate = est, ci_lower = lo, ci_upper = hi, p_value = m$pval.random,
    I2 = m$I2 * 100, tau2 = m$tau2, p_heterogeneity = m$pval.Q,
    pi_lower = pil, pi_upper = piu, small_study_p = egger,
    loo_min = loo_min, loo_max = loo_max,
    sens_k = sens[1], sens_estimate = sens[2], sens_lower = sens[3], sens_upper = sens[4],
    subgroup_p = p_sub, stringsAsFactors = FALSE)

  dir_txt <- if (is.na(lo) || is.na(hi)) "" else if ((relative(m$sm) && hi < 1) || (!relative(m$sm) && hi < 0)) {
    " The pooled estimate was below the null value."
  } else if ((relative(m$sm) && lo > 1) || (!relative(m$sm) && lo > 0)) {
    " The pooled estimate was above the null value."
  } else " The confidence interval included the null value."
  npart <- if (ntot > 0) paste0(" (", ntot, " participants)") else " (participant numbers not extracted)"
  if (k == 1) {
    sent <- paste0("For ", oc, ", only one study", npart, " contributed: ", m$sm, " ", fmt(est),
                   " (95% CI, ", ci(lo, hi), "; P=", fmtp(m$pval.random), "); no pooling was done.")
  } else {
    sent <- paste0("For ", oc, ", ", k, " studies", npart, " were pooled: ", m$sm, " ", fmt(est),
                   " (95% CI, ", ci(lo, hi), "; P=", fmtp(m$pval.random), "; I2=", fmt(m$I2 * 100, 0),
                   "%, tau2", ifelse(grepl("^<", fmt_tau(m$tau2)), "", "="), fmt_tau(m$tau2), ")",
                   ifelse(k >= 3, paste0("; 95% prediction interval, ", ci(pil, piu)), ""), ".", dir_txt)
  }
  if (!is.na(loo_min)) sent <- paste0(sent, " Leave-one-out estimates ranged from ", fmt(loo_min), " to ", fmt(loo_max), ".")
  if (!is.na(sens[1])) sent <- paste0(sent, " Excluding studies at high risk of bias (", sens[1], " studies left) gave ",
                                      m$sm, " ", fmt(sens[2]), " (95% CI, ", ci(sens[3], sens[4]), ").")
  if (!is.na(p_sub)) sent <- paste0(sent, " Test for subgroup differences: P=", fmtp(p_sub), ".")
  if (!is.na(egger)) sent <- paste0(sent, " Small-study effects test: P=", fmtp(egger), ".")
  if (k > 1 && k < 10) sent <- paste0(sent, " With fewer than 10 studies, funnel-plot asymmetry was not tested.")
  md <- c(md, paste0("## ", oc), "", sent, "", paste0("Figure: forest_", slug(oc), ".png"), "")
}

if (length(rows)) {
  res <- do.call(rbind, rows)
  write.csv(res, file.path(outdir, "meta_results.csv"), row.names = FALSE)
}
writeLines(md, file.path(outdir, "meta_results.md"))
writeLines(c(R.version.string, paste0("meta ", as.character(packageVersion("meta")))),
           file.path(outdir, "software.txt"))
cat("Done. Results in", outdir, "\n")
