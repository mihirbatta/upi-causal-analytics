#!/usr/bin/env Rscript
# Day 2 (Part 2): 24-month UPI app concentration, rolling 3-month shares, and Charts 3-4.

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

get_repo_root <- function() {
  file_arg <- grep("^--file=", commandArgs(trailingOnly = FALSE), value = TRUE)
  if (length(file_arg) > 0) normalizePath(file.path(dirname(sub("^--file=", "", file_arg[1])), "..", ".."), mustWork = TRUE) else normalizePath(".", mustWork = TRUE)
}

REPO_ROOT <- get_repo_root()
APPS_DIR <- file.path(REPO_ROOT, "data", "raw", "upi_apps")
MACRO_CSV <- file.path(REPO_ROOT, "data", "processed", "upi_monthly_clean.csv")
OUT_SHARES <- file.path(REPO_ROOT, "data", "processed", "upi_app_shares_monthly.csv")
OUT_HHI <- file.path(REPO_ROOT, "data", "processed", "upi_hhi_monthly.csv")
FIG_DUOPOLY <- file.path(REPO_ROOT, "reports", "figures", "03_upi_tpap_duopoly_cap.png")
FIG_HHI <- file.path(REPO_ROOT, "reports", "figures", "04_upi_hhi_concentration.png")

COL_PAPER <- "#FAF9F6"
COL_INK_PRIMARY <- "#1C242B"
COL_INK_SECONDARY <- "#5B6570"
COL_WARM_GRAY <- "#C8CFD6"
COL_DIVIDER <- "#D8DEE4"
COL_NAVY <- "#1B3B6F"
COL_CRIMSON <- "#A63A2B"
FONT_FAM <- "FreeSans"

APP_NAME_DICT <- c(
  "phonepe" = "PhonePe", "google pay" = "Google Pay", "googlepay" = "Google Pay",
  "paytm" = "Paytm", "paytm payments bank app" = "Paytm", "one97 communications" = "Paytm",
  "navi" = "Navi", "super.money" = "super.money", "cred" = "CRED", "bhim" = "BHIM",
  "famapp by trio" = "FamApp by Trio", "famapp" = "FamApp by Trio", "whatsapp" = "WhatsApp",
  "amazon pay" = "Amazon Pay", "mobikwik" = "MobiKwik", "slice" = "Slice",
  "slice small finance bank apps" = "Slice", "bharat pe" = "BharatPe", "bharatpe" = "BharatPe",
  "lxme" = "LXME", "lxme upi" = "LXME", "kredit pe" = "Kredit.Pe", "kredit.pe" = "Kredit.Pe",
  "cheq" = "Cheq", "jar" = "Jar", "jummp" = "Jummp", "obopay" = "Obopay",
  "zagg money" = "zagg.money", "pop upi" = "POP UPI", "groww" = "Groww",
  "flipkart upi" = "Flipkart UPI", "zet" = "ZET",
  "aditya birla capital digital" = "Aditya Birla Capital Digital", "bajaj finserv" = "Bajaj Finserv",
  "curie money" = "Curie Money", "fave" = "Fave", "freo" = "Freo", "ind money" = "Ind Money",
  "jupiter money" = "Jupiter Money", "kiwi" = "Kiwi", "kreditbee" = "KreditBee",
  "money view" = "Money View", "omni card" = "Omni Card", "one card" = "One Card",
  "saathi by paynearby" = "Saathi by PayNearBy", "salary se" = "Salary Se",
  "samsung pay" = "Samsung Pay", "scapia" = "Scapia", "shri ram one" = "Shri Ram One",
  "tata pay" = "Tata Pay", "timepay" = "Timepay", "ultracash" = "Ultracash"
)

standardize_app_name <- function(raw_vec) {
  cleaned <- raw_vec %>% stringr::str_trim() %>% stringr::str_replace("\\s*#+\\s*$", "") %>% stringr::str_squish()
  mapped <- unname(APP_NAME_DICT[tolower(cleaned)])
  ifelse(is.na(mapped), cleaned, mapped)
}

parse_num <- function(x) {
  cleaned <- gsub(",", "", trimws(as.character(x)))
  cleaned[cleaned %in% c("", "-", "—", "NA", "N/A", "null")] <- NA_character_
  val <- suppressWarnings(as.numeric(cleaned))
  ifelse(is.na(val), 0, val)
}

ffill_chr <- function(v) {
  out <- trimws(as.character(v))
  out[out == ""] <- NA_character_
  for (i in seq_along(out)) if (is.na(out[i]) && i > 1) out[i] <- out[i - 1]
  out
}

parse_upi_app_file <- function(path) {
  fname <- basename(path)
  ym <- sub("\\.xlsx$", "", fname)
  mat <- as.matrix(suppressMessages(readxl::read_excel(path, sheet = 1, col_names = FALSE, col_types = "text", .name_repair = "minimal")))
  hdr_row <- which(apply(mat, 1, function(r) any(grepl("application\\s*name", tolower(r), perl = TRUE))))[1]
  if (is.na(hdr_row)) stop(sprintf("Missing 'Application Name' header in %s", fname))

  grp <- tolower(ffill_chr(mat[hdr_row, ]))
  sub <- tolower(trimws(as.character(mat[hdr_row + 1L, ])))
  app_col <- which(grepl("application\\s*name", grp))[1]
  sr_col <- which(grepl("sr\\.?\\s*no", grp))[1]
  cust_vol_col <- which(grepl("customer", grp) & grepl("vol", sub))[1]
  cust_val_col <- which(grepl("customer", grp) & grepl("val", sub))[1]
  tot_vol_col <- which(grp == "total" & grepl("vol", sub))[1]
  tot_val_col <- which(grp == "total" & grepl("val", sub))[1]
  if (any(is.na(c(app_col, cust_vol_col, tot_vol_col, tot_val_col)))) stop(sprintf("Missing expected columns in %s", fname))

  rows <- (hdr_row + 2L):nrow(mat)
  df_raw <- tibble(
    date = as.Date(paste0(sub("_", "-", ym), "-01")), ym = ym,
    sr_raw = trimws(as.character(mat[rows, sr_col])),
    app_raw = trimws(as.character(mat[rows, app_col])),
    cust_vol_mn = parse_num(mat[rows, cust_vol_col]),
    cust_val_cr = if (!is.na(cust_val_col)) parse_num(mat[rows, cust_val_col]) else NA_real_,
    total_vol_mn = parse_num(mat[rows, tot_vol_col]),
    total_val_cr = parse_num(mat[rows, tot_val_col])
  ) %>%
    filter(!is.na(app_raw), app_raw != "", !grepl("^(total|grand total|note|source|\\*)", tolower(app_raw)), suppressWarnings(!is.na(as.numeric(sr_raw))))

  is_others <- tolower(df_raw$app_raw) == "others"
  if (sum(is_others) > 1L) df_raw <- df_raw[-which(is_others)[-1], , drop = FALSE]

  df_raw %>%
    mutate(app_name = standardize_app_name(app_raw)) %>%
    select(date, ym, app_name, cust_vol_mn, cust_val_cr, total_vol_mn, total_val_cr)
}

files <- sort(list.files(APPS_DIR, pattern = "^\\d{4}_\\d{2}\\.xlsx$", full.names = TRUE))
expected_ym <- format(seq.Date(as.Date("2024-12-01"), as.Date("2026-11-01"), by = "month"), "%Y_%m")
stopifnot(length(files) == 24L, identical(sub("\\.xlsx$", "", basename(files)), expected_ym))

app_mo <- purrr::map_dfr(files, parse_upi_app_file) %>%
  group_by(date, ym, app_name) %>%
  summarise(across(c(cust_vol_mn, cust_val_cr, total_vol_mn, total_val_cr), sum), .groups = "drop")

mo_totals <- app_mo %>%
  group_by(date, ym) %>%
  summarise(n_apps = n(), total_app_vol_mn = sum(total_vol_mn), total_app_cust_vol_mn = sum(cust_vol_mn),
            total_app_val_cr = sum(total_val_cr), others_vol_mn = sum(total_vol_mn[app_name == "Others"]), .groups = "drop")

macro_df <- readr::read_csv(MACRO_CSV, show_col_types = FALSE) %>%
  select(date, npci_agg_vol_mn = volume_mn, npci_agg_val_cr = value_cr)

app_shares <- app_mo %>%
  left_join(mo_totals %>% select(date, total_app_vol_mn), by = "date") %>%
  mutate(share_pct = total_vol_mn / total_app_vol_mn * 100)

roll_panel <- app_mo %>%
  select(date, app_name, total_vol_mn) %>%
  complete(date = sort(unique(mo_totals$date)), app_name, fill = list(total_vol_mn = 0)) %>%
  left_join(mo_totals %>% select(date, total_app_vol_mn), by = "date") %>%
  arrange(app_name, date) %>%
  group_by(app_name) %>%
  mutate(roll3_app_vol_mn = zoo::rollsumr(total_vol_mn, 3, fill = NA_real_),
         roll3_total_vol_mn = zoo::rollsumr(total_app_vol_mn, 3, fill = NA_real_),
         roll3_share_pct = roll3_app_vol_mn / roll3_total_vol_mn * 100) %>%
  ungroup()

app_shares_out <- app_shares %>%
  left_join(roll_panel %>% select(date, app_name, roll3_app_vol_mn, roll3_total_vol_mn, roll3_share_pct), by = c("date", "app_name")) %>%
  arrange(date, desc(total_vol_mn)) %>%
  select(date, ym, app_name, cust_vol_mn, total_vol_mn, total_val_cr, month_total_app_vol_mn = total_app_vol_mn,
         share_pct, roll3_app_vol_mn, roll3_total_vol_mn, roll3_share_pct)
readr::write_csv(app_shares_out, OUT_SHARES)

hhi_monthly <- app_shares %>%
  group_by(date, ym) %>%
  arrange(desc(share_pct), .by_group = TRUE) %>%
  summarise(hhi = sum(share_pct^2), phonepe_share_pct = sum(share_pct[app_name == "PhonePe"]),
            gpay_share_pct = sum(share_pct[app_name == "Google Pay"]), paytm_share_pct = sum(share_pct[app_name == "Paytm"]),
            cr2_pct = phonepe_share_pct + gpay_share_pct, cr3_pct = sum(head(share_pct, 3)),
            top3_apps = paste(head(app_name, 3), collapse = ", "), .groups = "drop") %>%
  left_join(mo_totals, by = c("date", "ym")) %>%
  left_join(macro_df, by = "date") %>%
  arrange(date) %>%
  mutate(t_months = row_number() - 1L, coverage_ratio_pct = total_app_vol_mn / npci_agg_vol_mn * 100,
         cust_init_ratio_pct = total_app_cust_vol_mn / npci_agg_vol_mn * 100, cr2_below_80 = cr2_pct < 80)
readr::write_csv(hhi_monthly, OUT_HHI)

cr2_cross <- hhi_monthly %>% filter(cr2_below_80) %>% slice_head(n = 1)
roll_valid <- roll_panel %>% filter(!is.na(roll3_share_pct))
stopifnot(length(unique(roll_valid$date)) == 22L)

top2_challengers <- roll_valid %>%
  filter(date %in% c(as.Date("2025-02-01"), as.Date("2026-11-01")), !app_name %in% c("PhonePe", "Google Pay", "Paytm")) %>%
  select(date, app_name, roll3_share_pct) %>%
  pivot_wider(names_from = date, values_from = roll3_share_pct, values_fill = 0) %>%
  mutate(delta_pp = `2026-11-01` - `2025-02-01`) %>%
  arrange(desc(delta_pp)) %>% slice_head(n = 2) %>% pull(app_name)

fit_lin <- function(df, y_col) {
  mod <- lm(as.formula(paste(y_col, "~ t_months")), data = df)
  td <- broom::tidy(lmtest::coeftest(mod, vcov. = sandwich::vcovHC(mod, type = "HC3")))
  list(b0 = td$estimate[1], b1 = td$estimate[2], p1 = td$p.value[2], r2 = unname(summary(mod)$r.squared),
       fitted = unname(fitted(mod)), start_date = min(df$date))
}

calc_cross <- function(res, target) res$start_date %m+% months(as.integer(ceiling((target - res$b0) / res$b1)))
reg_hhi <- fit_lin(hhi_monthly, "hhi")
reg_pp <- fit_lin(roll_valid %>% filter(app_name == "PhonePe") %>% arrange(date) %>% mutate(t_months = row_number() - 1L), "roll3_share_pct")
reg_gp <- fit_lin(roll_valid %>% filter(app_name == "Google Pay") %>% arrange(date) %>% mutate(t_months = row_number() - 1L), "roll3_share_pct")
pp_cross_dt <- calc_cross(reg_pp, 30.0)
gp_cross_dt <- calc_cross(reg_gp, 30.0)
hhi_2500_dt <- calc_cross(reg_hhi, 2500.0)
fmt_p <- function(p) if (p < 0.001) "p < 0.001" else sprintf("p = %.3f", p)

separate_y <- function(ys, min_gap, y_lo = -Inf, y_hi = Inf) {
  n <- length(ys); ord <- order(ys); adj <- ys[ord]
  for (iter in seq_len(20)) {
    changed <- FALSE
    for (i in seq_len(n - 1)) if (adj[i + 1] - adj[i] < min_gap) {
      push <- 0.5 * (min_gap - (adj[i + 1] - adj[i]))
      adj[i] <- adj[i] - push; adj[i + 1] <- adj[i + 1] + push; changed <- TRUE
    }
    if (adj[1] < y_lo) adj <- adj + (y_lo - adj[1])
    if (adj[n] > y_hi) adj <- adj - (adj[n] - y_hi)
    if (!changed) break
  }
  out <- numeric(n); out[ord] <- adj; out
}

base_theme <- function() {
  theme_minimal(base_family = FONT_FAM) +
    theme(plot.background = element_rect(fill = COL_PAPER, colour = NA), panel.background = element_rect(fill = COL_PAPER, colour = NA),
          panel.grid = element_blank(), legend.position = "none",
          axis.line.x = element_line(colour = COL_WARM_GRAY, linewidth = 0.42), axis.line.y = element_blank(),
          axis.ticks.x = element_line(colour = COL_WARM_GRAY, linewidth = 0.38), axis.ticks.length.x = grid::unit(3.5, "pt"),
          axis.ticks.y = element_blank(), axis.text = element_text(colour = COL_INK_SECONDARY, size = 9.0),
          axis.text.x = element_text(margin = margin(t = 6)), axis.text.y = element_text(margin = margin(r = 8)),
          axis.title.x = element_blank(), axis.title.y = element_text(colour = COL_INK_SECONDARY, size = 9.3, margin = margin(r = 10)),
          plot.margin = margin(t = 117, r = 173, b = 124, l = 42, unit = "pt"))
}

render_png <- function(plot_obj, out_path, claim, subtitle, meta1, meta2, takeaway, accent) {
  dir.create(dirname(out_path), recursive = TRUE, showWarnings = FALSE)
  grDevices::png(out_path, width = 12.0, height = 7.2, units = "in", res = 300, type = "cairo", bg = COL_PAPER)
  on.exit(grDevices::dev.off(), add = TRUE)
  print(plot_obj)
  grid::grid.text(claim, x = grid::unit(0.060, "npc"), y = grid::unit(0.938, "npc"), just = c("left", "top"), gp = grid::gpar(fontfamily = FONT_FAM, fontface = "bold", fontsize = 15.5, col = COL_INK_PRIMARY))
  grid::grid.text(subtitle, x = grid::unit(0.060, "npc"), y = grid::unit(0.873, "npc"), just = c("left", "top"), gp = grid::gpar(fontfamily = FONT_FAM, fontface = "plain", fontsize = 10.5, col = COL_INK_SECONDARY))
  grid::grid.lines(x = grid::unit(c(0.060, 0.940), "npc"), y = grid::unit(c(0.155, 0.155), "npc"), gp = grid::gpar(col = COL_DIVIDER, lwd = 0.9))
  grid::grid.text(paste0(meta1, "\n", meta2), x = grid::unit(0.060, "npc"), y = grid::unit(0.136, "npc"), just = c("left", "top"), gp = grid::gpar(fontfamily = FONT_FAM, fontsize = 8.5, col = COL_INK_SECONDARY, lineheight = 1.48))
  tag <- grid::textGrob("Takeaway", x = grid::unit(0.060, "npc"), y = grid::unit(0.060, "npc"), just = c("left", "top"), gp = grid::gpar(fontfamily = FONT_FAM, fontface = "bold", fontsize = 8.6, col = accent))
  grid::grid.draw(tag)
  tw <- grid::convertWidth(grid::grobWidth(tag), "npc", valueOnly = TRUE)
  grid::grid.text(takeaway, x = grid::unit(0.060 + tw + 0.011, "npc"), y = grid::unit(0.060, "npc"), just = c("left", "top"), gp = grid::gpar(fontfamily = FONT_FAM, fontsize = 8.6, col = COL_INK_PRIMARY))
}

# --- Figure 3: Rolling 3-Month App Shares vs. 30% Cap ---
end_dt <- as.Date("2026-11-01")
cross_dt <- cr2_cross$date[1]
duop_df <- roll_valid %>% filter(app_name %in% c("PhonePe", "Google Pay", "Paytm", top2_challengers))
duop_pp <- duop_df %>% filter(app_name == "PhonePe")
duop_gp <- duop_df %>% filter(app_name == "Google Pay")
duop_bg <- duop_df %>% filter(!app_name %in% c("PhonePe", "Google Pay"))
end_pts <- duop_df %>% filter(date == end_dt) %>% arrange(desc(roll3_share_pct)) %>%
  mutate(y_lbl = separate_y(roll3_share_pct, 2.9, 1.2, 50.0),
         lbl_text = if_else(app_name %in% c("PhonePe", "Google Pay"), sprintf("%s\n%.1f%%", app_name, roll3_share_pct), sprintf("%s  %.1f%%", app_name, roll3_share_pct)),
         lbl_col = case_when(app_name == "PhonePe" ~ COL_NAVY, app_name == "Google Pay" ~ COL_CRIMSON, TRUE ~ COL_INK_SECONDARY),
         lbl_face = if_else(app_name %in% c("PhonePe", "Google Pay"), "bold", "plain"),
         lbl_size = if_else(app_name %in% c("PhonePe", "Google Pay"), 3.15, 2.92))

p_duop <- ggplot() +
  geom_hline(yintercept = 30, colour = COL_WARM_GRAY, linetype = "dotted", linewidth = 0.55) +
  annotate("text", x = as.Date("2025-02-01"), y = 31.1, label = "NPCI 30% TPAP cap", hjust = 0, vjust = 0, family = FONT_FAM, size = 2.9, colour = COL_INK_SECONDARY) +
  annotate("segment", x = cross_dt, xend = cross_dt, y = 0, yend = 52.0, colour = COL_WARM_GRAY, linetype = "dotted", linewidth = 0.48) +
  geom_line(data = duop_bg, aes(date, roll3_share_pct, group = app_name), colour = COL_WARM_GRAY, linewidth = 0.65) +
  geom_point(data = duop_bg %>% filter(date == end_dt), aes(date, roll3_share_pct), colour = COL_WARM_GRAY, size = 2.1) +
  geom_line(data = duop_pp, aes(date, roll3_share_pct), colour = COL_NAVY, linewidth = 1.0) +
  geom_line(data = duop_gp, aes(date, roll3_share_pct), colour = COL_CRIMSON, linewidth = 1.0) +
  geom_point(data = duop_pp %>% filter(date == end_dt), aes(date, roll3_share_pct), shape = 21, fill = COL_NAVY, colour = COL_PAPER, stroke = 1.3, size = 3.0) +
  geom_point(data = duop_gp %>% filter(date == end_dt), aes(date, roll3_share_pct), shape = 21, fill = COL_CRIMSON, colour = COL_PAPER, stroke = 1.3, size = 3.0) +
  geom_point(aes(x = cross_dt, y = duop_pp$roll3_share_pct[duop_pp$date == cross_dt]), shape = 21, fill = COL_NAVY, colour = COL_PAPER, stroke = 1.6, size = 3.6) +
  geom_point(aes(x = cross_dt, y = duop_gp$roll3_share_pct[duop_gp$date == cross_dt]), shape = 21, fill = COL_CRIMSON, colour = COL_PAPER, stroke = 1.6, size = 3.6) +
  annotate("text", x = cross_dt + 14, y = 23.6, label = sprintf("%s · Top 2 share < 80%%", format(cross_dt, "%b %Y")), hjust = 0, vjust = 1, family = FONT_FAM, fontface = "bold", size = 3.05, colour = COL_INK_PRIMARY) +
  annotate("text", x = cross_dt + 14, y = 20.6, label = sprintf("PhonePe + GPay monthly share\nfirst dipped below 80%% (%.1f%%)", cr2_cross$cr2_pct[1]), hjust = 0, vjust = 1, family = FONT_FAM, size = 2.85, colour = COL_INK_SECONDARY, lineheight = 1.25) +
  geom_text(data = end_pts, aes(end_dt + 18, y_lbl, label = lbl_text, colour = lbl_col, fontface = lbl_face, size = lbl_size), hjust = 0, vjust = 0.5, family = FONT_FAM, lineheight = 1.18) +
  scale_colour_identity() + scale_size_identity() +
  scale_x_date(breaks = seq.Date(as.Date("2025-02-01"), as.Date("2026-11-01"), by = "3 months"), labels = scales::date_format("%b '%y"), expand = c(0, 0)) +
  scale_y_continuous(breaks = seq(0, 50, 10), labels = function(x) paste0(x, "%"), expand = c(0, 0)) +
  labs(y = "Rolling 3-month volume share (%)") +
  coord_cartesian(xlim = c(as.Date("2025-01-20"), as.Date("2026-11-12")), ylim = c(0, 54), clip = "off") +
  base_theme()

render_png(
  p_duop, FIG_DUOPOLY,
  sprintf("GPay nears NPCI's 30%% cap (%.1f%%); PhonePe holds at %.1f%%", duop_gp$roll3_share_pct[duop_gp$date == end_dt], duop_pp$roll3_share_pct[duop_pp$date == end_dt]),
  "Volume-weighted rolling 3-month UPI transaction share vs. 30% cap, Feb 2025–Nov 2026 (n = 22 windows)",
  sprintf("Sample: Feb 2025–Nov 2026 (n = 22 rolling 3-month windows; total reported app volume)  ·  Gray: Paytm, %s", paste(top2_challengers, collapse = ", ")),
  sprintf("Linear trend: GPay %+.3f pp/mo (%s, R² = %.3f, ~%s)  ·  PhonePe %+.3f pp/mo (%s, R² = %.3f, ~%s)", reg_gp$b1, fmt_p(reg_gp$p1), reg_gp$r2, format(gp_cross_dt, "%b %Y"), reg_pp$b1, fmt_p(reg_pp$p1), reg_pp$r2, format(pp_cross_dt, "%b %Y")),
  sprintf("At current linear trends, Google Pay crosses 30%% organically by %s, while PhonePe would not reach 30%% until %s.", format(gp_cross_dt, "%b %Y"), format(pp_cross_dt, "%b %Y")),
  COL_NAVY
)

# --- Figure 4: Monthly UPI App HHI Concentration ---
first_m <- hhi_monthly %>% slice(1); last_m <- hhi_monthly %>% slice(n())
hhi_df <- hhi_monthly %>% mutate(hhi_fit = reg_hhi$fitted)
hhi_mid <- 0.5 * (last_m$hhi + tail(hhi_df$hhi_fit, 1))
y_act <- if (abs(last_m$hhi - tail(hhi_df$hhi_fit, 1)) < 250) hhi_mid + 125 else last_m$hhi
y_trd <- if (abs(last_m$hhi - tail(hhi_df$hhi_fit, 1)) < 250) hhi_mid - 125 else tail(hhi_df$hhi_fit, 1)

p_hhi <- ggplot(hhi_df, aes(x = date)) +
  geom_hline(yintercept = 2500, colour = COL_WARM_GRAY, linetype = "dotted", linewidth = 0.55) +
  annotate("text", x = as.Date("2024-12-01"), y = 2545, label = "High-concentration benchmark (2,500)", hjust = 0, vjust = 0, family = FONT_FAM, size = 2.9, colour = COL_INK_SECONDARY) +
  annotate("segment", x = cross_dt, xend = cross_dt, y = 2200, yend = 3875, colour = COL_WARM_GRAY, linetype = "dotted", linewidth = 0.48) +
  geom_ribbon(aes(ymin = 2200, ymax = hhi), fill = COL_NAVY, alpha = 0.07) +
  geom_line(aes(y = hhi_fit), colour = COL_WARM_GRAY, linetype = "dashed", linewidth = 0.78) +
  geom_line(aes(y = hhi), colour = COL_NAVY, linewidth = 1.0) +
  geom_point(data = hhi_df %>% filter(date == end_dt), aes(y = hhi), shape = 21, fill = COL_NAVY, colour = COL_PAPER, stroke = 1.3, size = 3.0) +
  geom_point(aes(x = cross_dt, y = cr2_cross$hhi[1]), shape = 21, fill = COL_NAVY, colour = COL_PAPER, stroke = 1.6, size = 3.6) +
  annotate("text", x = cross_dt + 16, y = 3860, label = sprintf("%s · Top 2 share < 80%%", format(cross_dt, "%b %Y")), hjust = 0, vjust = 1, family = FONT_FAM, fontface = "bold", size = 3.05, colour = COL_NAVY) +
  annotate("text", x = cross_dt + 16, y = 3765, label = sprintf("HHI reached %s as Navi &\nsuper.money gained share", scales::comma(round(cr2_cross$hhi[1]))), hjust = 0, vjust = 1, family = FONT_FAM, size = 2.85, colour = COL_INK_SECONDARY, lineheight = 1.25) +
  annotate("text", x = end_dt + 22, y = y_act, label = sprintf("Actual monthly HHI\n%s", scales::comma(round(last_m$hhi))), hjust = 0, vjust = 0.5, family = FONT_FAM, fontface = "bold", size = 3.12, colour = COL_NAVY, lineheight = 1.18) +
  annotate("text", x = end_dt + 22, y = y_trd, label = sprintf("Linear trend\n%+.1f pts/mo", reg_hhi$b1), hjust = 0, vjust = 0.5, family = FONT_FAM, size = 2.95, colour = COL_INK_SECONDARY, lineheight = 1.18) +
  scale_x_date(breaks = as.Date(c("2024-12-01", "2025-04-01", "2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-11-01")), labels = scales::date_format("%b '%y"), expand = c(0, 0)) +
  scale_y_continuous(breaks = seq(2500, 4000, 500), labels = scales::comma, expand = c(0, 0)) +
  labs(y = "Herfindahl-Hirschman Index (0–10,000)") +
  coord_cartesian(xlim = c(as.Date("2024-11-18"), as.Date("2026-11-14")), ylim = c(2200, 4000), clip = "off") +
  base_theme()

render_png(
  p_hhi, FIG_HHI,
  sprintf("UPI app HHI fell %.0f pts (%.1f%%) to %s, still above 2,500", abs(last_m$hhi - first_m$hhi), (last_m$hhi / first_m$hhi - 1) * 100, scales::comma(round(last_m$hhi))),
  "Monthly Herfindahl-Hirschman Index across all reported UPI apps vs. linear trend, Dec 2024–Nov 2026",
  sprintf("Sample: Dec 2024–Nov 2026 (n = 24 months; %.1f%%–%.1f%% of NPCI volume)  ·  Top 2 share: %.1f%% → %.1f%%, Top 3 share: %.1f%% → %.1f%%",
          min(hhi_monthly$coverage_ratio_pct), max(hhi_monthly$coverage_ratio_pct), first_m$cr2_pct, last_m$cr2_pct, first_m$cr3_pct, last_m$cr3_pct),
  sprintf("Linear trend: %.2f pts/mo (%s, R² = %.3f)  ·  At current pace, reaches 2,500 around %s", reg_hhi$b1, fmt_p(reg_hhi$p1), reg_hhi$r2, format(hhi_2500_dt, "%b %Y")),
  sprintf("Concentration eased steadily (%.1f pts/mo, %s) without caps, yet UPI stays highly concentrated (+%s pts above 2,500).", reg_hhi$b1, fmt_p(reg_hhi$p1), scales::comma(round(last_m$hhi - 2500))),
  COL_NAVY
)

cat(sprintf("Day 2 complete: HHI %.1f -> %.1f | Top 2 %.2f%% -> %.2f%% (crossed <80%% %s) | GPay ~%s, PhonePe ~%s\n",
            first_m$hhi, last_m$hhi, first_m$cr2_pct, last_m$cr2_pct, format(cross_dt, "%b %Y"), format(gp_cross_dt, "%b %Y"), format(pp_cross_dt, "%b %Y")))
