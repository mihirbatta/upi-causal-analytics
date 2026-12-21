#!/usr/bin/env Rscript
# Day 6: Cross-language Python vs. R Parity Validation for 3-Arm A/B Results
#
# Replicates Simple A/B and Baseline-controlled regressions for Weeks 1-4 and
# post-promo Weeks 5-6 outcomes in R using base lm(), sandwich::vcovHC(..., type = "HC3"),
# and lmtest::coeftest(), verifying parity (< 1e-5) across all 32 checks
# (16 treatment lifts + 16 HC3 standard errors).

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
users_csv <- file.path(repo_root, "data", "processed", "ab_experiment_users.csv")
py_csv <- file.path(repo_root, "data", "processed", "ab_results_summary.csv")
stopifnot(file.exists(users_csv), file.exists(py_csv))

users <- readr::read_csv(users_csv, show_col_types = FALSE) %>%
  mutate(arm = factor(arm, levels = c("Control", "Cashback Nudge", "Credit on UPI")))

py_overall <- readr::read_csv(py_csv, show_col_types = FALSE) %>%
  filter(section == "overall")

outcomes <- c("test_4w_txns", "test_4w_high_spend_inr", "post_2w_txns", "post_2w_high_spend_inr")
arms <- c("Cashback Nudge", "Credit on UPI")

tidy_hc3 <- function(mod) {
  broom::tidy(lmtest::coeftest(mod, vcov. = sandwich::vcovHC(mod, type = "HC3")))
}

parity_rows <- list()
for (oc in outcomes) {
  f_simple <- as.formula(paste(oc, "~ arm"))
  f_adj <- as.formula(
    paste(oc, "~ arm + pre_30d_txns + pre_30d_avg_ticket + pre_30d_high_value_share + multi_app_user")
  )
  t_simple <- tidy_hc3(lm(f_simple, data = users))
  t_adj <- tidy_hc3(lm(f_adj, data = users))

  for (meth in c("simple", "baseline_controlled")) {
    tbl <- if (meth == "simple") t_simple else t_adj
    for (a in arms) {
      r_row <- tbl %>% filter(term == paste0("arm", a))
      p_row <- py_overall %>% filter(outcome == oc, method == meth, arm == a)
      stopifnot(nrow(r_row) == 1L, nrow(p_row) == 1L)

      parity_rows[[length(parity_rows) + 1L]] <- tibble::tibble(
        Outcome = oc,
        Method = meth,
        Arm = a,
        Metric = "lift_estimate",
        R_Value = r_row$estimate,
        Python_Value = p_row$estimate
      )
      parity_rows[[length(parity_rows) + 1L]] <- tibble::tibble(
        Outcome = oc,
        Method = meth,
        Arm = a,
        Metric = "hc3_se",
        R_Value = r_row$std.error,
        Python_Value = p_row$se_hc3
      )
    }
  }
}

parity <- dplyr::bind_rows(parity_rows) %>%
  mutate(
    Abs_Diff = abs(R_Value - Python_Value),
    Pass = Abs_Diff < 1e-5
  )

cat("================================================================================================\n")
cat("DAY 6: PYTHON vs. R PARITY VALIDATION (3-ARM A/B RESULTS & POST-PROMO RETENTION, n = 15,000)\n")
cat("================================================================================================\n")
print(as.data.frame(parity), row.names = FALSE)

max_diff <- max(parity$Abs_Diff)
cat(sprintf("\nChecks passed : %d / %d\n", sum(parity$Pass), nrow(parity)))
cat(sprintf("Max |R - Py|  : %.3e (threshold < 1.000e-05)\n", max_diff))
stopifnot(all(parity$Pass), max_diff < 1e-5)
cat("STATUS        : PASS\n")
