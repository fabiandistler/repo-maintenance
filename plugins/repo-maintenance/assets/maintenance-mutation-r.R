#!/usr/bin/env Rscript
# maintenance-mutation-r.R - the R driver of maintenance-mutation-r (#237), run from the repo
# root as `Rscript maintenance-mutation-r.R RECORDS WORKERS BUDGET FILE...`. It writes the
# records of the backend contract (top of maintenance-scan-mutation.sh) to the file RECORDS,
# never to stdout, and exits 0, 10 or 11. Decisions of #186 and #187:
#   - comparison and arithmetic operators, the set of the fmisc hand run (#171)
#   - a narrowed run (FileTestStrategy), then every survivor against the full suite
#     (FullTestStrategy); only a survivor of both is a finding. Default copy strategy
#   - a muttest error is a crash kill, its "Timed out" error a timeout
#   - muttest counts its timeout from submission, so it is the budget of the whole call:
#     (mutants / workers) x 10 x baseline seconds. Exhausted: exit 11, no kill count is trusted
#   - an isolated canary must be killed by its assertion through muttest before measuring
#     target mutants. It does not contribute to the target counts or budget.
# Mutants are planned per file in churn order until BUDGET; a file that does not fit and every
# later one is deferred, except that a first file over BUDGET is cut to it.

TEST_DIR <- "tests/testthat"
# The mirai daemons need seconds to start; a tiny suite would otherwise time out on that alone.
BUDGET_FLOOR_SECONDS <- 60

# run_budget_ms - the timeout of one muttest() call in milliseconds.
run_budget_ms <- function(mutants, workers, baseline_seconds) {
  seconds <- max(ceiling(mutants / workers) * 10 * baseline_seconds, BUDGET_FLOOR_SECONDS)
  return(as.integer(min(round(seconds * 1000), .Machine$integer.max)))
}

main <- function(args) {
  records <- args[[1]]
  workers <- as.integer(args[[2]])
  files <- args[-(1:3)]
  # The reason is the only line of the record file for a status other than 0.
  stop_with <- function(status, reason) {
    writeLines(reason, records)
    quit(save = "no", status = status)
  }
  if (!dir.exists(TEST_DIR)) stop_with(10, paste("baseline suite missing:", TEST_DIR, "does not exist"))
  baseline <- run_baseline(files[[1]])
  if (is.na(baseline)) stop_with(10, "baseline suite is red: the unmutated tests fail or do not run")
  planned <- plan_files(files, as.integer(args[[3]]))
  if (nrow(planned$rows) == 0) stop_with(11, "no mutants planned: the files have no comparison or arithmetic operator")

  canary_problem <- check_canary()
  if (!is.null(canary_problem)) stop_with(11, canary_problem)

  narrowed <- run_mutants(planned$rows, muttest::FileTestStrategy$new(), workers, baseline)
  if (!is.null(narrowed$problem)) stop_with(11, narrowed$problem)
  status <- narrowed$status
  unconfirmed <- status %in% c("survived", "no_coverage")
  if (any(unconfirmed)) {
    confirmed <- run_mutants(planned$rows[unconfirmed, ], muttest::FullTestStrategy$new(), workers, baseline)
    if (!is.null(confirmed$problem)) stop_with(11, confirmed$problem)
    status[unconfirmed] <- confirmed$status
  }
  status[status == "no_coverage"] <- "survived"
  write_records(records, planned, status)
  return(invisible(NULL))
}

# A self-contained package detects a broken copy, mutation or test path without relying on
# the target tests to kill a particular mutant. A crash is insufficient proof.
check_canary <- function() {
  canary_dir <- tempfile("maintenance-canary-")
  dir.create(canary_dir)
  old_dir <- setwd(canary_dir)
  on.exit({
    setwd(old_dir)
    unlink(canary_dir, recursive = TRUE)
  }, add = TRUE)
  dir.create("R")
  dir.create(TEST_DIR, recursive = TRUE)
  writeLines(c(
    "Package: maintenancemutationcanary",
    "Title: Mutation Testing Canary",
    "Version: 0.0.0",
    "Description: Verify that the mutation backend runs an assertion against mutated source.",
    "License: MIT"
  ), "DESCRIPTION")
  writeLines(character(), "NAMESPACE")
  canary_source <- "R/mutation-canary.R"
  writeLines("mutation_canary <- function() TRUE", canary_source)
  writeLines(
    'test_that("the canary is true", expect_identical(mutation_canary(), TRUE))',
    file.path(TEST_DIR, "test-mutation-canary.R")
  )

  baseline <- run_baseline(canary_source)
  if (is.na(baseline)) return("muttest canary baseline failed")
  canary_mutator <- muttest::Mutator$new(
    from = "TRUE", to = "FALSE", query = "",
    mutate_fn = function(code) {
      column <- regexpr("TRUE", code, fixed = TRUE)[[1]]
      return(list(list(
        code = sub("TRUE", "FALSE", code, fixed = TRUE),
        location = list(start = list(line = 1L, column = column), end = list(line = 1L, column = column + 4L)),
        replacement = "FALSE"
      )))
    }
  )
  plan <- muttest::muttest_plan(list(canary_mutator), source_files = canary_source)
  if (nrow(plan) != 1L) return("muttest canary did not plan exactly one mutation")
  outcome <- run_mutants(plan, muttest::FullTestStrategy$new(), workers = 1L, baseline_seconds = baseline)
  if (!is.null(outcome$problem)) return(paste("muttest canary:", outcome$problem))
  if (!identical(outcome$status, "assertion")) return("muttest canary was not killed by its assertion")
  return(NULL)
}

# run_baseline - seconds the unmutated suite takes, NA if it is red or does not run. It runs
# in a copy, so the target stays untouched.
run_baseline <- function(first_file) {
  dir <- muttest::default_copy_strategy()$execute(getwd(), data.frame(filename = first_file))
  old <- setwd(dir)
  on.exit({
    setwd(old)
    unlink(dir, recursive = TRUE)
  }, add = TRUE)
  started <- Sys.time()
  results <- tryCatch(
    muttest::FullTestStrategy$new()$execute(TEST_DIR, data.frame(filename = first_file), "silent"),
    error = function(e) {
      message("baseline suite did not run: ", conditionMessage(e))
      return(NULL)
    }
  )
  seconds <- as.numeric(difftime(Sys.time(), started, units = "secs"))
  green <- length(results) > 0 && sum(as.data.frame(results)[, c("failed", "error")]) == 0
  return(if (green) seconds else NA_real_)
}

# plan_files - the plan of the files that fit BUDGET, each row's index in the plan of its own
# file (for the reproduce command) and the deferred files.
plan_files <- function(files, budget) {
  chunks <- list()
  indexes <- list()
  deferred <- character()
  used <- 0L
  for (file in files) {
    if (used >= budget || length(deferred)) {
      deferred <- c(deferred, file)
      next
    }
    plan <- muttest::muttest_plan(c(muttest::comparison_operators(), muttest::arithmetic_operators()), source_files = file)
    keep <- if (used + nrow(plan) <= budget) seq_len(nrow(plan)) else if (used == 0) seq_len(budget)
    if (is.null(keep)) {
      deferred <- c(deferred, file)
    } else if (length(keep)) {
      chunks <- c(chunks, list(plan[keep, , drop = FALSE]))
      indexes <- c(indexes, list(keep))
      used <- used + length(keep)
    }
  }
  rows <- if (length(chunks)) do.call(rbind, chunks) else muttest::muttest_plan(list(), source_files = character())
  if (length(chunks)) class(rows) <- class(chunks[[1]])
  return(list(rows = rows, index = unlist(indexes), deferred = deferred))
}

# row_key - what identifies a mutant in a plan and in a reporter callback.
row_key <- function(row) {
  start <- row$mutation[[1]]$location$start
  return(paste(row$filename, start$line, start$column, row$mutator[[1]]$from, row$mutator[[1]]$to))
}

# run_mutants - one muttest() call. The status of each row in plan order, or a problem (the
# reason for exit 11) when a mutant timed out or muttest did not report every mutant.
run_mutants <- function(rows, test_strategy, workers, baseline_seconds) {
  Reporter <- R6::R6Class("OutcomeReporter", inherit = muttest::MutationReporter, public = list(
    outcomes = list(),
    add_result = function(plan, killed, survived, no_coverage, errors, error = NULL, original_code = NULL, mutated_code = NULL) {
      super$add_result(plan, killed, survived, no_coverage, errors, error, original_code, mutated_code)
      message <- if (is.null(error)) "" else conditionMessage(error)
      status <- if (errors) {
        if (grepl("Timed out", message, fixed = TRUE)) "timeout" else "crash"
      } else if (killed) {
        "assertion"
      } else if (no_coverage) {
        "no_coverage"
      } else {
        "survived"
      }
      self$outcomes[[row_key(plan)]] <- list(status = status, message = message)
      return(invisible(NULL))
    }
  ))
  reporter <- Reporter$new()
  muttest::muttest(
    rows, path = TEST_DIR, reporter = reporter, test_strategy = test_strategy,
    copy_strategy = muttest::default_copy_strategy(), workers = workers,
    timeout = run_budget_ms(nrow(rows), workers, baseline_seconds)
  )
  keys <- vapply(seq_len(nrow(rows)), function(i) row_key(rows[i, , drop = FALSE]), character(1))
  if (anyDuplicated(keys) || !setequal(keys, names(reporter$outcomes))) {
    return(list(problem = "muttest did not report exactly the planned mutants"))
  }
  outcomes <- reporter$outcomes[keys]
  status <- vapply(outcomes, function(outcome) outcome$status, character(1), USE.NAMES = FALSE)
  if (any(status == "timeout")) {
    return(list(problem = "run budget exhausted: a mutant timed out, so no kill count is trusted"))
  }
  return(list(status = status, message = vapply(outcomes, function(outcome) outcome$message, character(1), USE.NAMES = FALSE)))
}

# write_records - the count, finding and deferred records of the contract. No filter in R.
write_records <- function(path, planned, status) {
  lines <- c(
    paste("count planned", length(status)), "count filtered 0",
    paste("count assertion", sum(status == "assertion")), paste("count crash", sum(status == "crash")),
    "count timeout 0", "count tool-error 0", paste("count survived", sum(status == "survived")),
    vapply(which(status == "survived"), function(i) finding_record(planned, i), character(1)),
    if (length(planned$deferred)) paste("deferred", planned$deferred)
  )
  writeLines(lines, path)
  return(invisible(NULL))
}

# finding_record - the tab-separated finding of the mutant in row i of the plan.
finding_record <- function(planned, i) {
  row <- planned$rows[i, , drop = FALSE]
  line <- row$mutation[[1]]$location$start$line
  one_line <- function(text) trimws(gsub("[\t\r\n]+", " ", text))
  reproduce <- shQuote(sprintf(
    "library(muttest); plan <- muttest_plan(c(comparison_operators(), arithmetic_operators()), %s); muttest(plan[%d, ], test_strategy = FullTestStrategy$new(), timeout = Inf)",
    deparse(row$filename), planned$index[[i]]
  ))
  fields <- c(
    row$filename, line, paste(row$mutator[[1]]$from, "to", row$mutator[[1]]$to),
    sprintf("`%s` -> `%s`", one_line(row$original_code[[1]][[line]]), one_line(row$mutated_code[[1]][[line]])),
    paste("Rscript -e", reproduce)
  )
  return(paste0("finding ", paste(fields, collapse = "\t")))
}

if (sys.nframe() == 0) main(commandArgs(trailingOnly = TRUE))
