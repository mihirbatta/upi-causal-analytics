#!/usr/bin/env Rscript
# Day 3: Python vs. R HC3 parity validation for Models 1-3 (n = 68 complete months).

suppressPackageStartupMessages({
  library(tidyverse)
  library(broom)
  library(sandwich)
  library(lmtest)
})

get_repo_root <- function() {
  file_arg <- grep("^--file=", commandArgs(trailingOnly = FALSE), value = TRUE)
  if (length(file_arg) > 0) normalizePath(file.path(dirname(sub("^--file=", "", file_arg[1])), "..", ".."), mustWork = TRUE) else normalizePath(".", mustWork = TRUE)
}

root <- get_repo_root()
reg_df <- readr::read_csv(file.path(root, "data", "processed", "upi_monthly_clean.csv"), show_col_types = FALSE) %>%
  filter(!is_partial_month) %>% arrange(date) %>%
  mutate(cal_month_int = as.integer(cal_month),
         t_months = as.numeric((as.integer(year) - as.integer(first(year))) * 12L + (cal_month_int - first(cal_month_int))),
         post_sep2022 = as.integer(date >= as.Date("2022-09-01")), cal_month = factor(cal_month_int, levels = 1:12))
py <- readr::read_csv(file.path(root, "data", "processed", "upi_deceleration_models.csv"), show_col_types = FALSE)

m1 <- lm(log(daily_volume_mn) ~ t_months + factor(cal_month), data = reg_df)
m2 <- lm(log(daily_volume_mn) ~ t_months + I(t_months^2) + factor(cal_month), data = reg_df)
m3 <- lm(log(daily_volume_mn) ~ t_months + post_sep2022 + t_months:post_sep2022 + factor(cal_month), data = reg_df)
hc3 <- function(m) broom::tidy(lmtest::coeftest(m, vcov. = sandwich::vcovHC(m, type = "HC3")))
t1 <- hc3(m1); t2 <- hc3(m2); t3 <- hc3(m3)
gv <- function(tbl, trm, col) tbl %>% filter(term == trm) %>% pull({{ col }})
pv <- function(mid, col) py %>% filter(model_id == mid) %>% pull({{ col }})

parity <- tibble::tribble(
  ~Model, ~Metric, ~R_Est, ~Py_Est,
  "M1", "Intercept",    gv(t1, "(Intercept)", estimate),           pv("M1", intercept_coef),
  "M1", "t_months",     gv(t1, "t_months", estimate),              pv("M1", t_months_coef),
  "M1", "t_months SE",  gv(t1, "t_months", std.error),             pv("M1", t_months_se_hc3),
  "M1", "R2",           summary(m1)$r.squared,                     pv("M1", r_squared),
  "M1", "Adj R2",       summary(m1)$adj.r.squared,                 pv("M1", adj_r_squared),
  "M2", "Intercept",    gv(t2, "(Intercept)", estimate),           pv("M2", intercept_coef),
  "M2", "t_months",     gv(t2, "t_months", estimate),              pv("M2", t_months_coef),
  "M2", "t_months SE",  gv(t2, "t_months", std.error),             pv("M2", t_months_se_hc3),
  "M2", "t_months^2",   gv(t2, "I(t_months^2)", estimate),         pv("M2", t_months_sq_coef),
  "M2", "t_months^2 SE",gv(t2, "I(t_months^2)", std.error),        pv("M2", t_months_sq_se_hc3),
  "M2", "R2",           summary(m2)$r.squared,                     pv("M2", r_squared),
  "M2", "Adj R2",       summary(m2)$adj.r.squared,                 pv("M2", adj_r_squared),
  "M2", "dAIC",         AIC(m2) - AIC(m1),                         pv("M2", delta_aic_vs_m1),
  "M2", "dBIC",         BIC(m2) - BIC(m1),                         pv("M2", delta_bic_vs_m1),
  "M3", "Intercept",    gv(t3, "(Intercept)", estimate),           pv("M3", intercept_coef),
  "M3", "t_months",     gv(t3, "t_months", estimate),              pv("M3", t_months_coef),
  "M3", "t_months SE",  gv(t3, "t_months", std.error),             pv("M3", t_months_se_hc3),
  "M3", "post",         gv(t3, "post_sep2022", estimate),          pv("M3", post_sep2022_coef),
  "M3", "post SE",      gv(t3, "post_sep2022", std.error),         pv("M3", post_sep2022_se_hc3),
  "M3", "t x post",     gv(t3, "t_months:post_sep2022", estimate), pv("M3", t_x_post_coef),
  "M3", "t x post SE",  gv(t3, "t_months:post_sep2022", std.error),pv("M3", t_x_post_se_hc3),
  "M3", "R2",           summary(m3)$r.squared,                     pv("M3", r_squared),
  "M3", "Adj R2",       summary(m3)$adj.r.squared,                 pv("M3", adj_r_squared),
  "M3", "dAIC",         AIC(m3) - AIC(m1),                         pv("M3", delta_aic_vs_m1),
  "M3", "dBIC",         BIC(m3) - BIC(m1),                         pv("M3", delta_bic_vs_m1)
) %>% mutate(Abs_Diff = abs(R_Est - Py_Est), Pass = Abs_Diff < 1e-5)

stopifnot(all(parity$Pass))
cat(sprintf("Day 3 R parity PASS: %d/%d checks, max |diff| = %.3e\n", sum(parity$Pass), nrow(parity), max(parity$Abs_Diff)))
