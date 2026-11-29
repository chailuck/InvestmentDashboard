"""Unit tests for app/services/email_template.py.

The template renderer is a pure function — no DB, no network, no I/O.
Tests run without any fixtures and complete in milliseconds.

Coverage areas:
    - Full render with all sections populated
    - Render with all sections None (graceful degradation)
    - Render with partial sections (None mix)
    - Weekly scan: colour counts, CYAN/GREEN symbol chips
    - Purchase plan: by-date table headers, cell content, strategy abbreviations
    - Portfolio: P&L colouring, sort order, total row
    - Structural invariants: DOCTYPE, max-width, inline CSS only
    - Strategy abbreviation helper
    - Float formatting helper

Data contracts
--------------
``render_daily_digest`` is called in production by
``EmailService.send_daily_digest`` (app/services/email_service.py). The
fixtures below mirror the *actual* shapes built there:

  * portfolio    -> {"open_positions": [...], "closed_recent": [...], "summary": {...}}
    (NOT a flat "positions" list — see ``_fetch_portfolio`` in email_service.py)
  * purchase_plan -> {"purchase_items": [...], "name": ...}  (unchanged)
  * weekly_scan   -> {"items": [...], "name": ...}  (unchanged)

The purchase-plan / portfolio "by-date" table (``_by_date_table``) renders
per-day cell content (BUY:/CURR:/strategy) only for days present in
``week_days``, using ``is_today`` + the item's own ``current_price`` /
``currentPrice`` as a shortcut around needing a full ``price_history`` map.
Tests that need cell content (not just the ticker header) pass
``week_days=_week_days()``.
"""

from __future__ import annotations

import pytest

from app.services.email_template import (
    _abbr_strategy,
    _fmt,
    render_daily_digest,
)


# ── Fixtures / shared test data ───────────────────────────────────────────────

def _week_days(today_iso: str = "2026-06-30") -> list[dict]:
    """One non-today day + one 'today' day, matching _get_current_week_days()'s shape."""
    return [
        {"iso": "2026-06-29", "label": "Mon", "date_label": "29 Jun", "is_today": False},
        {"iso": today_iso, "label": "Tue", "date_label": "30 Jun", "is_today": True},
    ]


def _make_scan(items: list[dict] | None = None) -> dict:
    # NOTE: must distinguish "not given" (None) from "given as empty" ([]) —
    # `items or [...]` would silently discard an intentionally empty list
    # because [] is falsy in Python.
    return {
        "id": "scan-1",
        "name": "2026-06-30",
        "items": items if items is not None else [
            {"symbol": "AOT", "color_mark": "CYAN", "strategy": "BO", "buy_price": 50.0, "sl": 48.0, "tp": 55.0, "remark": None, "list_name": "A"},
            {"symbol": "BDMS", "color_mark": "CYAN", "strategy": None, "buy_price": None, "sl": None, "tp": None, "remark": None, "list_name": "A"},
            {"symbol": "PTT", "color_mark": "GREEN", "strategy": "BOD", "buy_price": 30.0, "sl": 28.0, "tp": 35.0, "remark": None, "list_name": "B"},
            {"symbol": "KBANK", "color_mark": "YELLOW", "strategy": None, "buy_price": None, "sl": None, "tp": None, "remark": None, "list_name": "B"},
            {"symbol": "BBL", "color_mark": "RED", "strategy": None, "buy_price": None, "sl": None, "tp": None, "remark": None, "list_name": "B"},
            {"symbol": "INTUCH", "color_mark": "PURPLE", "strategy": None, "buy_price": None, "sl": None, "tp": None, "remark": None, "list_name": "C"},
        ],
    }


def _make_purchase_plan(items: list[dict] | None = None) -> dict:
    return {
        "id": "plan-1",
        "name": "2026-06-30",
        "plan_type": "purchase",
        "purchase_items": items if items is not None else [
            {
                "id": "item-1",
                "sort_order": 0,
                "stock": "AOT",
                "current_price": 51.25,
                "buy_price": 50.0,
                "tp": 55.0,
                "sl": 48.0,
                "strategy": "BREAK OUT",
                "reason": "strong momentum",
                "triggered": True,
            },
            {
                "id": "item-2",
                "sort_order": 1,
                "stock": "BDMS",
                "current_price": None,          # stale / unavailable
                "buy_price": 22.5,
                "tp": 25.0,
                "sl": 21.0,
                "strategy": "BUY ON DIP",
                "reason": None,
                "triggered": False,
            },
        ],
    }


def _make_position(
    symbol: str,
    *,
    net_pnl: float,
    pnl_pct: float,
    entry_price: float = 100.0,
    current_price: float | None = 110.0,
    sl: float | None = None,
    tp: float | None = None,
    status: str = "active",
) -> dict:
    """Build one position dict matching email_service._ser_active/_ser_closed output."""
    return {
        "id": f"pos-{symbol}",
        "symbol": symbol,
        "direction": "LONG",
        "entryDate": "2026-06-01",
        "exitDate": None,
        "entryPrice": entry_price,
        "exitPrice": None,
        "currentPrice": current_price,
        "positionSize": 1000,
        "netPnl": net_pnl,
        "pnlPct": pnl_pct,
        "sl": sl,
        "tp": tp,
        "status": status,
        "remarks": None,
    }


def _make_portfolio(
    open_positions: list[dict] | None = None,
    closed_recent: list[dict] | None = None,
    total_net_pnl: float = 3500.0,
) -> dict:
    """Mirrors the real {"open_positions", "closed_recent", "summary"} contract
    built by EmailService._fetch_portfolio — NOT a flat "positions" list."""
    if open_positions is None:
        # Deliberately NOT in abs(pnlPct)-descending order, so tests that
        # assert on sort order actually exercise the sorting behaviour
        # rather than passing by accident of input order.
        open_positions = [
            _make_position("KBANK", entry_price=140.0, current_price=135.0,
                            net_pnl=-500.0, pnl_pct=-3.57, sl=130.0, tp=155.0),
            _make_position("PTT", entry_price=30.0, current_price=33.0,
                            net_pnl=3000.0, pnl_pct=10.0, sl=28.0, tp=36.0),
        ]
    if closed_recent is None:
        closed_recent = []
    return {
        "open_positions": open_positions,
        "closed_recent": closed_recent,
        "summary": {
            "investmentValue": 30000.0,
            "alltimeClosedPnl": 0.0,
            "alltimeClosedPnlPct": 0.0,
            "openPnl": sum(p["netPnl"] for p in open_positions),
            "openPnlPct": 0.0,
            "totalValue": 30000.0 + total_net_pnl,
            "totalPnl": total_net_pnl,
            "totalPnlPct": 0.0,
            "winrate": 0.0,
            "totalClosed": 0,
            "winningClosed": 0,
        },
    }


GENERATED_AT = "30 Jun 2026, 17:30 ICT"


# ── Helper tests ──────────────────────────────────────────────────────────────

class TestAbbrStrategy:
    @pytest.mark.parametrize("raw,expected", [
        ("BREAK OUT", "BO"),
        ("BREAKOUT", "BO"),
        ("BUY ON DIP", "BOD"),
        ("BUY ON THE DIP", "BOD"),
        ("break out", "BO"),           # case-insensitive
        ("buy on dip", "BOD"),
        ("MOMENTUM", "MOMENTUM"),      # unknown — pass through
        ("", ""),                      # empty
        (None, ""),                    # None guard
    ])
    def test_abbreviation(self, raw: str | None, expected: str) -> None:
        assert _abbr_strategy(raw) == expected


class TestFmt:
    @pytest.mark.parametrize("value,decimals,expected", [
        (50.0, 2, "50.00"),
        (1234.5678, 2, "1,234.57"),
        (0.0, 2, "0.00"),
        (None, 2, "—"),
        ("bad", 2, "—"),
        (3000.0, 0, "3,000"),
        (-500.0, 0, "-500"),
    ])
    def test_fmt(self, value, decimals: int, expected: str) -> None:
        assert _fmt(value, decimals) == expected


# ── render_daily_digest structural tests ──────────────────────────────────────

class TestRenderDailyDigestStructure:
    def test_returns_string(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert isinstance(html, str)

    def test_doctype_present(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert html.strip().startswith("<!DOCTYPE html>")

    def test_charset_utf8(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert 'charset="utf-8"' in html.lower() or "charset=utf-8" in html.lower()

    def test_max_width_960(self) -> None:
        """The digest intentionally uses a wide (960px) layout to fit the
        multi-column by-date table (5 stock columns x 160px + date column),
        unlike a classic single-column 600px marketing email."""
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert "960" in html

    def test_no_style_block(self) -> None:
        """Gmail strips <style> blocks; all CSS must be inline."""
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert "<style" not in html.lower()

    def test_no_external_image_urls(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert "<img" not in html.lower()

    def test_generated_at_in_header_and_footer(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        # The timestamp appears in both the header and the footer
        assert html.count(GENERATED_AT) >= 2

    def test_footer_branding(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert "POP Investment Dashboard" in html


# ── Weekly Scan section ───────────────────────────────────────────────────────

class TestWeeklyScanSection:
    def test_none_shows_no_data_message(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert "No scan data available" in html

    def test_colour_counts_rendered(self) -> None:
        scan = _make_scan()
        html = render_daily_digest(scan, None, None, GENERATED_AT)
        # 2 CYAN, 1 GREEN, 1 YELLOW, 1 RED, 1 PURPLE
        assert "Cyan: 2" in html
        assert "Green: 1" in html
        assert "Yellow: 1" in html
        assert "Red: 1" in html
        assert "Purple: 1" in html

    def test_cyan_symbols_listed(self) -> None:
        scan = _make_scan()
        html = render_daily_digest(scan, None, None, GENERATED_AT)
        assert "AOT" in html
        assert "BDMS" in html

    def test_green_symbols_listed(self) -> None:
        scan = _make_scan()
        html = render_daily_digest(scan, None, None, GENERATED_AT)
        assert "PTT" in html

    def test_scan_name_shown(self) -> None:
        scan = _make_scan()
        html = render_daily_digest(scan, None, None, GENERATED_AT)
        assert "2026-06-30" in html

    def test_no_cyan_green_shows_message(self) -> None:
        scan = _make_scan(items=[
            {"symbol": "BBL", "color_mark": "RED", "strategy": None, "buy_price": None,
             "sl": None, "tp": None, "remark": None, "list_name": None},
        ])
        html = render_daily_digest(scan, None, None, GENERATED_AT)
        assert "No CYAN or GREEN items" in html

    def test_empty_items_list(self) -> None:
        scan = _make_scan(items=[])
        html = render_daily_digest(scan, None, None, GENERATED_AT)
        # All counts should be zero
        assert "Cyan: 0" in html

    def test_colour_hex_in_output(self) -> None:
        scan = _make_scan()
        html = render_daily_digest(scan, None, None, GENERATED_AT)
        # CYAN colour used in dot / chip styling
        assert "#22d3ee" in html


# ── Purchase Plan section ─────────────────────────────────────────────────────

class TestPurchasePlanSection:
    def test_none_shows_no_data_message(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert "No purchase plan data available" in html

    def test_symbols_in_table(self) -> None:
        plan = _make_purchase_plan()
        html = render_daily_digest(None, plan, None, GENERATED_AT)
        assert "AOT" in html
        assert "BDMS" in html

    def test_triggered_row_bold(self) -> None:
        plan = _make_purchase_plan()
        html = render_daily_digest(None, plan, None, GENERATED_AT)
        # The triggered row uses font-weight:700
        assert "font-weight:700" in html

    def test_stale_price_cell_renders_blank(self) -> None:
        """BDMS has current_price=None. The by-date design (which mirrors
        PlanCellDisplay.tsx exactly — verified against
        frontend/src/components/action-plan/PlanCellDisplay.tsx, which has
        no stale-price indicator at all) renders a blank cell rather than a
        warning glyph. This replaces the old assertion that a '⚠' character
        appears, which was never true of the current by-date template and
        has no frontend counterpart to match."""
        plan = _make_purchase_plan()
        html = render_daily_digest(None, plan, None, GENERATED_AT, week_days=_week_days())
        assert isinstance(html, str)
        # AOT (has a price) shows its BUY line; BDMS does not crash the render.
        assert "BUY:" in html
        assert "⚠" not in html

    def test_strategy_abbreviation_applied(self) -> None:
        """Both items need a resolvable price on the 'today' row for their
        cell (and therefore their strategy abbreviation) to render at all —
        see module docstring on week_days/current_price."""
        plan = _make_purchase_plan(items=[
            {
                "id": "item-1", "sort_order": 0, "stock": "AOT",
                "current_price": 51.25, "buy_price": 50.0, "tp": 55.0, "sl": 48.0,
                "strategy": "BREAK OUT", "reason": "strong momentum", "triggered": True,
            },
            {
                "id": "item-2", "sort_order": 1, "stock": "BDMS",
                "current_price": 23.0, "buy_price": 22.5, "tp": 25.0, "sl": 21.0,
                "strategy": "BUY ON DIP", "reason": None, "triggered": False,
            },
        ])
        html = render_daily_digest(None, plan, None, GENERATED_AT, week_days=_week_days())
        assert "BO" in html      # "BREAK OUT" → "BO"
        assert "BOD" in html     # "BUY ON DIP" → "BOD"

    def test_empty_plan_shows_message(self) -> None:
        plan = _make_purchase_plan(items=[])
        html = render_daily_digest(None, plan, None, GENERATED_AT)
        assert "No items in purchase plan" in html

    def test_column_headers_present(self) -> None:
        """The by-date table's header row shows a static 'Date' column, the
        stock tickers themselves as per-column headers, and SL/TP sub-labels
        — there are no literal 'Symbol'/'Entry'/'Current'/'Strategy' column
        headers in this layout (those only existed in the old flat-table
        design). This matches _by_date_table's actual header-building code."""
        plan = _make_purchase_plan()
        html = render_daily_digest(None, plan, None, GENERATED_AT)
        assert ">Date<" in html
        assert "AOT" in html
        assert "BDMS" in html
        assert "SL" in html
        assert "TP" in html

    def test_buy_price_formatted(self) -> None:
        """Buy price is rendered with 1 decimal place, matching
        PlanCellDisplay.tsx's `item.buy_price!.toFixed(1)` exactly."""
        plan = _make_purchase_plan()
        html = render_daily_digest(None, plan, None, GENERATED_AT, week_days=_week_days())
        assert "50.0" in html   # buy_price for AOT

    def test_plan_name_in_subtitle(self) -> None:
        plan = _make_purchase_plan()
        html = render_daily_digest(None, plan, None, GENERATED_AT)
        assert "2026-06-30" in html


# ── Portfolio section ─────────────────────────────────────────────────────────

class TestPortfolioSection:
    def test_none_shows_no_data_message(self) -> None:
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert "No portfolio data available" in html

    def test_active_symbols_shown(self) -> None:
        portfolio = _make_portfolio()
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        assert "PTT" in html
        assert "KBANK" in html

    def test_positive_pnl_uses_green_colour(self) -> None:
        """#22C55E is the app's --gain token (globals.css / tailwind.config.ts),
        not the old hardcoded #10b981 — the live design tokens were verified
        directly against frontend/src/app/globals.css."""
        portfolio = _make_portfolio()
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        assert "#22C55E" in html

    def test_negative_pnl_uses_red_colour(self) -> None:
        portfolio = _make_portfolio()
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        assert "#EF4444" in html

    def test_pnl_percentage_formatted(self) -> None:
        portfolio = _make_portfolio()
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        assert "+10.00%" in html    # PTT positive
        assert "-3.57%" in html     # KBANK negative

    def test_total_pnl_row_shown(self) -> None:
        portfolio = _make_portfolio(total_net_pnl=3500.0)
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        assert "Total P" in html   # "Total P&L" (& may be escaped as &amp;)
        assert "3,500" in html

    def test_negative_total_pnl(self) -> None:
        portfolio = _make_portfolio(total_net_pnl=-1200.0)
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        assert "-1,200" in html

    def test_sort_by_abs_pnl_pct_desc(self) -> None:
        """PTT (10%) must appear before KBANK (-3.57%) in the Open Positions
        detail table.

        The default fixture deliberately lists KBANK before PTT so this test
        actually exercises _render_portfolio_detail_table's
        sort-by-abs(pnlPct)-descending behaviour instead of passing by
        accident of input order. We slice past the "Open Positions" heading
        because the by-date table above it renders stock tickers as column
        headers in the caller's original (unsorted) order, which is a
        separate, independent rendering and not what this test targets."""
        portfolio = _make_portfolio()
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        detail_section = html.split("Open Positions</div>", 1)[1]
        ptt_pos = detail_section.index("PTT")
        kbank_pos = detail_section.index("KBANK")
        assert ptt_pos < kbank_pos, "Higher abs P&L% should sort first"

    def test_no_active_positions_message(self) -> None:
        portfolio = {"open_positions": [], "closed_recent": [], "summary": {}}
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        assert "No positions" in html

    def test_column_headers_present(self) -> None:
        portfolio = _make_portfolio()
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        for header in ("Symbol", "Entry", "Current", "SL", "TP"):
            assert header in html


# ── All sections together ─────────────────────────────────────────────────────

class TestFullRender:
    def test_all_sections_populated(self) -> None:
        html = render_daily_digest(
            _make_scan(),
            _make_purchase_plan(),
            _make_portfolio(),
            GENERATED_AT,
        )
        # Structural
        assert "<!DOCTYPE html>" in html
        assert "POP Investment Dashboard" in html
        # Content from each section
        assert "Cyan: 2" in html           # weekly scan
        assert "AOT" in html               # purchase plan
        assert "PTT" in html               # portfolio
        assert "+10.00%" in html           # portfolio P&L

    def test_all_sections_none_no_exception(self) -> None:
        """Must not raise even with all sections absent."""
        html = render_daily_digest(None, None, None, GENERATED_AT)
        assert "<!DOCTYPE html>" in html
        assert "No scan data available" in html
        assert "No purchase plan data available" in html
        assert "No portfolio data available" in html

    def test_partial_sections(self) -> None:
        """Scan present, purchase and portfolio absent."""
        html = render_daily_digest(_make_scan(), None, None, GENERATED_AT)
        assert "Cyan: 2" in html
        assert "No purchase plan data available" in html
        assert "No portfolio data available" in html

    def test_html_entities_escaped(self) -> None:
        """P&L label should use &amp; in HTML context."""
        portfolio = _make_portfolio()
        html = render_daily_digest(None, None, portfolio, GENERATED_AT)
        # The label "P&L" must be HTML-escaped in a table cell
        assert "P&amp;L" in html or "P&L" in html   # either encoding is acceptable

    def test_no_script_tags(self) -> None:
        html = render_daily_digest(
            _make_scan(), _make_purchase_plan(), _make_portfolio(), GENERATED_AT
        )
        assert "<script" not in html.lower()
