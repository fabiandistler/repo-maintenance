# The muttest 0.3.0 API that maintenance-mutation-r.R calls (names, arguments, plan columns,
# outcome rules, "Timed out"), minus mirai, treesitter and testthat. A test file is plain R run
# in a project copy with R/*.R sourced; expect(FALSE) fails it, any other error is an error.
# MUTTEST_STUB_TIMEOUT=1 times out all but the first mutant, MUTTEST_STUB_LOG=FILE gets the
# timeout and workers of each muttest() call. MUTTEST_STUB_SKIP_CANARY=1 tests
# the original canary source in place of its mutant.

Mutator <- R6Class("Mutator", public = list(
  from = NULL, to = NULL, mutate_fn = NULL,
  initialize = function(from, to, query = "", mutate_fn = NULL) {
    self$from <- from; self$to <- to; self$mutate_fn <- mutate_fn
  },
  mutate = function(code) {
    if (!is.null(self$mutate_fn)) return(self$mutate_fn(code))
    hits <- which(grepl(self$from, code, fixed = TRUE))
    lapply(hits, function(i) {
      mutated <- code
      mutated[[i]] <- sub(self$from, self$to, code[[i]], fixed = TRUE)
      at <- list(line = i, column = regexpr(self$from, code[[i]], fixed = TRUE)[[1]])
      list(code = mutated, location = list(start = at, end = at), replacement = self$to)
    })
  }
))
comparison_operators <- function() list(Mutator$new(">", ">="), Mutator$new(">", "<"), Mutator$new("==", "!="))
arithmetic_operators <- function() list(Mutator$new("+", "-"))

muttest_plan <- function(mutators, source_files) {
  rows <- list()
  for (m in mutators) for (f in source_files) for (mu in m$mutate(readLines(f))) {
    rows <- c(rows, list(data.frame(filename = f, original_code = I(list(readLines(f))), mutated_code = I(list(mu$code)),
      mutator = I(list(m)), mutation = I(list(mu[c("location", "replacement")])))))
  }
  structure(if (length(rows)) do.call(rbind, rows) else data.frame(filename = character()), class = c("muttest_plan", "data.frame"))
}

MutationReporter <- R6Class("MutationReporter", public = list(
  start_reporter = function(plan = NULL) NULL, end_reporter = function() NULL,
  add_result = function(plan, killed, survived, no_coverage, errors, error = NULL, original_code = NULL, mutated_code = NULL) NULL
))
PackageCopyStrategy <- R6Class("PackageCopyStrategy", public = list(
  execute = function(original_dir, plan) {
    dir <- tempfile("copy"); dir.create(dir)
    file.copy(list.files(original_dir, full.names = TRUE), dir, recursive = TRUE)
    dir
  }
))
default_copy_strategy <- function() PackageCopyStrategy$new()

run_tests <- function(path, files) {
  env <- new.env()
  env$expect <- function(ok) if (!ok) stop(structure(class = c("stub_failure", "error", "condition"), list(message = "failed", call = NULL)))
  env$test_that <- function(description, code) force(code)
  env$expect_identical <- function(actual, expected) env$expect(identical(actual, expected))
  for (r in list.files("R", full.names = TRUE)) sys.source(r, env)
  outcome <- function(f) tryCatch({ sys.source(file.path(path, f), env); c(0, 0) }, stub_failure = function(e) c(1, 0), error = function(e) c(0, 1))
  results <- vapply(files, outcome, c(0, 0))
  data.frame(file = files, failed = results[1, ], error = results[2, ])
}
FullTestStrategy <- R6Class("FullTestStrategy", public = list(
  execute = function(path, plan, reporter) run_tests(path, list.files(path, pattern = "^test.*[.]R$"))
))
FileTestStrategy <- R6Class("FileTestStrategy", public = list(
  execute = function(path, plan, reporter) {
    wanted <- paste0("test-", tools::file_path_sans_ext(basename(plan$filename)), ".R")
    if (file.exists(file.path(path, wanted))) run_tests(path, wanted) else structure(list(), class = "testthat_results")
  }
))

muttest <- function(plan, path, reporter, test_strategy, copy_strategy, workers, timeout) {
  if (nzchar(Sys.getenv("MUTTEST_STUB_LOG"))) cat(timeout, workers, "\n", file = Sys.getenv("MUTTEST_STUB_LOG"), append = TRUE)
  for (i in seq_len(nrow(plan))) {
    row <- plan[i, , drop = FALSE]
    result <- if (i > 1 && nzchar(Sys.getenv("MUTTEST_STUB_TIMEOUT"))) {
      simpleError("Timed out")
    } else {
      dir <- copy_strategy$execute(getwd(), row)
      code <- if (identical(row$filename, "R/mutation-canary.R") && nzchar(Sys.getenv("MUTTEST_STUB_SKIP_CANARY"))) {
        row$original_code[[1]]
      } else {
        row$mutated_code[[1]]
      }
      writeLines(code, file.path(dir, row$filename))
      old <- setwd(dir)
      tryCatch(test_strategy$execute(path, row, "silent"), error = function(e) e, finally = setwd(old))
    }
    kind <- if (inherits(result, "error")) "errors" else if (length(result) == 0) "no_coverage" else
      if (sum(result$failed) > 0) "killed" else if (sum(result$error) > 0) "errors" else "survived"
    flag <- function(name) as.numeric(kind == name)
    reporter$add_result(row, flag("killed"), flag("survived"), flag("no_coverage"), flag("errors"),
      if (inherits(result, "error")) result, row$original_code[[1]], row$mutated_code[[1]])
  }
  invisible(NA_real_)
}
