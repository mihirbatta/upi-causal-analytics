#!/usr/bin/env Rscript
# Day 7: Cross-language Python vs. R Choice Model Parity Validation
#
# Replicates the simulated UPI choice survey MLE model in R using preinstalled
# survival::clogit(..., method = "efron") (exact conditional logit when each task
# has strictly 1 chosen alternative) and verifies numerical parity (< 1e-4) against
# data/processed/conjoint_results_summary.csv for all 6 coefficients and 6 SEs.

suppressPackageStartupMessages({
  library(survival)
  library(tidyverse)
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
survey_gz <- file.path(repo_root, "data", "processed", "conjoint_survey_choices.csv.gz")
py_csv <- file.path(repo_root, "data", "processed", "conjoint_results_summary.csv")
stopifnot(file.exists(survey_gz), file.exists(py_csv))

df <- readr::read_csv(survey_gz, show_col_types = FALSE)
py_weights <- readr::read_csv(py_csv, show_col_types = FALSE) %>%
  filter(section == "model_weights")

# Verify exactly 1 chosen alternative per task (no ties)
stopifnot(nrow(df) == 28800L, all(tapply(df$chosen, df$task_id, sum) == 1))

fit <- survival::clogit(
  chosen ~ cashback_pct + rel_standard + rel_very_low + credit_upi + speed_1tap + stay_current + strata(task_id),
  data = df,
  method = "efron"
)

r_coefs <- coef(fit)
r_ses <- sqrt(diag(vcov(fit)))

terms <- c("cashback_pct", "rel_standard", "rel_very_low", "credit_upi", "speed_1tap", "stay_current")
parity_rows <- list()
for (trm in terms) {
  py_row <- py_weights %>% filter(item == trm)
  stopifnot(nrow(py_row) == 1L)
  parity_rows[[length(parity_rows) + 1L]] <- tibble::tibble(
    Parameter = trm,
    Metric = "coefficient",
    R_Value = unname(r_coefs[trm]),
    Python_Value = py_row$estimate
  )
  parity_rows[[length(parity_rows) + 1L]] <- tibble::tibble(
    Parameter = trm,
    Metric = "std_error",
    R_Value = unname(r_ses[trm]),
    Python_Value = py_row$std_error
  )
}

parity <- dplyr::bind_rows(parity_rows) %>%
  mutate(
    Abs_Diff = abs(R_Value - Python_Value),
    Pass = Abs_Diff < 1e-4
  )

cat("=========================================================================================\n")
cat("DAY 7: PYTHON vs. R PARITY VALIDATION (CONDITIONAL LOGIT, survival::clogit, n = 9,600)\n")
cat("=========================================================================================\n")
print(as.data.frame(parity), row.names = FALSE)

max_diff <- max(parity$Abs_Diff)
cat(sprintf("\nChecks passed : %d / %d\n", sum(parity$Pass), nrow(parity)))
cat(sprintf("Max |R - Py|  : %.3e (threshold < 1.000e-04)\n", max_diff))
stopifnot(all(parity$Pass), max_diff < 1e-4)
cat("STATUS        : PASS\n")
