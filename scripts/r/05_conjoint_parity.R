#!/usr/bin/env Rscript
# Day 7: Python vs. R conditional logit parity check (survival::clogit, 9,600 tasks).

suppressPackageStartupMessages({
  library(survival)
  library(tidyverse)
})

get_repo_root <- function() {
  file_arg <- grep("^--file=", commandArgs(trailingOnly = FALSE), value = TRUE)
  if (length(file_arg) > 0) normalizePath(file.path(dirname(sub("^--file=", "", file_arg[1])), "..", ".."), mustWork = TRUE) else normalizePath(".", mustWork = TRUE)
}

root <- get_repo_root()
df <- readr::read_csv(file.path(root, "data", "processed", "conjoint_survey_choices.csv.gz"), show_col_types = FALSE)
py <- readr::read_csv(file.path(root, "data", "processed", "conjoint_results_summary.csv"), show_col_types = FALSE) %>% filter(section == "model_weights")
stopifnot(nrow(df) == 28800L, all(tapply(df$chosen, df$task_id, sum) == 1))

fit <- survival::clogit(chosen ~ cashback_pct + rel_standard + rel_very_low + credit_upi + speed_1tap + stay_current + strata(task_id), data = df, method = "efron")
coefs <- coef(fit); ses <- sqrt(diag(vcov(fit)))
terms <- c("cashback_pct", "rel_standard", "rel_very_low", "credit_upi", "speed_1tap", "stay_current")
diffs <- unlist(lapply(terms, function(tr) {
  pr <- py %>% filter(item == tr)
  c(abs(unname(coefs[tr]) - pr$estimate), abs(unname(ses[tr]) - pr$std_error))
}))

stopifnot(length(diffs) == 12L, all(diffs < 1e-4))
cat(sprintf("Day 7 R parity PASS: %d/%d checks, max |diff| = %.3e\n", length(diffs), length(diffs), max(diffs)))
