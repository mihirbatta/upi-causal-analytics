#!/usr/bin/env Rscript
# Day 2 (Part 1): Cross-language Python vs. R HC3 parity check (n = 68 complete months).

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

reg_df <- readr::read_csv(file.path(get_repo_root(), "data", "processed", "upi_monthly_clean.csv"), show_col_types = FALSE) %>%
  filter(!is_partial_month) %>%
  arrange(date) %>%
  mutate(
    cal_month_int = as.integer(cal_month),
    t_months = (as.integer(year) - as.integer(first(year))) * 12L + (cal_month_int - first(cal_month_int)),
    cal_month = factor(cal_month_int, levels = 1:12)
  )
stopifnot(nrow(reg_df) == 68L)

fit_hc3 <- function(fml) {
  mod <- lm(fml, data = reg_df)
  list(td = broom::tidy(lmtest::coeftest(mod, vcov. = sandwich::vcovHC(mod, type = "HC3"))), r2 = unname(summary(mod)$r.squared), adj = unname(summary(mod)$adj.r.squared))
}

v <- fit_hc3(log(daily_volume_mn) ~ t_months + factor(cal_month))
t_res <- fit_hc3(log(avg_ticket_inr) ~ t_months + factor(cal_month))
gv <- function(res, trm, col) res$td %>% filter(term == trm) %>% pull({{ col }})

parity <- tibble::tribble(
  ~Model, ~Metric, ~R_Est, ~Py_Est,
  "Volume", "Intercept",    gv(v, "(Intercept)", estimate),      +4.819393759900,
  "Volume", "Intercept SE", gv(v, "(Intercept)", std.error),     +0.063722309183,
  "Volume", "t_months",     gv(v, "t_months", estimate),         +0.032108022150,
  "Volume", "t_months SE",  gv(v, "t_months", std.error),        +0.001245269241,
  "Volume", "t_months z",   gv(v, "t_months", statistic),        +25.784000026758,
  "Volume", "R2",           v$r2,                                +0.959337702111,
  "Volume", "Adj R2",       v$adj,                               +0.950465928026,
  "Ticket", "Intercept",    gv(t_res, "(Intercept)", estimate),  +7.544069811384,
  "Ticket", "Intercept SE", gv(t_res, "(Intercept)", std.error), +0.008783363749,
  "Ticket", "t_months",     gv(t_res, "t_months", estimate),     -0.006737611180,
  "Ticket", "t_months SE",  gv(t_res, "t_months", std.error),    +0.000167830029,
  "Ticket", "t_months z",   gv(t_res, "t_months", statistic),    -40.145444988259,
  "Ticket", "R2",           t_res$r2,                            +0.982346726449,
  "Ticket", "Adj R2",       t_res$adj,                           +0.978495103129
) %>% mutate(Abs_Diff = abs(R_Est - Py_Est), Pass = Abs_Diff < 1e-5)

stopifnot(all(parity$Pass))
cat(sprintf("Day 1 R parity PASS: %d/%d checks, max |diff| = %.3e\n", sum(parity$Pass), nrow(parity), max(parity$Abs_Diff)))
