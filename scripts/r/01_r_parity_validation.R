#!/usr/bin/env Rscript
# Day 2 (Part 1): Cross-language Python vs. R HC3 Parity Validation
#
# Reads data/processed/upi_monthly_clean.csv, excludes partial month-to-date
# observations (is_partial_month == TRUE; December 2026), fits both seasonal
# log-linear OLS models with MacKinnon-White HC3 robust standard errors via
# sandwich::vcovHC(..., type = "HC3") + lmtest::coeftest() + broom::tidy(),
# and verifies exact numerical parity (< 1e-5) against Day 1 Python estimates.

suppressPackageStartupMessages({
  library(tidyverse)
  library(broom)
  library(sandwich)
  library(lmtest)
})

options(width = 160)

# Resolve repository root dynamically so script runs cleanly from any cwd
get_repo_root <- function() {
  cmd_args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", cmd_args, value = TRUE)
  if (length(file_arg) > 0) {
    script_path <- normalizePath(sub("^--file=", "", file_arg[1]), mustWork = FALSE)
    return(normalizePath(file.path(dirname(script_path), "..", ".."), mustWork = TRUE))
  }
  normalizePath(".", mustWork = TRUE)
}

repo_root <- get_repo_root()
csv_path <- file.path(repo_root, "data", "processed", "upi_monthly_clean.csv")
stopifnot(file.exists(csv_path))

raw_df <- readr::read_csv(csv_path, show_col_types = FALSE) %>%
  arrange(date)

partial_df <- raw_df %>% filter(is_partial_month)
reg_df <- raw_df %>%
  filter(!is_partial_month) %>%
  arrange(date) %>%
  mutate(
    cal_month = as.integer(cal_month),
    t_months = (as.integer(year) - as.integer(first(year))) * 12L +
      (cal_month - first(cal_month))
  )

cat(strrep("=", 86), "\n", sep = "")
cat("1. PANEL VERIFICATION\n")
cat(strrep("=", 86), "\n", sep = "")
cat(sprintf("Input CSV             : %s\n", csv_path))
cat(sprintf("Total rows read       : %d (%s to %s)\n", nrow(raw_df), min(raw_df$date), max(raw_df$date)))
cat(sprintf("Complete months used  : %d (%s to %s)\n", nrow(reg_df), min(reg_df$date), max(reg_df$date)))
cat(sprintf("Excluded partial rows : %d (%s)\n\n", nrow(partial_df), paste(partial_df$month_label, collapse = ", ")))

stopifnot(nrow(reg_df) == 68L)
stopifnot(min(reg_df$date) == as.Date("2021-04-01"))
stopifnot(max(reg_df$date) == as.Date("2026-11-01"))

# Ensure reference level for factor(cal_month) is 1 (January), matching Python C(cal_month)
reg_df <- reg_df %>%
  mutate(cal_month = factor(cal_month, levels = 1:12))

fit_hc3_model <- function(formula_obj, data, label) {
  mod <- lm(formula_obj, data = data)
  vc_hc3 <- sandwich::vcovHC(mod, type = "HC3")
  ct_hc3 <- lmtest::coeftest(mod, vcov. = vc_hc3)
  tidied <- broom::tidy(ct_hc3)
  gl <- summary(mod)

  b1 <- tidied %>% filter(term == "t_months") %>% pull(estimate)
  mom_pct <- (exp(b1) - 1) * 100
  ann_pct <- (exp(12 * b1) - 1) * 100

  cat(sprintf("--- %s ---\n", label))
  cat(sprintf("Formula      : %s (11 calendar-month controls; ref: Jan)\n", deparse(formula_obj)))
  cat(sprintf(
    "Observations : %d | df.resid: %d | R²: %.6f | Adj. R²: %.6f | Cov: HC3\n",
    stats::nobs(mod), mod$df.residual, gl$r.squared, gl$adj.r.squared
  ))
  print(
    tidied %>%
      filter(term %in% c("(Intercept)", "t_months")) %>%
      mutate(
        estimate = sprintf("%+.6f", estimate),
        std.error = sprintf("%.6f", std.error),
        statistic = sprintf("%+.3f", statistic),
        p.value = sprintf("%.3e", p.value)
      ) %>%
      as.data.frame(),
    row.names = FALSE
  )
  cat(sprintf("Derived rate : MoM = %+.2f%% | Annualized = %+.2f%%\n\n", mom_pct, ann_pct))

  list(
    model = mod,
    tidied = tidied,
    r2 = unname(gl$r.squared),
    adj_r2 = unname(gl$adj.r.squared)
  )
}

cat(strrep("=", 86), "\n", sep = "")
cat("2. R HC3 SEASONAL OLS ESTIMATES (lm + sandwich::vcovHC + lmtest::coeftest + broom::tidy)\n")
cat(strrep("=", 86), "\n", sep = "")

res_vol <- fit_hc3_model(
  log(daily_volume_mn) ~ t_months + factor(cal_month),
  reg_df,
  "Model A: Daily Volume (log(daily_volume_mn))"
)
res_tkt <- fit_hc3_model(
  log(avg_ticket_inr) ~ t_months + factor(cal_month),
  reg_df,
  "Model B: Average Ticket Size (log(avg_ticket_inr))"
)

# Day 1 Python statsmodels (cov_type = "HC3") exact reference estimates
extract_term <- function(res, term_name, col) {
  res$tidied %>% filter(term == term_name) %>% pull({{ col }})
}

parity_tbl <- tibble::tribble(
  ~Model,              ~Metric,              ~R_Estimate,                                   ~Python_Estimate,
  "Daily Volume",      "Intercept",          extract_term(res_vol, "(Intercept)", estimate),   +4.819393759900,
  "Daily Volume",      "Intercept HC3 SE",   extract_term(res_vol, "(Intercept)", std.error),  +0.063722309183,
  "Daily Volume",      "t_months coef",      extract_term(res_vol, "t_months", estimate),      +0.032108022150,
  "Daily Volume",      "t_months HC3 SE",    extract_term(res_vol, "t_months", std.error),     +0.001245269241,
  "Daily Volume",      "t_months test stat", extract_term(res_vol, "t_months", statistic),     +25.784000026758,
  "Daily Volume",      "R-squared",          res_vol$r2,                                       +0.959337702111,
  "Daily Volume",      "Adj. R-squared",     res_vol$adj_r2,                                   +0.950465928026,
  "Avg. Ticket Size",  "Intercept",          extract_term(res_tkt, "(Intercept)", estimate),   +7.544069811384,
  "Avg. Ticket Size",  "Intercept HC3 SE",   extract_term(res_tkt, "(Intercept)", std.error),  +0.008783363749,
  "Avg. Ticket Size",  "t_months coef",      extract_term(res_tkt, "t_months", estimate),      -0.006737611180,
  "Avg. Ticket Size",  "t_months HC3 SE",    extract_term(res_tkt, "t_months", std.error),     +0.000167830029,
  "Avg. Ticket Size",  "t_months test stat", extract_term(res_tkt, "t_months", statistic),     -40.145444988259,
  "Avg. Ticket Size",  "R-squared",          res_tkt$r2,                                       +0.982346726449,
  "Avg. Ticket Size",  "Adj. R-squared",     res_tkt$adj_r2,                                   +0.978495103129
) %>%
  mutate(
    Abs_Diff = abs(R_Estimate - Python_Estimate),
    Pass_1e5 = Abs_Diff < 1e-5
  )

cat(strrep("=", 86), "\n", sep = "")
cat("3. SIDE-BY-SIDE PYTHON vs. R PARITY TABLE\n")
cat(strrep("=", 86), "\n", sep = "")
print(
  parity_tbl %>%
    mutate(
      R_Estimate = sprintf("%+.8f", R_Estimate),
      Python_Estimate = sprintf("%+.8f", Python_Estimate),
      Abs_Diff = sprintf("%.3e", Abs_Diff),
      Status = if_else(Pass_1e5, "PASS (< 1e-5)", "FAIL")
    ) %>%
    select(Model, Metric, R_Estimate, Python_Estimate, Abs_Diff, Status) %>%
    as.data.frame(),
  row.names = FALSE,
  right = FALSE
)

max_diff <- max(parity_tbl$Abs_Diff)
cat(sprintf("\nMax absolute difference across all 14 metrics: %.3e\n", max_diff))

# Also verify rounded Day 1 headline slopes explicitly (+0.03211/mo and -0.00674/mo)
cat(sprintf(
  "Rounded headline slopes: Daily Volume = %+.5f/mo (Day 1: +0.03211/mo) | Avg. Ticket = %+.5f/mo (Day 1: -0.00674/mo)\n",
  extract_term(res_vol, "t_months", estimate),
  extract_term(res_tkt, "t_months", estimate)
))
cat(
  "Note: lmtest::coeftest() computes two-sided p-values using Student-t(df = 55),\n",
  "whereas statsmodels uses asymptotic normal z; both yield identical test statistics\n",
  "and p < 0.001 (far below 1e-30).\n",
  sep = ""
)

stopifnot(all(parity_tbl$Pass_1e5))
cat("\nALL PARITY CHECKS PASSED (< 1e-5)\n")
