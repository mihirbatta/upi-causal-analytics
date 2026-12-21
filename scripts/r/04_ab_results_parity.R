#!/usr/bin/env Rscript
# Day 6: Python vs. R HC3 parity validation for 3-arm A/B results (n = 15,000).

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
users <- readr::read_csv(file.path(root, "data", "processed", "ab_experiment_users.csv"), show_col_types = FALSE) %>%
  mutate(arm = factor(arm, levels = c("Control", "Cashback Nudge", "Credit on UPI")))
py_ov <- readr::read_csv(file.path(root, "data", "processed", "ab_results_summary.csv"), show_col_types = FALSE) %>% filter(section == "overall")
hc3 <- function(m) broom::tidy(lmtest::coeftest(m, vcov. = sandwich::vcovHC(m, type = "HC3")))

diffs <- c()
for (oc in c("test_4w_txns", "test_4w_high_spend_inr", "post_2w_txns", "post_2w_high_spend_inr")) {
  ts <- hc3(lm(as.formula(paste(oc, "~ arm")), data = users))
  ta <- hc3(lm(as.formula(paste(oc, "~ arm + pre_30d_txns + pre_30d_avg_ticket + pre_30d_high_value_share + multi_app_user")), data = users))
  for (meth in c("simple", "baseline_controlled")) {
    tbl <- if (meth == "simple") ts else ta
    for (a in c("Cashback Nudge", "Credit on UPI")) {
      rr <- tbl %>% filter(term == paste0("arm", a))
      pr <- py_ov %>% filter(outcome == oc, method == meth, arm == a)
      diffs <- c(diffs, abs(rr$estimate - pr$estimate), abs(rr$std.error - pr$se_hc3))
    }
  }
}

stopifnot(length(diffs) == 32L, all(diffs < 1e-5))
cat(sprintf("Day 6 R parity PASS: %d/%d checks, max |diff| = %.3e\n", length(diffs), length(diffs), max(diffs)))
