#!/usr/bin/env python3
"""The hook modules maintenance-mutation-python writes into its scratch hook directory (#338).

The backend imports this file from its own directory and writes SITECUSTOMIZE as
sitecustomize.py and CRASHLOG as maintenance_mutation_crashlog.py, first on the suite's
PYTHONPATH. Ship and copy it together with the backend.
"""

SITECUSTOMIZE = """\
import importlib
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
_path = list(sys.path)
_own = sys.modules.pop("sitecustomize", None)
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != _here]
try:
    importlib.import_module("sitecustomize")
except ModuleNotFoundError as error:
    if error.name != "sitecustomize":
        raise
    sys.modules["sitecustomize"] = _own
finally:
    sys.path[:] = _path
import maintenance_mutation_crashlog  # noqa: E402,F401
"""

# Also the pytest plugin (PYTEST_PLUGINS), so pytest never has to be imported here.
CRASHLOG = """\
"PYTEST_DONT_REWRITE: sitecustomize imports it first (#333)."

import os
import sys
import threading
import unittest.result


class CollectionError(Exception):
    pass


def record(exc_type):
    path = os.environ.get("MAINTENANCE_MUTATION_CRASH_LOG")
    if path and issubclass(exc_type, Exception) and not issubclass(exc_type, AssertionError):
        with open(path, "a", encoding="utf-8") as log:
            log.write(exc_type.__name__ + "\\n")


_excepthook = sys.excepthook
_thread_excepthook = threading.excepthook
_add_error = unittest.result.TestResult.addError


def _log_and_report(exc_type, exc, tb):
    record(exc_type)
    _excepthook(exc_type, exc, tb)


def _log_and_report_thread(args):
    record(args.exc_type)
    _thread_excepthook(args)


def _log_and_add_error(self, test, err):
    record(err[0])
    return _add_error(self, test, err)


sys.excepthook = _log_and_report
threading.excepthook = _log_and_report_thread
unittest.result.TestResult.addError = _log_and_add_error


def pytest_runtest_makereport(call):
    if call.excinfo is not None:
        record(call.excinfo.type)


def pytest_collectreport(report):
    if report.failed:
        record(CollectionError)
"""
