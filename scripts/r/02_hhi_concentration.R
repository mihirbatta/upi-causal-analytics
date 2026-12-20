#!/usr/bin/env Rscript
# Day 2 (Part 2): Multi-month UPI Application Concentration, Rolling 3-Month Shares,
# HC3 Deconcentration Regressions, and Editorial 5 C's ggplot2 Figures.
#
# Follows AGENTS.md (warm editorial palette #FAF9F6, FreeSans via Cairo PNG,
# 12.0 x 7.2 in @ 300 DPI, zero chart boxes/arrows/leader lines, dotted reference
# hairlines, hairline-divided editorial footer) and DECISIONS.md.

suppressPackageStartupMessages({
  library(tidyverse)
  library(readxl)
  library(sandwich)
  library(lmtest)
  library(broom)
  library(scales)
  library(zoo)
  library(lubridate)
  library(grid)
})

options(width = 160, scipen = 999)

# Resolve repository root dynamically
get_repo_root <- function() {
  cmd_args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", cmd_args, value = TRUE)
  if (length(file_arg) > 0) {
    script_path <- normalizePath(sub("^--file=", "", file_arg[1]), mustWork = FALSE)
    return(normalizePath(file.path(dirname(script_path), "..", ".."), mustWork = TRUE))
  }
  normalizePath(".", mustWork = TRUE)
}

REPO_ROOT <- get_repo_root()
APPS_DIR <- file.path(REPO_ROOT, "data", "raw", "upi_apps")
MACRO_CSV <- file.path(REPO_ROOT, "data", "processed", "upi_monthly_clean.csv")
OUT_SHARES <- file.path(REPO_ROOT, "data", "processed", "upi_app_shares_monthly.csv")
OUT_HHI <- file.path(REPO_ROOT, "data", "processed", "upi_hhi_monthly.csv")
FIG_DUOPOLY <- file.path(REPO_ROOT, "reports", "figures", "03_upi_tpap_duopoly_cap.png")
FIG_HHI <- file.path(REPO_ROOT, "reports", "figures", "04_upi_hhi_concentration.png")

# Exact warm editorial palette (see AGENTS.md)
COL_PAPER <- "#FAF9F6"
COL_INK_PRIMARY <- "#1C242B"
COL_INK_SECONDARY <- "#5B6570"
COL_WARM_GRAY <- "#C8CFD6"
COL_DIVIDER <- "#D8DEE4"
COL_NAVY <- "#1B3B6F"
COL_CRIMSON <- "#A63A2B"
FONT_FAM <- "FreeSans"

# Explicit, documented app-name standardization dictionary across 24 months
APP_NAME_DICT <- c(
  "phonepe" = "PhonePe",
  "google pay" = "Google Pay",
  "googlepay" = "Google Pay",
  "paytm" = "Paytm",
  "paytm payments bank app" = "Paytm",
  "one97 communications" = "Paytm",
  "navi" = "Navi",
  "super.money" = "super.money",
  "cred" = "CRED",
  "bhim" = "BHIM",
  "famapp by trio" = "FamApp by Trio",
  "famapp" = "FamApp by Trio",
  "whatsapp" = "WhatsApp",
  "amazon pay" = "Amazon Pay",
  "mobikwik" = "MobiKwik",
  "slice" = "Slice",
  "slice small finance bank apps" = "Slice",
  "bharat pe" = "BharatPe",
  "bharatpe" = "BharatPe",
  "lxme" = "LXME",
  "lxme upi" = "LXME",
  "kredit pe" = "Kredit.Pe",
  "kredit.pe" = "Kredit.Pe",
  "cheq" = "Cheq",
  "jar" = "Jar",
  "jummp" = "Jummp",
  "obopay" = "Obopay",
  "zagg money" = "zagg.money",
  "pop upi" = "POP UPI",
  "groww" = "Groww",
  "flipkart upi" = "Flipkart UPI",
  "zet" = "ZET",
  "aditya birla capital digital" = "Aditya Birla Capital Digital",
  "bajaj finserv" = "Bajaj Finserv",
  "curie money" = "Curie Money",
  "fave" = "Fave",
  "freo" = "Freo",
  "ind money" = "Ind Money",
  "jupiter money" = "Jupiter Money",
  "kiwi" = "Kiwi",
  "kreditbee" = "KreditBee",
  "money view" = "Money View",
  "omni card" = "Omni Card",
  "one card" = "One Card",
  "saathi by paynearby" = "Saathi by PayNearBy",
  "salary se" = "Salary Se",
  "samsung pay" = "Samsung Pay",
  "scapia" = "Scapia",
  "shri ram one" = "Shri Ram One",
  "tata pay" = "Tata Pay",
  "timepay" = "Timepay",
  "ultracash" = "Ultracash"
)

standardize_app_name <- function(raw_vec) {
  cleaned <- raw_vec %>%
    stringr::str_trim() %>%
    stringr::str_replace("\\s*#+\\s*$", "") %>%
    stringr::str_squish()
  keys <- tolower(cleaned)
  mapped <- unname(APP_NAME_DICT[keys])
  ifelse(is.na(mapped), cleaned, mapped)
}

parse_num <- function(x) {
  cleaned <- gsub(",", "", trimws(as.character(x)))
  cleaned[cleaned %in% c("", "-", "—", "NA", "N/A", "null")] <- NA_character_
  val <- suppressWarnings(as.numeric(cleaned))
  ifelse(is.na(val), 0, val)
}

# Forward-fill NA entries in Row 2 merged Excel group headers
ffill_chr <- function(v) {
  out <- trimws(as.character(v))
  out[out == ""] <- NA_character_
  for (i in seq_along(out)) {
    if (is.na(out[i]) && i > 1) out[i] <- out[i - 1]
  }
  out
}

parse_upi_app_file <- function(path) {
  fname <- basename(path)
  ym <- sub("\\.xlsx$", "", fname)
  month_date <- as.Date(paste0(sub("_", "-", ym), "-01"))
  sheets <- readxl::excel_sheets(path)

  raw <- suppressMessages(
    readxl::read_excel(path, sheet = 1, col_names = FALSE, col_types = "text", .name_repair = "minimal")
  )
  mat <- as.matrix(raw)

  # Dynamically locate header row containing "Application Name"
  hdr_row <- which(apply(mat, 1, function(r) any(grepl("application\\s*name", tolower(r), perl = TRUE))))[1]
  if (is.na(hdr_row)) {
    stop(sprintf("Could not locate 'Application Name' header row in %s", fname))
  }
  sub_row <- hdr_row + 1L
  grp_headers <- tolower(ffill_chr(mat[hdr_row, ]))
  sub_headers <- tolower(trimws(as.character(mat[sub_row, ])))

  app_col <- which(grepl("application\\s*name", grp_headers))[1]
  sr_col <- which(grepl("sr\\.?\\s*no", grp_headers))[1]

  cust_vol_col <- which(grepl("customer", grp_headers) & grepl("vol", sub_headers))[1]
  cust_val_col <- which(grepl("customer", grp_headers) & grepl("val", sub_headers))[1]
  tot_vol_col <- which(grp_headers == "total" & grepl("vol", sub_headers))[1]
  tot_val_col <- which(grp_headers == "total" & grepl("val", sub_headers))[1]

  if (any(is.na(c(app_col, cust_vol_col, tot_vol_col, tot_val_col)))) {
    stop(sprintf("Missing expected columns in %s (headers: %s)", fname, paste(grp_headers, collapse = " | ")))
  }

  data_rows <- (sub_row + 1L):nrow(mat)
  df_raw <- tibble(
    date = month_date,
    ym = ym,
    sheet_name = sheets[1],
    n_cols = ncol(mat),
    sr_raw = trimws(as.character(mat[data_rows, sr_col])),
    app_raw = trimws(as.character(mat[data_rows, app_col])),
    cust_vol_mn = parse_num(mat[data_rows, cust_vol_col]),
    cust_val_cr = if (!is.na(cust_val_col)) parse_num(mat[data_rows, cust_val_col]) else NA_real_,
    total_vol_mn = parse_num(mat[data_rows, tot_vol_col]),
    total_val_cr = parse_num(mat[data_rows, tot_val_col])
  ) %>%
    # Strip blank rows, footnote rows, and summary/total rows
    filter(
      !is.na(app_raw),
      app_raw != "",
      !grepl("^(total|grand total|note|source|\\*)", tolower(app_raw)),
      suppressWarnings(!is.na(as.numeric(sr_raw)))
    )

  # Drop duplicate trailing 'Others' row (verified copy-paste artifact in 2025_08.xlsx row 88)
  is_others <- tolower(df_raw$app_raw) == "others"
  if (sum(is_others) > 1L) {
    dup_idx <- which(is_others)[-1]
    for (di in dup_idx) {
      cat(sprintf(
        "  [Hygiene] Dropped duplicate trailing 'Others' row in %s (Sr=%s, vol=%.2f Mn)\n",
        fname, df_raw$sr_raw[di], df_raw$total_vol_mn[di]
      ))
    }
    df_raw <- df_raw[-dup_idx, , drop = FALSE]
  }

  df_raw %>%
    mutate(
      sr_no = as.integer(round(as.numeric(sr_raw))),
      app_name = standardize_app_name(app_raw)
    ) %>%
    select(date, ym, sheet_name, n_cols, sr_no, app_raw, app_name, cust_vol_mn, cust_val_cr, total_vol_mn, total_val_cr)
}

# ==============================================================================
# 1. INGEST ALL 24 MONTHLY UPI APPLICATIONS FILES
# ==============================================================================
cat(strrep("=", 92), "\n", sep = "")
cat("1. UPI APPLICATIONS FILE INGESTION & INSPECTION (2024_12 .. 2026_11)\n")
cat(strrep("=", 92), "\n", sep = "")

files <- sort(list.files(APPS_DIR, pattern = "^\\d{4}_\\d{2}\\.xlsx$", full.names = TRUE))
expected_ym <- format(seq.Date(as.Date("2024-12-01"), as.Date("2026-11-01"), by = "month"), "%Y_%m")
actual_ym <- sub("\\.xlsx$", "", basename(files))
stopifnot(length(files) == 24L)
stopifnot(identical(actual_ym, expected_ym))
cat(sprintf("Found %d consecutive monthly files (%s to %s); zero missing months.\n\n", length(files), min(actual_ym), max(actual_ym)))

parsed_all <- purrr::map_dfr(files, parse_upi_app_file)

# Verify no unexpected duplicate standardized app_name within any single month
same_mo_dups <- parsed_all %>% count(date, app_name) %>% filter(n > 1L)
if (nrow(same_mo_dups) > 0) {
  cat("WARNING: Duplicate standardized app_names within same month:\n")
  print(same_mo_dups)
}

# Log top 15 inspection for 2024_12, 2025_12, and 2026_11
for (chk_ym in c("2024_12", "2025_12", "2026_11")) {
  sub_df <- parsed_all %>% filter(ym == chk_ym) %>% arrange(desc(total_vol_mn))
  cat(sprintf(
    "\n--- Inspection: %s.xlsx | sheet='%s' | cols=%d | rows=%d | Units: Vol (Mn), Val (Cr) ---\n",
    chk_ym, sub_df$sheet_name[1], sub_df$n_cols[1], nrow(sub_df)
  ))
  print(
    sub_df %>%
      slice_head(n = 15) %>%
      mutate(
        cust_vol_mn = sprintf("%.2f", cust_vol_mn),
        total_vol_mn = sprintf("%.2f", total_vol_mn),
        total_val_cr = sprintf("%.2f", total_val_cr)
      ) %>%
      select(sr_no, app_raw, app_name, cust_vol_mn, total_vol_mn, total_val_cr) %>%
      as.data.frame(),
    row.names = FALSE
  )
}

# Audit raw-to-standard name consolidations
cat("\n--- Standardized App Names with Multiple Raw Variants (selected) ---\n")
variants_tbl <- parsed_all %>%
  distinct(app_name, app_raw) %>%
  group_by(app_name) %>%
  filter(n() > 1L) %>%
  summarise(raw_variants = paste(sort(app_raw), collapse = " | "), .groups = "drop") %>%
  arrange(app_name)
cat(sprintf("Total apps with >1 raw spelling variant merged: %d\n", nrow(variants_tbl)))
print(
  variants_tbl %>%
    filter(app_name %in% c("PhonePe", "Google Pay", "Paytm", "Navi", "super.money", "CRED", "BHIM", "FamApp by Trio", "WhatsApp", "Amazon Pay", "MobiKwik", "Slice", "BharatPe", "LXME", "Kredit.Pe", "Cheq")) %>%
    as.data.frame(),
  row.names = FALSE,
  right = FALSE
)

# ==============================================================================
# 2. COMPUTE MONTHLY SHARES, COVERAGE CHECK, HHI, CR2, CR3, ROLLING 3M SHARES
# ==============================================================================
app_mo <- parsed_all %>%
  group_by(date, ym, app_name) %>%
  summarise(
    cust_vol_mn = sum(cust_vol_mn),
    cust_val_cr = sum(cust_val_cr),
    total_vol_mn = sum(total_vol_mn),
    total_val_cr = sum(total_val_cr),
    .groups = "drop"
  )

mo_totals <- app_mo %>%
  group_by(date, ym) %>%
  summarise(
    n_apps = n(),
    total_app_vol_mn = sum(total_vol_mn),
    total_app_cust_vol_mn = sum(cust_vol_mn),
    total_app_val_cr = sum(total_val_cr),
    others_vol_mn = sum(total_vol_mn[app_name == "Others"]),
    .groups = "drop"
  )

macro_df <- readr::read_csv(MACRO_CSV, show_col_types = FALSE) %>%
  select(date, npci_agg_vol_mn = volume_mn, npci_agg_val_cr = value_cr)

app_shares <- app_mo %>%
  left_join(mo_totals %>% select(date, total_app_vol_mn), by = "date") %>%
  mutate(share_pct = total_vol_mn / total_app_vol_mn * 100)

# Complete full (date x app_name) panel with 0s so rolling 3m sums are exact
all_dates <- sort(unique(mo_totals$date))
roll_panel <- app_mo %>%
  select(date, app_name, total_vol_mn) %>%
  complete(date = all_dates, app_name, fill = list(total_vol_mn = 0)) %>%
  left_join(mo_totals %>% select(date, total_app_vol_mn), by = "date") %>%
  arrange(app_name, date) %>%
  group_by(app_name) %>%
  mutate(
    roll3_app_vol_mn = zoo::rollsumr(total_vol_mn, k = 3, fill = NA_real_),
    roll3_total_vol_mn = zoo::rollsumr(total_app_vol_mn, k = 3, fill = NA_real_),
    roll3_share_pct = roll3_app_vol_mn / roll3_total_vol_mn * 100
  ) %>%
  ungroup()

# Join rolling 3-month metrics back onto observed monthly shares and save CSV
app_shares_out <- app_shares %>%
  left_join(
    roll_panel %>% select(date, app_name, roll3_app_vol_mn, roll3_total_vol_mn, roll3_share_pct),
    by = c("date", "app_name")
  ) %>%
  arrange(date, desc(total_vol_mn)) %>%
  select(
    date, ym, app_name, cust_vol_mn, total_vol_mn, total_val_cr,
    month_total_app_vol_mn = total_app_vol_mn, share_pct,
    roll3_app_vol_mn, roll3_total_vol_mn, roll3_share_pct
  )

readr::write_csv(app_shares_out, OUT_SHARES)

# Monthly HHI, CR2 (PhonePe + Google Pay), CR3 (top 3 apps)
hhi_monthly <- app_shares %>%
  group_by(date, ym) %>%
  arrange(desc(share_pct), .by_group = TRUE) %>%
  summarise(
    hhi = sum(share_pct^2),
    phonepe_share_pct = sum(share_pct[app_name == "PhonePe"]),
    gpay_share_pct = sum(share_pct[app_name == "Google Pay"]),
    paytm_share_pct = sum(share_pct[app_name == "Paytm"]),
    cr2_pct = phonepe_share_pct + gpay_share_pct,
    cr3_pct = sum(head(share_pct, 3)),
    top3_apps = paste(head(app_name, 3), collapse = ", "),
    .groups = "drop"
  ) %>%
  left_join(mo_totals, by = c("date", "ym")) %>%
  left_join(macro_df, by = "date") %>%
  arrange(date) %>%
  mutate(
    t_months = row_number() - 1L,
    coverage_ratio_pct = total_app_vol_mn / npci_agg_vol_mn * 100,
    cust_init_ratio_pct = total_app_cust_vol_mn / npci_agg_vol_mn * 100,
    cr2_below_80 = cr2_pct < 80
  )

readr::write_csv(hhi_monthly, OUT_HHI)

# Exact month CR2 first fell below 80%
cr2_cross_row <- hhi_monthly %>% filter(cr2_below_80) %>% slice_head(n = 1)
cr2_cross_date <- cr2_cross_row$date[1]
cr2_cross_pct <- cr2_cross_row$cr2_pct[1]
cr2_cross_hhi <- cr2_cross_row$hhi[1]

cat("\n" , strrep("=", 92), "\n", sep = "")
cat("2. AGGREGATE NPCI COVERAGE & CONCENTRATION SUMMARY (24 MONTHS)\n")
cat(strrep("=", 92), "\n", sep = "")
cat(sprintf(
  "App-sum / NPCI aggregate coverage : min=%.2f%% (%s), max=%.2f%% (%s), mean=%.2f%%\n",
  min(hhi_monthly$coverage_ratio_pct),
  format(hhi_monthly$date[which.min(hhi_monthly$coverage_ratio_pct)], "%b %Y"),
  max(hhi_monthly$coverage_ratio_pct),
  format(hhi_monthly$date[which.max(hhi_monthly$coverage_ratio_pct)], "%b %Y"),
  mean(hhi_monthly$coverage_ratio_pct)
))
cat(sprintf(
  "Customer-init / NPCI aggregate    : min=%.2f%%, max=%.2f%%, mean=%.2f%%\n",
  min(hhi_monthly$cust_init_ratio_pct),
  max(hhi_monthly$cust_init_ratio_pct),
  mean(hhi_monthly$cust_init_ratio_pct)
))
cat(sprintf(
  "First month CR2 < 80%%             : %s (CR2=%.2f%%, HHI=%.1f)\n\n",
  format(cr2_cross_date, "%b %Y"), cr2_cross_pct, cr2_cross_hhi
))

first_m <- hhi_monthly %>% slice(1)
mid_m <- hhi_monthly %>% filter(ym == "2025_12")
last_m <- hhi_monthly %>% slice(n())
sum_tbl <- tibble(
  Metric = c("Monthly HHI", "CR2 (PhonePe + GPay)", "CR3 (Top 3 Apps)", "PhonePe Monthly Share", "Google Pay Monthly Share", "Paytm Monthly Share"),
  Dec_2024 = c(sprintf("%.1f", first_m$hhi), sprintf("%.2f%%", first_m$cr2_pct), sprintf("%.2f%%", first_m$cr3_pct),
               sprintf("%.2f%%", first_m$phonepe_share_pct), sprintf("%.2f%%", first_m$gpay_share_pct), sprintf("%.2f%%", first_m$paytm_share_pct)),
  Dec_2025_Mid = c(sprintf("%.1f", mid_m$hhi), sprintf("%.2f%%", mid_m$cr2_pct), sprintf("%.2f%%", mid_m$cr3_pct),
                   sprintf("%.2f%%", mid_m$phonepe_share_pct), sprintf("%.2f%%", mid_m$gpay_share_pct), sprintf("%.2f%%", mid_m$paytm_share_pct)),
  Nov_2026 = c(sprintf("%.1f", last_m$hhi), sprintf("%.2f%%", last_m$cr2_pct), sprintf("%.2f%%", last_m$cr3_pct),
               sprintf("%.2f%%", last_m$phonepe_share_pct), sprintf("%.2f%%", last_m$gpay_share_pct), sprintf("%.2f%%", last_m$paytm_share_pct)),
  Change_24m = c(sprintf("%+.1f (%+.1f%%)", last_m$hhi - first_m$hhi, (last_m$hhi / first_m$hhi - 1) * 100),
                 sprintf("%+.2f pp", last_m$cr2_pct - first_m$cr2_pct),
                 sprintf("%+.2f pp", last_m$cr3_pct - first_m$cr3_pct),
                 sprintf("%+.2f pp", last_m$phonepe_share_pct - first_m$phonepe_share_pct),
                 sprintf("%+.2f pp", last_m$gpay_share_pct - first_m$gpay_share_pct),
                 sprintf("%+.2f pp", last_m$paytm_share_pct - first_m$paytm_share_pct))
)
print(as.data.frame(sum_tbl), row.names = FALSE, right = FALSE)

# November 2026 Top 5 TPAP Rolling 3-Month Shares + fastest-growing challengers
roll_valid <- roll_panel %>% filter(!is.na(roll3_share_pct))
roll_dates <- sort(unique(roll_valid$date))
stopifnot(length(roll_dates) == 22L)
stopifnot(min(roll_dates) == as.Date("2025-02-01"))
stopifnot(max(roll_dates) == as.Date("2026-11-01"))

roll_comp <- roll_valid %>%
  filter(date %in% c(as.Date("2025-02-01"), as.Date("2026-11-01"))) %>%
  select(date, app_name, roll3_share_pct) %>%
  pivot_wider(names_from = date, values_from = roll3_share_pct, values_fill = 0) %>%
  rename(feb25 = `2025-02-01`, nov26 = `2026-11-01`) %>%
  mutate(delta_pp = nov26 - feb25)

cat("\n--- November 2026 Top 5 TPAPs (Volume-Weighted Rolling 3-Month Share, n=22 windows) ---\n")
print(
  roll_comp %>%
    arrange(desc(nov26)) %>%
    slice_head(n = 5) %>%
    mutate(feb25 = sprintf("%.2f%%", feb25), nov26 = sprintf("%.2f%%", nov26), delta_pp = sprintf("%+.2f pp", delta_pp)) %>%
    as.data.frame(),
  row.names = FALSE, right = FALSE
)

top2_challengers <- roll_comp %>%
  filter(!app_name %in% c("PhonePe", "Google Pay", "Paytm")) %>%
  arrange(desc(delta_pp)) %>%
  slice_head(n = 2) %>%
  pull(app_name)
cat(sprintf("Top 2 fastest-growing challengers (pp gain Feb 2025 -> Nov 2026): %s\n", paste(top2_challengers, collapse = ", ")))

# ==============================================================================
# 3. HC3 LINEAR TREND REGRESSIONS & IMPLIED 30% COMPLIANCE DATES
# ==============================================================================
fit_hc3_lin <- function(df, y_col, label) {
  fml <- as.formula(paste(y_col, "~ t_months"))
  mod <- lm(fml, data = df)
  vc <- sandwich::vcovHC(mod, type = "HC3")
  ct <- lmtest::coeftest(mod, vcov. = vc)
  td <- broom::tidy(ct)
  b0 <- td %>% filter(term == "(Intercept)") %>% pull(estimate)
  b1 <- td %>% filter(term == "t_months") %>% pull(estimate)
  se1 <- td %>% filter(term == "t_months") %>% pull(std.error)
  st1 <- td %>% filter(term == "t_months") %>% pull(statistic)
  p1 <- td %>% filter(term == "t_months") %>% pull(p.value)
  r2 <- unname(summary(mod)$r.squared)
  adj_r2 <- unname(summary(mod)$adj.r.squared)
  list(
    label = label, model = mod, n = stats::nobs(mod), df_res = mod$df.residual,
    b0 = b0, b1 = b1, se1 = se1, stat1 = st1, p1 = p1, r2 = r2, adj_r2 = adj_r2,
    fitted = unname(fitted(mod)), start_date = min(df$date), end_date = max(df$date)
  )
}

reg_hhi <- fit_hc3_lin(hhi_monthly, "hhi", "Monthly HHI")

roll_phonepe <- roll_valid %>%
  filter(app_name == "PhonePe") %>%
  arrange(date) %>%
  mutate(t_months = row_number() - 1L)
roll_gpay <- roll_valid %>%
  filter(app_name == "Google Pay") %>%
  arrange(date) %>%
  mutate(t_months = row_number() - 1L)

reg_pp <- fit_hc3_lin(roll_phonepe, "roll3_share_pct", "PhonePe Roll-3m Share")
reg_gp <- fit_hc3_lin(roll_gpay, "roll3_share_pct", "Google Pay Roll-3m Share")

calc_cross_date <- function(res, threshold) {
  t_cross <- (threshold - res$b0) / res$b1
  cross_month <- res$start_date %m+% months(as.integer(ceiling(t_cross)))
  mos_after_end <- t_cross - (res$n - 1)
  list(t_cross = t_cross, date = cross_month, mos_after_end = mos_after_end)
}

pp_cross <- calc_cross_date(reg_pp, 30.0)
gp_cross <- calc_cross_date(reg_gp, 30.0)
hhi_2500 <- calc_cross_date(reg_hhi, 2500.0)

fmt_p <- function(p) if (p < 0.001) "p < 0.001" else sprintf("p = %.3f", p)

cat("\n", strrep("=", 92), "\n", sep = "")
cat("3. HC3 LINEAR TREND REGRESSIONS & IMPLIED COMPLIANCE DATES\n")
cat(strrep("=", 92), "\n", sep = "")
for (res in list(reg_hhi, reg_pp, reg_gp)) {
  cat(sprintf(
    "%-25s | n=%2d (df=%2d) | b0=%8.3f | b1=%+8.4f | HC3 SE=%6.4f | t=%+6.2f | %s | R²=%.4f\n",
    res$label, res$n, res$df_res, res$b0, res$b1, res$se1, res$stat1, fmt_p(res$p1), res$r2
  ))
}
cat(sprintf(
  "\nImplied organic 30%% cap compliance (linear HC3 projection from Feb 2025–Nov 2026):\n"
))
cat(sprintf(
  "  Google Pay : crosses 30%% at t = %6.2f (+%5.1f mos after Nov 2026) -> %s\n",
  gp_cross$t_cross, gp_cross$mos_after_end, format(gp_cross$date, "%b %Y")
))
cat(sprintf(
  "  PhonePe    : crosses 30%% at t = %6.2f (+%5.1f mos after Nov 2026) -> %s\n",
  pp_cross$t_cross, pp_cross$mos_after_end, format(pp_cross$date, "%b %Y")
))
cat(sprintf(
  "  HHI -> 2500: crosses 2,500 at t = %5.2f (+%5.1f mos after Nov 2026) -> %s\n",
  hhi_2500$t_cross, hhi_2500$mos_after_end, format(hhi_2500$date, "%b %Y")
))

# ==============================================================================
# 4. EDITORIAL 5 C's GGPLOT2 FIGURES (12.0 x 7.2 in, 300 DPI, Cairo + FreeSans)
# ==============================================================================
separate_y_labels <- function(ys, min_gap, y_lo = -Inf, y_hi = Inf) {
  n <- length(ys)
  ord <- order(ys)
  adj <- ys[ord]
  # Iterative push-apart preserving ordering
  for (iter in seq_len(20)) {
    changed <- FALSE
    for (i in seq_len(n - 1)) {
      gap <- adj[i + 1] - adj[i]
      if (gap < min_gap) {
        push <- 0.5 * (min_gap - gap)
        adj[i] <- adj[i] - push
        adj[i + 1] <- adj[i + 1] + push
        changed <- TRUE
      }
    }
    if (adj[1] < y_lo) adj <- adj + (y_lo - adj[1])
    if (adj[n] > y_hi) adj <- adj - (adj[n] - y_hi)
    if (!changed) break
  }
  out <- numeric(n)
  out[ord] <- adj
  out
}

render_editorial_png <- function(plot_obj, out_path, claim, subtitle, meta_line1, meta_line2, takeaway_body, accent_col) {
  dir.create(dirname(out_path), recursive = TRUE, showWarnings = FALSE)
  grDevices::png(
    filename = out_path,
    width = 12.0,
    height = 7.2,
    units = "in",
    res = 300,
    type = "cairo",
    bg = COL_PAPER
  )
  on.exit(grDevices::dev.off(), add = TRUE)

  print(plot_obj)

  # Unified editorial header (matches Day 1 Matplotlib npc coordinates exactly)
  grid::grid.text(
    claim,
    x = grid::unit(0.060, "npc"), y = grid::unit(0.938, "npc"),
    just = c("left", "top"),
    gp = grid::gpar(fontfamily = FONT_FAM, fontface = "bold", fontsize = 15.5, col = COL_INK_PRIMARY)
  )
  grid::grid.text(
    subtitle,
    x = grid::unit(0.060, "npc"), y = grid::unit(0.873, "npc"),
    just = c("left", "top"),
    gp = grid::gpar(fontfamily = FONT_FAM, fontface = "plain", fontsize = 10.5, col = COL_INK_SECONDARY)
  )

  # Single crisp horizontal divider separating canvas from borderless footer
  grid::grid.lines(
    x = grid::unit(c(0.060, 0.940), "npc"),
    y = grid::unit(c(0.155, 0.155), "npc"),
    gp = grid::gpar(col = COL_DIVIDER, lwd = 0.9)
  )

  # Sample & Model metadata lines
  grid::grid.text(
    paste0(meta_line1, "\n", meta_line2),
    x = grid::unit(0.060, "npc"), y = grid::unit(0.136, "npc"),
    just = c("left", "top"),
    gp = grid::gpar(fontfamily = FONT_FAM, fontface = "plain", fontsize = 8.5, col = COL_INK_SECONDARY, lineheight = 1.48)
  )

  # Takeaway anchored by bold accent tag (width measured precisely)
  tag_grob <- grid::textGrob(
    "Takeaway",
    x = grid::unit(0.060, "npc"), y = grid::unit(0.060, "npc"),
    just = c("left", "top"),
    gp = grid::gpar(fontfamily = FONT_FAM, fontface = "bold", fontsize = 8.6, col = accent_col)
  )
  grid::grid.draw(tag_grob)
  tag_w <- grid::convertWidth(grid::grobWidth(tag_grob), "npc", valueOnly = TRUE)

  grid::grid.text(
    takeaway_body,
    x = grid::unit(0.060 + tag_w + 0.011, "npc"), y = grid::unit(0.060, "npc"),
    just = c("left", "top"),
    gp = grid::gpar(fontfamily = FONT_FAM, fontface = "plain", fontsize = 8.6, col = COL_INK_PRIMARY)
  )
}

base_editorial_theme <- function() {
  theme_minimal(base_family = FONT_FAM) +
    theme(
      plot.background = element_rect(fill = COL_PAPER, colour = NA),
      panel.background = element_rect(fill = COL_PAPER, colour = NA),
      panel.grid = element_blank(),
      legend.position = "none",
      axis.line.x = element_line(colour = COL_WARM_GRAY, linewidth = 0.42),
      axis.line.y = element_blank(),
      axis.ticks.x = element_line(colour = COL_WARM_GRAY, linewidth = 0.38),
      axis.ticks.length.x = grid::unit(3.5, "pt"),
      axis.ticks.y = element_blank(),
      axis.text.x = element_text(colour = COL_INK_SECONDARY, size = 9.0, margin = margin(t = 6)),
      axis.text.y = element_text(colour = COL_INK_SECONDARY, size = 9.0, margin = margin(r = 8)),
      axis.title.x = element_blank(),
      axis.title.y = element_text(colour = COL_INK_SECONDARY, size = 9.3, margin = margin(r = 10)),
      # Aligns panel box closely to Day 1's left=0.105, right=0.800, top=0.775, bottom=0.240
      plot.margin = margin(t = 117, r = 173, b = 124, l = 42, unit = "pt")
    )
}

# --- Figure 3: Rolling 3-Month TPAP Market Share vs NPCI 30% Cap ---
focal_apps <- c("PhonePe", "Google Pay", "Paytm", top2_challengers)
duop_df <- roll_valid %>% filter(app_name %in% focal_apps)
duop_bg <- duop_df %>% filter(!app_name %in% c("PhonePe", "Google Pay"))
duop_pp <- duop_df %>% filter(app_name == "PhonePe")
duop_gp <- duop_df %>% filter(app_name == "Google Pay")

end_date_duop <- as.Date("2026-11-01")
end_pts <- duop_df %>%
  filter(date == end_date_duop) %>%
  arrange(desc(roll3_share_pct))

end_ys <- separate_y_labels(end_pts$roll3_share_pct, min_gap = 2.9, y_lo = 1.2, y_hi = 50.0)
end_pts <- end_pts %>%
  mutate(
    y_lbl = end_ys,
    lbl_text = case_when(
      app_name == "PhonePe" ~ sprintf("PhonePe\n%.1f%%", roll3_share_pct),
      app_name == "Google Pay" ~ sprintf("Google Pay\n%.1f%%", roll3_share_pct),
      TRUE ~ sprintf("%s  %.1f%%", app_name, roll3_share_pct)
    ),
    lbl_col = case_when(
      app_name == "PhonePe" ~ COL_NAVY,
      app_name == "Google Pay" ~ COL_CRIMSON,
      TRUE ~ COL_INK_SECONDARY
    ),
    lbl_face = if_else(app_name %in% c("PhonePe", "Google Pay"), "bold", "plain"),
    lbl_size = if_else(app_name %in% c("PhonePe", "Google Pay"), 3.15, 2.92)
  )

pp_nov <- duop_pp %>% filter(date == end_date_duop) %>% pull(roll3_share_pct)
gp_nov <- duop_gp %>% filter(date == end_date_duop) %>% pull(roll3_share_pct)
pp_cr2_pt <- duop_pp %>% filter(date == cr2_cross_date) %>% pull(roll3_share_pct)
gp_cr2_pt <- duop_gp %>% filter(date == cr2_cross_date) %>% pull(roll3_share_pct)

duop_ticks <- as.Date(c(
  "2025-02-01", "2025-05-01", "2025-08-01", "2025-11-01",
  "2026-02-01", "2026-05-01", "2026-08-01", "2026-11-01"
))

p_duop <- ggplot() +
  # Horizontal dotted NPCI 30% TPAP cap reference
  geom_hline(yintercept = 30, colour = COL_WARM_GRAY, linetype = "dotted", linewidth = 0.55) +
  annotate(
    "text", x = as.Date("2025-02-01"), y = 31.1, label = "NPCI 30% TPAP cap",
    hjust = 0, vjust = 0, family = FONT_FAM, size = 2.9, colour = COL_INK_SECONDARY
  ) +
  # Vertical dotted hairline marking first month monthly CR2 fell below 80%
  annotate(
    "segment", x = cr2_cross_date, xend = cr2_cross_date, y = 0, yend = 52.0,
    colour = COL_WARM_GRAY, linetype = "dotted", linewidth = 0.48
  ) +
  # Muted warm-gray comparison series: Paytm + top 2 fastest-growing challengers
  geom_line(data = duop_bg, aes(x = date, y = roll3_share_pct, group = app_name),
            colour = COL_WARM_GRAY, linewidth = 0.65) +
  geom_point(data = duop_bg %>% filter(date == end_date_duop), aes(x = date, y = roll3_share_pct),
             colour = COL_WARM_GRAY, size = 2.1) +
  # Focal duopoly lines (zero arrows, zero chart boxes)
  geom_line(data = duop_pp, aes(x = date, y = roll3_share_pct), colour = COL_NAVY, linewidth = 1.0) +
  geom_line(data = duop_gp, aes(x = date, y = roll3_share_pct), colour = COL_CRIMSON, linewidth = 1.0) +
  # Endpoint dots
  geom_point(data = duop_pp %>% filter(date == end_date_duop), aes(x = date, y = roll3_share_pct),
             shape = 21, fill = COL_NAVY, colour = COL_PAPER, stroke = 1.3, size = 3.0) +
  geom_point(data = duop_gp %>% filter(date == end_date_duop), aes(x = date, y = roll3_share_pct),
             shape = 21, fill = COL_CRIMSON, colour = COL_PAPER, stroke = 1.3, size = 3.0) +
  # Haloed catalyst dots on Apr 2026
  geom_point(aes(x = cr2_cross_date, y = pp_cr2_pt),
             shape = 21, fill = COL_NAVY, colour = COL_PAPER, stroke = 1.6, size = 3.6) +
  geom_point(aes(x = cr2_cross_date, y = gp_cr2_pt),
             shape = 21, fill = COL_CRIMSON, colour = COL_PAPER, stroke = 1.6, size = 3.6) +
  # Borderless annotation aligned beside the vertical dotted hairline in open middle band
  annotate(
    "text", x = cr2_cross_date + 14, y = 23.6,
    label = sprintf("%s · CR2 < 80%%", format(cr2_cross_date, "%b %Y")),
    hjust = 0, vjust = 1, family = FONT_FAM, fontface = "bold", size = 3.05, colour = COL_INK_PRIMARY
  ) +
  annotate(
    "text", x = cr2_cross_date + 14, y = 20.6,
    label = sprintf("PhonePe + GPay monthly share\nfirst dipped below 80%% (%.1f%%)", cr2_cross_pct),
    hjust = 0, vjust = 1, family = FONT_FAM, size = 2.85, colour = COL_INK_SECONDARY, lineheight = 1.25
  ) +
  # Direct right-endpoint labels with zero leader lines
  geom_text(
    data = end_pts,
    aes(x = end_date_duop + 18, y = y_lbl, label = lbl_text, colour = lbl_col, fontface = lbl_face, size = lbl_size),
    hjust = 0, vjust = 0.5, family = FONT_FAM, lineheight = 1.18
  ) +
  scale_colour_identity() +
  scale_size_identity() +
  scale_x_date(
    breaks = duop_ticks,
    labels = scales::date_format("%b '%y"),
    expand = c(0, 0)
  ) +
  scale_y_continuous(
    breaks = seq(0, 50, 10),
    labels = function(x) paste0(x, "%"),
    expand = c(0, 0)
  ) +
  labs(y = "Rolling 3-month volume share (%)") +
  coord_cartesian(
    xlim = c(as.Date("2025-01-20"), as.Date("2026-11-12")),
    ylim = c(0, 54),
    clip = "off"
  ) +
  base_editorial_theme()

duop_claim <- sprintf(
  "GPay nears NPCI's 30%% cap (%.1f%%); PhonePe holds at %.1f%%",
  gp_nov, pp_nov
)
duop_sub <- "Volume-weighted rolling 3-month UPI transaction share vs. 30% cap, Feb 2025–Nov 2026 (n = 22 windows)"
duop_meta1 <- sprintf(
  "Sample: Feb 2025–Nov 2026 (n = 22 rolling 3m windows; Dec 2024–Nov 2026 raw files, denom = total app volume)  ·  Gray: Paytm, %s",
  paste(top2_challengers, collapse = ", ")
)
duop_meta2 <- sprintf(
  "HC3 OLS: GPay β₁ = %+.3f pp/mo (SE %.3f, %s, R² = %.3f; ~%s)  ·  PhonePe β₁ = %+.3f pp/mo (SE %.3f, %s, R² = %.3f; ~%s)",
  reg_gp$b1, reg_gp$se1, fmt_p(reg_gp$p1), reg_gp$r2, format(gp_cross$date, "%b %Y"),
  reg_pp$b1, reg_pp$se1, fmt_p(reg_pp$p1), reg_pp$r2, format(pp_cross$date, "%b %Y")
)
duop_takeaway <- sprintf(
  "At current linear slopes, Google Pay crosses 30%% organically by %s, while PhonePe would not reach 30%% until %s.",
  format(gp_cross$date, "%b %Y"), format(pp_cross$date, "%b %Y")
)

render_editorial_png(p_duop, FIG_DUOPOLY, duop_claim, duop_sub, duop_meta1, duop_meta2, duop_takeaway, COL_NAVY)

# --- Figure 4: Monthly UPI App HHI Concentration (24 Months) ---
hhi_plot_df <- hhi_monthly %>%
  mutate(hhi_fit = reg_hhi$fitted)

end_date_hhi <- as.Date("2026-11-01")
hhi_start <- first_m$hhi
hhi_end <- last_m$hhi
hhi_fit_end <- tail(hhi_plot_df$hhi_fit, 1)
hhi_delta <- hhi_end - hhi_start
hhi_pct <- (hhi_end / hhi_start - 1) * 100

hhi_lbl_ys <- separate_y_labels(c(hhi_end, hhi_fit_end), min_gap = 250, y_lo = 2300, y_hi = 3950)
# Place actual label slightly above and trend label below when nearly tied
if (abs(hhi_end - hhi_fit_end) < 250) {
  hhi_mid <- 0.5 * (hhi_end + hhi_fit_end)
  y_lbl_act <- hhi_mid + 125
  y_lbl_trd <- hhi_mid - 125
} else {
  y_lbl_act <- hhi_lbl_ys[1]
  y_lbl_trd <- hhi_lbl_ys[2]
}

hhi_ticks <- as.Date(c(
  "2024-12-01", "2025-04-01", "2025-08-01", "2025-12-01",
  "2026-04-01", "2026-08-01", "2026-11-01"
))

p_hhi <- ggplot(hhi_plot_df, aes(x = date)) +
  # Horizontal dotted DOJ/FTC 2,500 high-concentration threshold
  geom_hline(yintercept = 2500, colour = COL_WARM_GRAY, linetype = "dotted", linewidth = 0.55) +
  annotate(
    "text", x = as.Date("2024-12-01"), y = 2545,
    label = "DOJ / FTC high-concentration threshold (2,500)",
    hjust = 0, vjust = 0, family = FONT_FAM, size = 2.9, colour = COL_INK_SECONDARY
  ) +
  # Vertical dotted hairline marking Apr 2026 (CR2 < 80%)
  annotate(
    "segment", x = cr2_cross_date, xend = cr2_cross_date, y = 2200, yend = 3875,
    colour = COL_WARM_GRAY, linetype = "dotted", linewidth = 0.48
  ) +
  # Soft translucent area fill grounding the HHI curve down to y_low = 2,200
  geom_ribbon(aes(ymin = 2200, ymax = hhi), fill = COL_NAVY, alpha = 0.07) +
  # Dashed HC3 linear trendline in light warm gray
  geom_line(aes(y = hhi_fit), colour = COL_WARM_GRAY, linetype = "dashed", linewidth = 0.78) +
  # Focal monthly HHI line in deep editorial navy
  geom_line(aes(y = hhi), colour = COL_NAVY, linewidth = 1.0) +
  # Final month dot & Apr 2026 haloed catalyst dot
  geom_point(data = hhi_plot_df %>% filter(date == end_date_hhi), aes(y = hhi),
             shape = 21, fill = COL_NAVY, colour = COL_PAPER, stroke = 1.3, size = 3.0) +
  geom_point(aes(x = cr2_cross_date, y = cr2_cross_hhi),
             shape = 21, fill = COL_NAVY, colour = COL_PAPER, stroke = 1.6, size = 3.6) +
  # Borderless annotation aligned beside the Apr 2026 hairline in open upper-right space
  annotate(
    "text", x = cr2_cross_date + 16, y = 3860,
    label = sprintf("%s · CR2 < 80%%", format(cr2_cross_date, "%b %Y")),
    hjust = 0, vjust = 1, family = FONT_FAM, fontface = "bold", size = 3.05, colour = COL_NAVY
  ) +
  annotate(
    "text", x = cr2_cross_date + 16, y = 3765,
    label = sprintf("HHI reached %s as Navi &\nsuper.money gained share", scales::comma(round(cr2_cross_hhi))),
    hjust = 0, vjust = 1, family = FONT_FAM, size = 2.85, colour = COL_INK_SECONDARY, lineheight = 1.25
  ) +
  # Direct right-endpoint labels with zero leader lines
  annotate(
    "text", x = end_date_hhi + 22, y = y_lbl_act,
    label = sprintf("Actual monthly HHI\n%s", scales::comma(round(hhi_end))),
    hjust = 0, vjust = 0.5, family = FONT_FAM, fontface = "bold", size = 3.12, colour = COL_NAVY, lineheight = 1.18
  ) +
  annotate(
    "text", x = end_date_hhi + 22, y = y_lbl_trd,
    label = sprintf("HC3 linear trend\n%+.1f pts/mo", reg_hhi$b1),
    hjust = 0, vjust = 0.5, family = FONT_FAM, size = 2.95, colour = COL_INK_SECONDARY, lineheight = 1.18
  ) +
  scale_x_date(
    breaks = hhi_ticks,
    labels = scales::date_format("%b '%y"),
    expand = c(0, 0)
  ) +
  scale_y_continuous(
    breaks = seq(2500, 4000, 500),
    labels = scales::comma,
    expand = c(0, 0)
  ) +
  labs(y = "Herfindahl-Hirschman Index (0–10,000)") +
  coord_cartesian(
    xlim = c(as.Date("2024-11-18"), as.Date("2026-11-14")),
    ylim = c(2200, 4000),
    clip = "off"
  ) +
  base_editorial_theme()

hhi_claim <- sprintf(
  "UPI app HHI fell %.0f pts (%.1f%%) to %s, still above 2,500",
  abs(hhi_delta), hhi_pct, scales::comma(round(hhi_end))
)
hhi_sub <- "Monthly Herfindahl-Hirschman Index across all reported UPI apps vs. HC3 linear trend, Dec 2024–Nov 2026"
hhi_meta1 <- sprintf(
  "Sample: Dec 2024–Nov 2026 (n = 24 months; %.1f%%–%.1f%% of NPCI volume)  ·  HHI = Σ(share_pct²)  ·  CR2: %.1f%% → %.1f%%, CR3: %.1f%% → %.1f%%",
  min(hhi_monthly$coverage_ratio_pct), max(hhi_monthly$coverage_ratio_pct),
  first_m$cr2_pct, last_m$cr2_pct, first_m$cr3_pct, last_m$cr3_pct
)
hhi_meta2 <- sprintf(
  "Model: HHI ~ t_months  ·  β₁ = %.2f pts/mo (HC3 SE = %.2f, t = %.2f, %s, R² = %.3f)  ·  Linear 2,500 crossing: ~%s",
  reg_hhi$b1, reg_hhi$se1, reg_hhi$stat1, fmt_p(reg_hhi$p1), reg_hhi$r2, format(hhi_2500$date, "%b %Y")
)
hhi_takeaway <- sprintf(
  "Concentration eased steadily (%.1f pts/mo, %s) without caps, yet UPI stays highly concentrated (+%s pts above 2,500).",
  reg_hhi$b1, fmt_p(reg_hhi$p1), scales::comma(round(hhi_end - 2500))
)

render_editorial_png(p_hhi, FIG_HHI, hhi_claim, hhi_sub, hhi_meta1, hhi_meta2, hhi_takeaway, COL_NAVY)

cat("\n", strrep("=", 92), "\n", sep = "")
cat("4. OUTPUTS WRITTEN\n")
cat(strrep("=", 92), "\n", sep = "")
cat(sprintf("  CSV : %s (%d rows)\n", OUT_SHARES, nrow(app_shares_out)))
cat(sprintf("  CSV : %s (%d rows)\n", OUT_HHI, nrow(hhi_monthly)))
cat(sprintf("  PNG : %s\n", FIG_DUOPOLY))
cat(sprintf("  PNG : %s\n", FIG_HHI))
