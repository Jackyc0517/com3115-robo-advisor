"""Overview panels for a completed historical ETF universe experiment."""
from html import escape
from math import isclose

import altair as alt
import streamlit as st


def render_comparison_metrics(snapshot):
    ticker = snapshot["candidate"]["ticker"]
    original = snapshot["baseline"]["metrics"]
    expanded = snapshot["expanded"]["metrics"]
    left, middle, right = st.columns(3)
    left.metric("Original total return", f"{original['total_return_pct']:.2f}%")
    middle.metric(f"Return with {ticker}", f"{expanded['total_return_pct']:.2f}%")
    right.metric(f"Max drawdown with {ticker}", f"{expanded['max_drawdown_pct']:.2f}%",
                 help=f"The original portfolio's largest peak-to-trough loss was {original['max_drawdown_pct']:.2f}%.")
    change = snapshot["delta"]["metrics"]
    def points(value):
        return "0.00 pp" if round(value, 2) == 0 else f"{value:+.2f} pp"

    middle.caption(f"{points(change['total_return_pct'])} vs. original")
    right.caption(f"Original {original['max_drawdown_pct']:.2f}% · {points(change['max_drawdown_pct'])}")


def _change(delta, positive, negative):
    size = abs(delta)
    if size < 1e-8:
        return "was unchanged"
    distance = "less than 0.01" if size < 0.01 else f"{size:.2f}"
    return f"{positive if delta > 0 else negative} by {distance} percentage points"


def _comparison_reading(snapshot):
    ticker = snapshot["candidate"]["ticker"]
    change = snapshot["delta"]["metrics"]
    gain = _change(change["total_return_pct"], "rose", "fell")
    loss = _change(change["max_drawdown_pct"], "deepened", "narrowed")
    reading = f"With {ticker} available, total return {gain} and the largest peak-to-trough loss {loss}."
    if snapshot["expanded"]["weights_pct"][ticker] < 1e-8:
        equal = snapshot["expanded"]["equal_weights_pct"][ticker]
        reading += f" The model allocated zero to {ticker}. The five-asset equal-weight benchmark started at {equal:g}% in it."
    return reading


def _performance_chart(ticker, curves, benchmarks):
    names = {"baseline": "Original", "expanded": f"With {ticker}"}
    palette = ["#89663F", "#1F604C"]
    patterns = [[1, 0], [1, 0]]
    widths = [4.1, 2.5]
    if benchmarks:
        names.update(baseline_equal_weight="Original equal weight", expanded_equal_weight=f"{ticker} set equal weight")
        palette.extend(["#A4754A", "#4D8276"])
        patterns.extend([[7, 4], [3, 3]])
        widths.extend([2.2, 2.2])
    series = list(names.values())
    frame = curves[list(names)].rename(columns=names).rename_axis("Date").reset_index()
    tooltip = [alt.Tooltip("Date:T", format="%d %b %Y")]
    tooltip.extend(alt.Tooltip(field=label, type="quantitative", title=label, format="$,.2f") for label in series)
    return (alt.Chart(frame).transform_fold(series, as_=["Portfolio", "Value"])
            .mark_line(clip=True)
            .encode(
                x=alt.X("Date:T", title=None, scale=alt.Scale(nice=False),
                        axis=alt.Axis(format="%b %y", grid=False, labelOverlap="greedy", labelSeparation=12,
                                      tickCount=alt.ExprRef(expr="width < 420 ? {interval: 'month', step: 6} : {interval: 'month', step: 3}"))),
                y=alt.Y("Value:Q", title=None, scale=alt.Scale(zero=False),
                        axis=alt.Axis(format="$,.0f", tickCount=5)),
                color=alt.Color("Portfolio:N", scale=alt.Scale(domain=series, range=palette),
                                legend=alt.Legend(title=None, orient="bottom", columns=2, labelLimit=155)),
                strokeDash=alt.StrokeDash("Portfolio:N", scale=alt.Scale(domain=series, range=patterns),
                                          legend=alt.Legend(title=None, orient="bottom", columns=2, labelLimit=155)),
                size=alt.Size("Portfolio:N", scale=alt.Scale(domain=series, range=widths), legend=None),
                tooltip=tooltip,
            ).properties(height=235))


def render_comparison_performance(snapshot, curves, chart_theme):
    period = snapshot["period"]
    st.subheader("Portfolio performance")
    st.caption(f"{period['test_start']} to {period['test_end']} · Daily portfolio value in USD")
    benchmarks = st.checkbox("Show equal-weight benchmarks", value=False, key="comparison_benchmarks")
    chart = _performance_chart(snapshot["candidate"]["ticker"], curves, benchmarks)
    st.altair_chart(chart_theme(chart), theme=None, width="stretch")
    st.caption(_comparison_reading(snapshot))


def render_comparison_holdings(snapshot):
    ticker = snapshot["candidate"]["ticker"]
    original, expanded = snapshot["baseline"], snapshot["expanded"]
    capital = f"{snapshot['execution']['initial_value']:,.2f}".removesuffix(".00")
    st.subheader("Opening holdings")
    st.html(f'<div class="allocation-capital"><span>USD {capital} starting capital</span>'
            '<button type="button" data-open-study-tool="assumptions">Edit capital</button></div>')
    rows = []
    for symbol in expanded["tickers"]:
        cells = []
        for portfolio in (original, expanded):
            weight = portfolio["weights_pct"].get(symbol, 0)
            amount = portfolio["opening_holdings_usd"].get(symbol, 0)
            percentage = "&lt;0.1%" if 1e-8 < weight < 0.05 else f"{weight:.1f}%"
            cells.append(f'<td><span class="holding-values"><strong class="holding-weight">{percentage}</strong>'
                         f'<small class="holding-cash">${amount:,.2f}</small></span></td>')
        rows.append(f'<tr><th scope="row">{escape(symbol)}</th>{"".join(cells)}</tr>')
    st.html('<style>.comp-holdings{width:100%;border-collapse:collapse;color:var(--ink);'
            'font: .85rem/1.35 var(--body);font-variant-numeric:tabular-nums}'
            '.comp-holdings :is(th,td){border:0;border-bottom:1px solid var(--line);padding:.38rem .2rem;text-align:right}'
            '.comp-holdings th:first-child{text-align:left}.comp-holdings thead th{color:var(--muted);'
            'font-size:.78rem}.comp-holdings .holding-values{min-width:0}</style>'
            '<table class="comp-holdings" aria-label="Opening weights and dollar amounts after entry fees">'
            f'<thead><tr><th scope="col">ETF</th><th scope="col">Original</th><th scope="col">With {escape(ticker)}</th></tr></thead>'
            '<tbody>' + "".join(rows) + '</tbody></table>')
    original_nav, expanded_nav = original["opening_value_usd"], expanded["opening_value_usd"]
    if isclose(original_nav, expanded_nav, rel_tol=0, abs_tol=0.00001):
        st.caption(f"After entry fees, each portfolio invested ${original_nav:,.2f} at the first close.")
    else:
        st.caption(f"After entry fees, the original invested ${original_nav:,.2f} "
                   f"and the portfolio with {ticker} invested ${expanded_nav:,.2f}.")
