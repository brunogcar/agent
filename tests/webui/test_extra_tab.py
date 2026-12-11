"""tests/webui/test_extra_tab.py — the v2.2.1.0 Extra round.

The COMPANY-PAGE EXTRA TAB (the non-common instruments: stock futures /
receipts / rights / warrants / block trading — SctyCtgyNm + the
'Equity Block Trading Lot' SgmtNm case), THE HONEST-VISIBILITY RULE
(Proventos/Opções/Extra hide only when there is no data), THE ⭐
PER-ACCOUNT SIM WIDGET, THE GRADIENT GOAL BARS, and the review fixes
that rode the round (the strike repair, the SGS partial precedence, the
sector peer isolation, the F1/F2 cadence re-arms).
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


class TestTheExtraTabBackend(unittest.TestCase):
    """nav.py + registry.py + api.py + the ExtraService contract."""

    def setUp(self):
        self.NAV = _read("webui/nav.py")
        self.REG = _read("webui/adapters/registry.py")
        self.API = _read("webui/routes/api.py")
        self.SVC = _read("webui/services/extra.py")

    def test_the_extra_tab_entry(self):
        """The user's ask ("i want to add an Extra (actuall name) tab
        page, for non common situations have subtabs") — the COMPANY_TABS
        entry lands right after Opções, five subtabs deep."""
        assert '"id": "extra", "slug": "extra", "label": "Extra",' in self.NAV
        for sub, slug in (("stock_futures", "stock-future"),
                         ("receipts", "receipts"),
                         ("rights", "rights"),
                         ("warrants", "warrants"),
                         ("block_trading", "block-trading")):
            assert f'{{"id": "{sub}", "slug": "{slug}"' in self.NAV, sub

    def test_the_five_registry_keys(self):
        """One adapter key per subtab (the generic /sections/extra:<sub>
        dispatch — no new API route)."""
        for sub in ("stock_futures", "receipts", "rights", "warrants",
                    "block_trading"):
            assert f'register("extra:{sub}"' in self.REG, sub

    def test_the_fragment_route_serves_the_partial(self):
        """company_tab_fragment answers 'extra' with tab_extra.html, and
        the tab id joined _ALLOWED_TABS (the deep link never 404s)."""
        assert '"extra"' in self.API.split("_ALLOWED_TABS = ")[1].split("\n")[0]
        assert '"partials/tab_extra.html"' in self.API

    def test_the_service_buckets_and_capabilities(self):
        """The five buckets + the capabilities probe (the tab's own
        visibility contract) + the subscriptions enrichment (RIGHTS
        reads the B3 events history)."""
        assert "STOCK FUTURE" in self.SVC
        assert "RECEIPT" in self.SVC
        assert "RIGHT" in self.SVC
        assert "WARRANT" in self.SVC
        # block trading rides BOTH the category and the SgmtNm case
        assert '"ctgy_like": "BLOCK"' in self.SVC
        assert '"sgmt_like": "BLOCK"' in self.SVC
        assert "def capabilities(self, ticker: str)" in self.SVC
        assert '"any": False' in self.SVC
        # RIGHTS + the B3 subscriptions history
        assert "def _subscriptions_for(self, ticker: str)" in self.SVC


class TestTheHonestVisibilityRule(unittest.TestCase):
    """The user's ask ("those pages (tabs) as are not common, should be
    not hidden just when those have data") — Proventos/Opções/Extra
    links render only when the cheap probes find data; the deep links
    stay live either way."""

    def setUp(self):
        self.PAGES = _read("webui/routes/pages.py")
        self.TPL = _read("webui/templates/pages/company.html")
        self.EXTRA_TPL = _read("webui/templates/partials/tab_extra.html")

    def test_the_capabilities_probe(self):
        """pages.py's _company_caps — the three cheap probes (B3
        dividends + DDM agenda / the cotahist derivatives chain / the
        ExtraService buckets), memoized per ticker."""
        assert "def _company_caps(ticker: str)" in self.PAGES
        assert "has_proventos" in self.PAGES
        assert "has_options" in self.PAGES
        assert "has_extra" in self.PAGES
        # a missing/locked DB is NOT a "no data" verdict — the tab stays
        assert 'caps["has_proventos"] = True' in self.PAGES
        assert 'caps["has_options"] = True' in self.PAGES

    def test_the_template_gates_the_three_links(self):
        """company.html wraps Proventos/Opções/Extra in the capability
        ifs; the fragment endpoints stay unconditional (deep links)."""
        assert "{% if has_proventos %}" in self.TPL
        assert "{% if has_options %}" in self.TPL
        assert "{% if has_extra %}" in self.TPL

    def test_the_extra_partial_shell(self):
        """tab_extra.html — the five lazy panes + the subtab pills, the
        governance shell pattern."""
        for sub in ("stock_futures", "receipts", "rights", "warrants",
                    "block_trading"):
            assert f'id="tab-extra-{sub}"' in self.EXTRA_TPL, sub


class TestTheTickerExtraFamily(unittest.TestCase):
    """The user's ask ("make an Extra subtab in 🏷️Tickers just to show
    if any company has atm has STOCK FUTURE, RECEIPTS, RIGHTS, WARRANT
    and Block Trading create subtab for each")."""

    def setUp(self):
        self.SVC = _read("webui/services/tickers.py")
        self.TPL = _read("webui/templates/pages/ticker.html")
        self.JS = _read("webui/static/js/app.js")

    def test_the_extra_section_payload(self):
        """extra_section — one subtab per bucket, the five counts ride
        the payload (the pill badges), OR for block trading."""
        assert "def extra_section(self, sub: str = \"\")" in self.SVC
        assert '_EXTRA_SUBS: dict[str, dict[str, Any]]' in self.SVC
        assert "OR" in self.SVC.split("or_mode = bool(ctgy_like and sgmt_like)"
                                      )[0].split("def _rows")[-1]

    def test_the_family_pill_and_panel(self):
        """The Extra pill + the five sub-pills + the loader body ride
        ticker.html; the client boots the pane."""
        assert 'href="/webui/ticker/extra">Extra</a>' in self.TPL
        assert 'id="ticker-extra-body"' in self.TPL
        assert 'id="ticker-extra-subs"' in self.TPL
        assert "function initTickerExtra() {" in self.JS
        assert "function loadTickerExtra(sub) {" in self.JS
        assert "initTickerExtra();" in self.JS


class TestTheSimWidgetPerAccount(unittest.TestCase):
    """The user's ask ("is for ⭐ shared accounts and its per account,
    so on the widget on painel we need to select the account to repeat
    the values saved … the simulation is supposed to keep saved untill
    cleared")."""

    def setUp(self):
        self.JS = _read("webui/static/js/app.js")
        self.HOME = _read("webui/services/home.py")
        self.CSS = _read("webui/static/css/app.css")

    def test_the_card_carries_the_accounts(self):
        """_sim_card — every account with its OWN held tickers, ⭐
        watched/shared first (the select's own order)."""
        assert '"accounts": [],' in self.HOME
        assert '"watch": bool(acc.get("watch")),' in self.HOME
        assert 'accounts_out.sort(key=lambda a: (not a["watch"], a["name"]))' \
            in self.HOME

    def test_the_client_account_select_and_scope(self):
        """The select row, the persisted scope, the per-account options,
        the scope-aware run, and the rows-keep-saved contracts."""
        assert "homeSimScope" in self.JS              # the persisted scope
        assert "cartSimRows" in self.JS               # the panel rows persist
        assert 'id="home-sim-acc"' in self.JS         # the account select
        assert "'account:' + _homeSim.scope" in self.JS  # the run's scope
        # the rows cap + schema normalization on restore (openai)
        assert ".slice(0, 20)" in self.JS
        assert "type: (r.type === 'buy') ? 'buy' : 'sell'," in self.JS
        # the panel's own rows now persist too
        assert "localStorage.getItem('cartSimRows')" in self.JS

    def test_the_cadence_re_arms(self):
        """F1 (the home widget's restore re-arms with the LAST AUTO SET)
        + F2 (the panel section's re-open re-arm) + the timer callback
        captures the fence (openai's queued-tick race)."""
        assert "_homeSimArmLive(cardData, { auto_tickers: _homeSim.lastAuto || [] });" \
            in self.JS
        assert "_homeSim.lastAuto = (j.auto_tickers || []);" in self.JS
        assert "armSimLive({ auto_tickers: st.simAuto });" in self.JS
        assert "var gen = _simGen;" in self.JS          # the captured fence

    def test_the_compact_pass(self):
        """The user's ask ("reduce the size or the spacing … to fit
        properly without scroll bar on right side bar and even squeeze
        in a 2 col width on painel card") — the 2×2 KPI grid + the
        tightened paddings on both surfaces."""
        assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in self.CSS
        assert "#sp-sec-sim .cart-sim-kpi { padding: 4px 8px;" in self.CSS
        assert ".home-sim-scope {" in self.CSS


class TestTheReviewFixes(unittest.TestCase):
    """The v2.2.0.13 review's P1s that rode the round: the wrong
    option strikes (mistral B6-F1 — the file's own strike column wins
    over the digit-decode), the SGS malformed-empty partial precedence
    (openai P1), and the sector peer isolation (openai P2)."""

    def setUp(self):
        self.SYNC = _read("data_sources/b3/cotahist/sync_engine.py")
        self.DQ = _read("data_sources/b3/cotahist/derivatives_query.py")
        self.SGS = _read("data_sources/bcb/sgs/fetcher.py")
        self.SECTOR = _read("skills/cvm/screener/modes/sector.py")

    def test_the_file_strike_wins_at_ingest(self):
        """Both ingest paths (annual + incremental) prefer the file's
        own strike field; the digit-decode is only the fallback."""
        self.assertEqual(self.SYNC.count('_file_strike = row.get("strike")'), 2)
        self.assertIn('row["strike_parsed"] = (\n'
                      '                        float(_file_strike) if _file_strike not in',
                      self.SYNC)

    def test_the_one_time_strike_migration(self):
        """The already-synced DBs' repair — a once-per-process UPDATE on
        the first options query (strike_parsed = strike for OPTION
        rows)."""
        self.assertIn("def _migrate_strike_parsed() -> None:", self.DQ)
        self.assertIn('"UPDATE cotahist_derivatives SET strike_parsed = strike"',
                      self.DQ)
        # hooked into the strike-reading entry points
        self.assertIn("_migrate_strike_parsed()   # [v2.2.1.0] B6-F1", self.DQ)

    def test_the_sgs_partial_precedence(self):
        """An empty array WITH a malformed nextLink is partial, never
        not_found (only a COMPLETE empty chunk counts)."""
        self.assertIn("if chunk_complete:\n"
                      "                    not_found_chunks += 1",
                      self.SGS)

    def test_the_sector_peer_isolation(self):
        """The seen-CNPJ dedup set is invocation-local (a first sector
        request can no longer contaminate a later one) and the CAD
        candidate pool genuinely oversamples 2×."""
        self.assertNotIn("_seen_cnpjs: set[str] = set()",
                         self.SECTOR)
        self.assertIn("seen_cnpjs: set[str] = set()", self.SECTOR)
        self.assertIn("limit=limit * 2", self.SECTOR)


class TestTheExtraRoutesHttp(unittest.TestCase):
    """The endpoints answer — the ticker Extra section + the company
    Extra subtabs through the generic sections dispatcher."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("AGENT_TEST_NO_DEPGUARD", "1")
        sys.path.insert(0, str(REPO))
        import webui.app as m
        from fastapi.testclient import TestClient
        cls.client = TestClient(m.create_app(),
                                base_url="http://127.0.0.1:8000")

    def test_the_ticker_extra_section(self):
        r = self.client.get("/api/webui/ticker/section/extra")
        self.assertEqual(r.status_code, 200)
        j = r.json()
        self.assertEqual(j.get("status"), "ok")
        self.assertIn("sub", j)
        self.assertIn("counts", j)
        self.assertIn("stock_futures", j["counts"])

    def test_the_ticker_extra_sub_param(self):
        r = self.client.get(
            "/api/webui/ticker/section/extra?sub=warrants")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json().get("sub"), "warrants")

    def test_the_company_extra_tab_fragment(self):
        r = self.client.get("/api/webui/company/PETR4/tab/extra")
        self.assertEqual(r.status_code, 200)
        self.assertIn("tab-extra-stock_futures", r.text)

    def test_the_company_extra_sections(self):
        for sub in ("stock_futures", "receipts", "rights", "warrants",
                    "block_trading"):
            r = self.client.get(
                f"/api/webui/company/PETR4/sections/extra:{sub}")
            self.assertEqual(r.status_code, 200, sub)
            j = r.json()
            self.assertNotIn("_error", j, sub)
            self.assertEqual(j.get("status"), "ok", sub)
            self.assertTrue(j.get("sections"), sub)


if __name__ == "__main__":
    unittest.main()
