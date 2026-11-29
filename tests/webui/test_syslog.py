"""tests/webui/test_syslog.py — the syslog area (the terminal tail the
📜 drawer reads + the request log).

The v1.28.1 visibility round:

  1. THE PRINT TEE — _StdoutTee parses [ratios]/[webui]/plain lines
     into sources and levels (the stderr tee warns/errors), coalesces
     partial writes, and passes every byte through to the original
     stream (PowerShell unchanged); attach_print_tee() is idempotent.
  2. THE REQUEST LOG — the request lines carry the QUERY STRING minus
     the _t= cache-buster ("i want that log to display more info").

Run:  python -m pytest tests/webui/test_syslog.py -v
"""
from __future__ import annotations


# ── 1. The print tee ─────────────────────────────────────────────────────────

def test_stdout_tee_parses_sources_and_levels():
    import io
    from webui.services.syslog import _StdoutTee, syslog

    # unique markers — the ring buffer is process-global and other tests
    # (the HTTP clients, engine runs) flood it; anchoring on len() would
    # race. Search for OUR lines instead.
    marker = f"zz{next(iter({id(object()): 1}))}"
    buf = io.StringIO()
    tee = _StdoutTee(buf, is_stderr=False)
    tee.write(f"  [ratios] 12/49 {marker}-r (0.00s, total 0.1s) = 0.5841\n")
    tee.write(f"[webui] screener {marker}-w partial: valuation indisponível\n")
    tee.write(f"plain informational line {marker}-a\n")
    err_tee = _StdoutTee(io.StringIO(), is_stderr=True)
    err_tee.write(f"[webui] backtest run failed: {marker}-f\n")
    err_tee.write(f"Traceback (most recent call last): {marker}-t\n")
    tee.write(f"{marker}-p1")
    tee.write(" coalesced\n")   # partial writes must NOT log twice

    def find(tag):
        for e in reversed(syslog.snapshot(5000)):
            if marker in e["message"] and tag in e["message"]:
                return e
        return None

    r = find(f"{marker}-r");  assert r and r["source"] == "ratios" and r["level"] == "info"
    w = find(f"{marker}-w");  assert w and w["source"] == "webui" and w["level"] == "info"
    a = find(f"{marker}-a");  assert a and a["source"] == "app" and a["level"] == "info"
    f = find(f"{marker}-f");  assert f and f["source"] == "webui" and f["level"] == "warning"
    t = find(f"{marker}-t");  assert t and t["source"] == "stderr" and t["level"] == "error"
    p = find("coalesced");    assert p and p["message"].strip() == f"{marker}-p1 coalesced"
    # the ORIGINAL stream still received every byte (PowerShell unchanged)
    assert marker in buf.getvalue()


# ── 2. The request log's query string ────────────────────────────────────────

def test_request_log_carries_the_query_string_sans_cache_buster():
    from webui.services.syslog import RequestLoggingMiddleware
    scope = {"type": "http", "method": "GET", "path": "/api/webui/tools/comparison/search",
             "query_string": b"q=pomo4&_t=1795648483839"}
    assert RequestLoggingMiddleware._path_with_query(scope) == \
        "/api/webui/tools/comparison/search?q=pomo4"
    # only the cache-buster → bare path; nothing at all → bare path
    assert RequestLoggingMiddleware._path_with_query(
        {"path": "/x", "query_string": b"_t=42"}) == "/x"
    assert RequestLoggingMiddleware._path_with_query(
        {"path": "/x", "query_string": b""}) == "/x"


def test_attach_print_tee_is_idempotent(monkeypatch):
    import sys as _sys
    import webui.services.syslog as sl
    saved_out, saved_err = _sys.stdout, _sys.stderr
    try:
        sl.attach_print_tee()
        wrapped_out, wrapped_err = _sys.stdout, _sys.stderr
        assert isinstance(wrapped_out, sl._StdoutTee)
        sl.attach_print_tee()                     # second call → no-op
        assert _sys.stdout is wrapped_out and _sys.stderr is wrapped_err
        # the tee passes everything through to the original stream
        assert wrapped_out.write("x") >= 1
    finally:
        monkeypatch.setattr(_sys, "stdout", saved_out, raising=False)
        monkeypatch.setattr(_sys, "stderr", saved_err, raising=False)
