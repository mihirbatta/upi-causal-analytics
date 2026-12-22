#!/usr/bin/env Rscript
# Day 3: Cross-language Python vs. R HC3 Parity Validation for Models 1–3
#
# Replicates Models 1 (Baseline Log-Linear), 2 (Quadratic Maturation), and
# 3 (Sep 2022 Policy Break) in R using lm(), sandwich::vcovHC(..., type = "HC3"),
# and lmtest::coeftest(), and verifies numerical parity (< 1e-5) against
# data/processed/upi_deceleration_models.csv produced by Python statsmodels.

suppressPackageStartupMessages({
  library(tidyverse)
  library(broom)
  library(sandwich)
  library(lmtest)
})

options(width = 160, scipen = 999)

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
clean_csv <- file.path(repo_root, "data", "processed", "upi_monthly_clean.csv")
py_csv <- file.path(repo_root, "data", "processed", "upi_deceleration_models.csv")
stopifnot(file.exists(clean_csv), file.exists(py_csv))

reg_df <- readr::read_csv(clean_csv, show_col_types = FALSE) %>%
  filter(!is_partial_month) %>%
  arrange(date) %>%
  mutate(
    cal_month_int = as.integer(cal_month),
    t_months = as.numeric((as.integer(year) - as.integer(first(year))) * 12L +
      (cal_month_int - first(cal_month_int))),
    post_sep2022 = as.integer(date >= as.Date("2022-09-01")),
    cal_month = factor(cal_month_int, levels = 1:12)
  )

stopifnot(nrow(reg_df) == 68L)
py <- readr::read_csv(py_csv, show_col_types = FALSE)

m1 <- lm(log(daily_volume_mn) ~ t_months + factor(cal_month), data = reg_df)
m2 <- lm(log(daily_volume_mn) ~ t_months + I(t_months^2) + factor(cal_month), data = reg_df)
m3 <- lm(log(daily_volume_mn) ~ t_months + post_sep2022 + t_months:post_sep2022 + factor(cal_month), data = reg_df)

tidy_hc3 <- function(mod) {
  broom::tidy(lmtest::coeftest(mod, vcov. = sandwich::vcovHC(mod, type = "HC3")))
}

t1 <- tidy_hc3(m1)
t2 <- tidy_hc3(m2)
t3 <- tidy_hc3(m3)

get_val <- function(tbl, trm, col) tbl %>% filter(term == trm) %>% pull({{ col }})
py_val <- function(mid, col) py %>% filter(model_id == mid) %>% pull({{ col }})

parity <- tibble::tribble(
  ~Model, ~Metric, ~R_Estimate, ~Python_Estimate,
  "M1", "Intercept",                 get_val(t1, "(Intercept)", estimate),            py_val("M1", intercept_coef),
  "M1", "t_months coef",             get_val(t1, "t_months", estimate),               py_val("M1", t_months_coef),
  "M1", "t_months HC3 SE",           get_val(t1, "t_months", std.error),              py_val("M1", t_months_se_hc3),
  "M1", "R-squared",                 summary(m1)$r.squared,                           py_val("M1", r_squared),
  "M1", "Adj. R-squared",            summary(m1)$adj.r.squared,                       py_val("M1", adj_r_squared),
  "M2", "Intercept",                 get_val(t2, "(Intercept)", estimate),            py_val("M2", intercept_coef),
  "M2", "t_months coef",             get_val(t2, "t_months", estimate),               py_val("M2", t_months_coef),
  "M2", "t_months HC3 SE",           get_val(t2, "t_months", std.error),              py_val("M2", t_months_se_hc3),
  "M2", "I(t_months^2) coef",        get_val(t2, "I(t_months^2)", estimate),          py_val("M2", t_months_sq_coef),
  "M2", "I(t_months^2) HC3 SE",      get_val(t2, "I(t_months^2)", std.error),         py_val("M2", t_months_sq_se_hc3),
  "M2", "R-squared",                 summary(m2)$r.squared,                           py_val("M2", r_squared),
  "M2", "Adj. R-squared",            summary(m2)$adj.r.squared,                       py_val("M2", adj_r_squared),
  "M2", "Delta AIC vs M1",           AIC(m2) - AIC(m1),                               py_val("M2", delta_aic_vs_m1),
  "M2", "Delta BIC vs M1",           BIC(m2) - BIC(m1),                               py_val("M2", delta_bic_vs_m1),
  "M3", "Intercept",                 get_val(t3, "(Intercept)", estimate),            py_val("M3", intercept_coef),
  "M3", "t_months coef",             get_val(t3, "t_months", estimate),               py_val("M3", t_months_coef),
  "M3", "t_months HC3 SE",           get_val(t3, "t_months", std.error),              py_val("M3", t_months_se_hc3),
  "M3", "post_sep2022 coef",         get_val(t3, "post_sep2022", estimate),           py_val("M3", post_sep2022_coef),
  "M3", "post_sep2022 HC3 SE",       get_val(t3, "post_sep2022", std.error),          py_val("M3", post_sep2022_se_hc3),
  "M3", "t_months:post_sep2022",     get_val(t3, "t_months:post_sep2022", estimate),  py_val("M3", t_x_post_coef),
  "M3", "t_months:post HC3 SE",      get_val(t3, "t_months:post_sep2022", std.error), py_val("M3", t_x_post_se_hc3),
  "M3", "R-squared",                 summary(m3)$r.squared,                           py_val("M3", r_squared),
  "M3", "Adj. R-squared",            summary(m3)$adj.r.squared,                       py_val("M3", adj_r_squared),
  "M3", "Delta AIC vs M1",           AIC(m3) - AIC(m1),                               py_val("M3", delta_aic_vs_m1),
  "M3", "Delta BIC vs M1",           BIC(m3) - BIC(m1),                               py_val("M3", delta_bic_vs_m1)
) %>%
  mutate(
    Abs_Diff = abs(R_Estimate - Python_Estimate),
    Status = if_else(Abs_Diff < 1e-5, "PASS (< 1e-5)", "FAIL")
  )

cat(strrep("=", 96), "\n", sep = "")
cat("DAY 3: PYTHON vs. R HC3 PARITY TABLE (MODELS 1–3, n = 68 COMPLETE MONTHS)\n")
cat(strrep("=", 96), "\n", sep = "")
print(
  parity %>%
    mutate(
      R_Estimate = sprintf("%+.10f", R_Estimate),
      Python_Estimate = sprintf("%+.10f", Python_Estimate),
      Abs_Diff = sprintf("%.3e", Abs_Diff)
    ) %>%
    as.data.frame(),
  row.names = FALSE,
  right = FALSE
)

cat(sprintf(
  "\nNote on raw AIC/BIC offset (R includes sigma^2 as +1 parameter):\n"
))
cat(sprintf(
  "  AIC(R) - AIC(Py): M1=%+.4f | M2=%+.4f | M3=%+.4f  (expected +2.0000)\n",
  AIC(m1) - py_val("M1", aic), AIC(m2) - py_val("M2", aic), AIC(m3) - py_val("M3", aic)
))
cat(sprintf(
  "  BIC(R) - BIC(Py): M1=%+.4f | M2=%+.4f | M3=%+.4f  (expected +ln(68)=%+.4f)\n",
  BIC(m1) - py_val("M1", bic), BIC(m2) - py_val("M2", bic), BIC(m3) - py_val("M3", bic), log(68)
))
cat(sprintf("\nMax absolute difference across all 25 parity checks: %.3e\n", max(parity$Abs_Diff)))

stopifnot(all(parity$Abs_Diff < 1e-5))
cat("ALL DAY 3 PARITY CHECKS PASSED (< 1e-5)\n")
