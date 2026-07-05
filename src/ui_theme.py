"""Design system for the Streamlit UI — the ONE place custom styling lives.

`.streamlit/config.toml` `[theme]` sets Streamlit's own chrome (buttons, sidebar,
widgets). This module owns everything on top of that: the ``COLORS`` token dict
(mirroring the config hex values so charts and custom HTML match the theme),
``inject_css()`` — the single ``<style>`` block injected once per page run — and a
handful of small HTML renderers (``chip``, ``card``, ``stat_pill``) so ``app.py``
reads like composition rather than a wall of markup.

Boundary rule (mirrors src/ui_helpers.py's, in reverse): this module is PURE
PRESENTATION. It may import streamlit; it must hold NO business logic — no
grading, counting, thresholds-as-decisions, or data shaping. Those live in
``src/ui_helpers.py``. Banding *values* into colours happens via
``ui_helpers.accuracy_band`` (logic) → ``COLORS[band]`` (paint) here.
"""

from __future__ import annotations

import html as _html

import plotly.graph_objects as go
import streamlit as st

from src import ui_helpers

# --------------------------------------------------------------------------- #
# Colour tokens — mirror .streamlit/config.toml [theme]; the ONLY hex values in
# the app outside that file. `*_soft` are low-alpha tints for chip/callout fills.
# --------------------------------------------------------------------------- #
COLORS: dict[str, str] = {
    "primary": "#4F46E5",       # indigo-600 (matches config primaryColor)
    "primary_soft": "#E5E7FB",
    "success": "#15803D",       # green-700 — passing / strong accuracy
    "success_soft": "#DCFCE7",
    "warning": "#B45309",       # amber-700 — borderline (60-69%)
    "warning_soft": "#FEF3C7",
    "danger": "#B91C1C",        # red-700 — failing / weak accuracy
    "danger_soft": "#FEE2E2",
    "muted": "#64748B",         # slate-500 — secondary text
    "muted_soft": "#E2E8F0",
    "text": "#1E293B",          # dark slate (matches config textColor)
    "surface": "#FFFFFF",       # card background on the near-white canvas
    "border": "#D8DEEC",        # hairline card / divider border
    # Difficulty-chip accents — distinct, low-saturation hues so recall /
    # conceptual / code_reading read apart at a glance (text carries meaning too).
    "recall": "#0369A1",        # sky-700
    "conceptual": "#7C3AED",    # violet-600
    "code_reading": "#0F766E",  # teal-700
}

# Band name -> chart colour, for Plotly gauges/bars. Keyed by the band strings
# ui_helpers.accuracy_band returns, so logic (which band) and paint (which colour)
# stay separated.
BAND_COLORS: dict[str, str] = {
    "success": COLORS["success"],
    "warning": COLORS["warning"],
    "danger": COLORS["danger"],
}


def _css() -> str:
    """The full stylesheet string. All selectors target our own ``qz-`` classes.

    We deliberately style only custom HTML we emit (``qz-*`` class names), not
    Streamlit's internal generated class names, so a Streamlit upgrade can't break
    the look. The few structural tweaks below use documented, stable data-testids.
    """
    c = COLORS
    return f"""
<style>
/* ---- cards ---- */
.qz-card {{
  background: {c['surface']};
  border: 1px solid {c['border']};
  border-radius: 14px;
  padding: 1rem 1.15rem;
  margin-bottom: 0.85rem;
  box-shadow: 0 1px 2px rgba(30,41,59,0.05);
}}
.qz-card__head {{
  display: flex; flex-wrap: wrap; align-items: center; gap: 0.4rem;
  justify-content: space-between; margin-bottom: 0.5rem;
}}
.qz-card__chips {{ display: flex; flex-wrap: wrap; gap: 0.35rem; align-items: center; }}

/* ---- chips (meaning carried by TEXT, colour is reinforcement only) ---- */
.qz-chip {{
  display: inline-block; padding: 0.12rem 0.6rem; border-radius: 999px;
  font-size: 0.76rem; font-weight: 600; line-height: 1.5;
  border: 1px solid transparent; white-space: nowrap;
}}
.qz-chip--success {{ background: {c['success_soft']}; color: {c['success']}; border-color: {c['success']}33; }}
.qz-chip--warning {{ background: {c['warning_soft']}; color: {c['warning']}; border-color: {c['warning']}33; }}
.qz-chip--danger  {{ background: {c['danger_soft']};  color: {c['danger']};  border-color: {c['danger']}33; }}
.qz-chip--muted   {{ background: {c['muted_soft']};   color: {c['muted']};   border-color: {c['muted']}44; }}
.qz-chip--primary {{ background: {c['primary_soft']}; color: {c['primary']}; border-color: {c['primary']}33; }}
.qz-chip--recall       {{ background: {c['recall']}18;       color: {c['recall']};       border-color: {c['recall']}33; }}
.qz-chip--conceptual   {{ background: {c['conceptual']}18;   color: {c['conceptual']};   border-color: {c['conceptual']}33; }}
.qz-chip--code_reading {{ background: {c['code_reading']}18; color: {c['code_reading']}; border-color: {c['code_reading']}33; }}

/* ---- stat pills (Results side column) ---- */
.qz-pill {{
  display: flex; flex-direction: column; gap: 0.1rem;
  background: {c['surface']}; border: 1px solid {c['border']};
  border-radius: 12px; padding: 0.55rem 0.8rem; margin-bottom: 0.55rem;
}}
.qz-pill__label {{ font-size: 0.74rem; color: {c['muted']}; text-transform: uppercase; letter-spacing: 0.03em; }}
.qz-pill__value {{ font-size: 1.25rem; font-weight: 700; color: {c['text']}; }}

/* ---- home hero ---- */
.qz-hero {{
  background: linear-gradient(135deg, {c['primary']} 0%, {c['conceptual']} 100%);
  color: #fff; border-radius: 18px; padding: 1.6rem 1.8rem; margin-bottom: 1rem;
}}
.qz-hero__title {{ font-size: 1.9rem; font-weight: 800; margin: 0 0 0.3rem 0; }}
.qz-hero__sub {{ font-size: 1rem; opacity: 0.92; margin: 0; }}

/* ---- recommendation cards ---- */
.qz-rec {{ display: flex; gap: 0.9rem; align-items: flex-start; }}
.qz-rec__thumb {{ flex: 0 0 auto; }}
.qz-rec__thumb img {{ width: 168px; border-radius: 10px; display: block; }}
.qz-rec__body {{ flex: 1 1 auto; min-width: 0; }}
.qz-rec__title {{ font-weight: 700; font-size: 1rem; }}
.qz-rec__title a {{ color: {c['primary']}; text-decoration: none; }}
.qz-rec__title a:hover {{ text-decoration: underline; }}
.qz-rec__src {{ color: {c['muted']}; font-size: 0.83rem; margin: 0.15rem 0; }}
.qz-rec__why {{ font-style: italic; color: {c['text']}; margin-top: 0.35rem; }}

/* ---- wrong-answer review ---- */
.qz-wrong__q {{ font-weight: 700; margin-bottom: 0.4rem; }}
.qz-strike {{ color: {c['danger']}; text-decoration: line-through; }}
.qz-correct {{ color: {c['success']}; font-weight: 700; }}
.qz-callout {{
  background: {c['muted_soft']}55; border-left: 3px solid {c['muted']};
  border-radius: 6px; padding: 0.45rem 0.7rem; margin-top: 0.5rem;
  color: {c['muted']}; font-size: 0.9rem;
}}

/* ---- timer pill (top-right of the quiz card) ---- */
.qz-timer {{
  display: inline-block; float: right; padding: 0.25rem 0.75rem; border-radius: 999px;
  font-weight: 700; font-variant-numeric: tabular-nums;
  background: {c['primary_soft']}; color: {c['primary']}; border: 1px solid {c['primary']}33;
}}
.qz-timer--warn   {{ background: {c['warning_soft']}; color: {c['warning']}; border-color: {c['warning']}55; }}
.qz-timer--danger {{ background: {c['danger_soft']};  color: {c['danger']};  border-color: {c['danger']}55; }}

/* ---- segmented quiz progress ---- */
.qz-seg {{ display: flex; flex-wrap: wrap; gap: 5px; margin: 0.3rem 0 0.6rem 0; }}
.qz-seg__dot {{ width: 16px; height: 8px; border-radius: 4px; background: {c['muted_soft']}; }}
.qz-seg__dot--done {{ background: {c['success']}; }}
.qz-seg__dot--current {{ background: {c['primary']}; box-shadow: 0 0 0 2px {c['primary']}44; }}

/* ---- progress-page rows ---- */
.qz-row {{ padding: 0.4rem 0.7rem; border-radius: 8px; margin-bottom: 0.3rem; border: 1px solid {c['border']}; }}
.qz-row--done {{ background: {c['success_soft']}66; border-color: {c['success']}33; }}
.qz-row--todo {{ background: {c['muted_soft']}44; color: {c['muted']}; }}

/* ---- history table ---- */
.qz-table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
.qz-table th {{ text-align: left; color: {c['muted']}; font-weight: 600; padding: 0.4rem 0.6rem; border-bottom: 2px solid {c['border']}; }}
.qz-table td {{ padding: 0.4rem 0.6rem; border-bottom: 1px solid {c['border']}; }}
</style>
"""


def inject_css() -> None:
    """Emit the single ``<style>`` block for this page run (call ONCE from main).

    Kept to one ``st.markdown`` per run — never inside a loop or a fragment — so
    there's no layout jank from repeated injection.
    """
    st.markdown(_css(), unsafe_allow_html=True)


def chip(label: str, kind: str = "muted") -> str:
    """Return an inline chip as an HTML string (compose into cards or st.markdown).

    ``kind`` selects the colour class (success/warning/danger/muted/primary, a
    band name, or a difficulty name recall/conceptual/code_reading). The label is
    HTML-escaped and always visible, so meaning never depends on colour alone.
    """
    safe = _html.escape(str(label))
    return f'<span class="qz-chip qz-chip--{kind}">{safe}</span>'


def stat_pill(label: str, value: str) -> str:
    """Return a labelled stat pill (small metric) as an HTML string."""
    return (
        '<div class="qz-pill">'
        f'<span class="qz-pill__label">{_html.escape(str(label))}</span>'
        f'<span class="qz-pill__value">{_html.escape(str(value))}</span>'
        "</div>"
    )


def card(body_html: str, extra_class: str = "") -> str:
    """Wrap pre-built inner HTML in the standard bordered card shell."""
    cls = f"qz-card {extra_class}".strip()
    return f'<div class="{cls}">{body_html}</div>'


def _title_html(title: str, url: str) -> str:
    """A card title — a link when a URL is present, plain bold text otherwise."""
    safe_title = _html.escape(str(title or "Untitled"))
    if url:
        safe_url = _html.escape(str(url), quote=True)
        inner = f'<a href="{safe_url}" target="_blank" rel="noopener">{safe_title}</a>'
    else:
        inner = safe_title
    return f'<div class="qz-rec__title">{inner}</div>'


def video_card(
    title: str, url: str, thumb_url: str | None, channel: str,
    topic_name: str, why: str,
) -> str:
    """Recommendation card for a video: thumbnail (if any) left, details right.

    A missing/None ``thumb_url`` degrades gracefully — the image block is dropped
    and the card renders text-only rather than showing a broken image.
    """
    thumb = ""
    if thumb_url:
        safe_thumb = _html.escape(str(thumb_url), quote=True)
        thumb = (
            '<div class="qz-rec__thumb">'
            f'<img src="{safe_thumb}" alt="" loading="lazy" '
            'onerror="this.parentNode.style.display=\'none\'"></div>'
        )
    src = f'<div class="qz-rec__src">📺 {_html.escape(str(channel))}</div>' if channel else ""
    body = (
        '<div class="qz-rec">'
        f"{thumb}"
        '<div class="qz-rec__body">'
        f"{_title_html(title, url)}"
        f"{src}"
        f"{chip(topic_name, 'primary')}"
        f'<div class="qz-rec__why">{_html.escape(str(why))}</div>'
        "</div></div>"
    )
    return card(body)


def article_card(title: str, url: str, source: str, topic_name: str, why: str) -> str:
    """Recommendation card for an article: no thumbnail; shows the source domain."""
    src = f'<div class="qz-rec__src">🔗 {_html.escape(str(source))}</div>' if source else ""
    body = (
        '<div class="qz-rec">'
        '<div class="qz-rec__body">'
        f"{_title_html(title, url)}"
        f"{src}"
        f"{chip(topic_name, 'primary')}"
        f'<div class="qz-rec__why">{_html.escape(str(why))}</div>'
        "</div></div>"
    )
    return card(body)


def wrong_card(
    question: str, topic_id: str, your_answer: str | None,
    correct_answer: str, explanation: str,
) -> str:
    """Bordered review card: question, struck your-answer, correct answer, note."""
    yours = _html.escape(str(your_answer)) if your_answer else "(unanswered)"
    body = (
        f'<div class="qz-wrong__q">{_html.escape(str(question))}</div>'
        f"{chip(topic_id, 'muted')}"
        f'<div style="margin-top:0.5rem">Your answer: '
        f'<span class="qz-strike">{yours}</span></div>'
        f'<div>Correct answer: <span class="qz-correct">'
        f"{_html.escape(str(correct_answer))}</span></div>"
        f'<div class="qz-callout">{_html.escape(str(explanation))}</div>'
    )
    return card(body)


def render(*html_parts: str) -> None:
    """``st.markdown`` one or more HTML strings as a single unsafe block."""
    st.markdown("".join(html_parts), unsafe_allow_html=True)


def progress_row(topic_id: str, name: str, done: bool) -> str:
    """A Course-progress checklist row — success-tinted when done, muted otherwise."""
    variant = "qz-row--done" if done else "qz-row--todo"
    icon = "✅" if done else "⬜"
    return (
        f'<div class="qz-row {variant}">{icon} <b>{_html.escape(str(topic_id))}</b>'
        f" — {_html.escape(str(name))}</div>"
    )


def history_table(rows: list[dict]) -> str:
    """Render attempt rows as an HTML table with the Result cell as a chip.

    ``rows`` are ``ui_helpers.history_rows`` dicts (Attempt/Date/Score/Result/Gap
    topics). The Result value carries its own PASS/FAIL text inside the chip, so
    the colour never stands alone.
    """
    head = (
        "<tr><th>Attempt</th><th>Date</th><th>Score</th>"
        "<th>Result</th><th>Gap topics</th></tr>"
    )
    body = []
    for r in rows:
        result = r.get("Result", "")
        result_chip = chip(result, "success" if result == "PASS" else "danger")
        body.append(
            "<tr>"
            f'<td>{_html.escape(str(r.get("Attempt", "")))}</td>'
            f'<td>{_html.escape(str(r.get("Date", "")))}</td>'
            f'<td>{_html.escape(str(r.get("Score", "")))}</td>'
            f"<td>{result_chip}</td>"
            f'<td>{_html.escape(str(r.get("Gap topics", "")))}</td>'
            "</tr>"
        )
    return f'<table class="qz-table">{head}{"".join(body)}</table>'


# --------------------------------------------------------------------------- #
# Plotly chart builders — pure figure factories (no Streamlit; app.py renders
# them via st.plotly_chart). Colour comes from ui_helpers.accuracy_band so the
# banding rule stays single-sourced.
# --------------------------------------------------------------------------- #
_PLOT_FONT = {"color": COLORS["text"], "family": "sans-serif"}


def _truncate(text: str, limit: int = 26) -> str:
    """Shorten a label for an axis tick; the full text stays available in hover."""
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def score_gauge(score: float, pass_threshold: float = ui_helpers.PASS_THRESHOLD) -> go.Figure:
    """Donut-style gauge: score % in the centre, ring coloured by accuracy band."""
    pct = round(float(score) * 100)
    band = ui_helpers.accuracy_band(float(score))
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=pct,
            number={"suffix": "%", "font": {"size": 40, "color": COLORS["text"]}},
            gauge={
                "axis": {"range": [0, 100], "tickwidth": 1, "tickcolor": COLORS["muted"]},
                "bar": {"color": BAND_COLORS[band], "thickness": 0.32},
                "bgcolor": COLORS["muted_soft"],
                "borderwidth": 0,
                "threshold": {
                    "line": {"color": COLORS["primary"], "width": 3},
                    "thickness": 0.85,
                    "value": round(pass_threshold * 100),
                },
            },
        )
    )
    fig.update_layout(
        height=230,
        margin={"t": 20, "b": 10, "l": 20, "r": 20},
        paper_bgcolor="rgba(0,0,0,0)",
        font=_PLOT_FONT,
    )
    return fig


def per_topic_bars(
    rows: list[dict],
    pass_threshold: float = ui_helpers.PASS_THRESHOLD,
    gap_threshold: float = ui_helpers.GAP_THRESHOLD,
) -> go.Figure:
    """Horizontal per-topic accuracy bars, band-coloured, with threshold guides.

    ``rows`` are ``ui_helpers.per_topic_rows`` dicts. Bars read top-to-bottom in
    the given order; a dashed line marks the 70% pass mark and a subtle dotted one
    the 60% gap mark. Tick labels are truncated with the full name in the hover.
    """
    ordered = list(reversed(rows))  # Plotly stacks the first category at the bottom
    names = [_truncate(r["name"]) for r in ordered]
    full = [r["name"] for r in ordered]
    pcts = [round(r["accuracy"] * 100) for r in ordered]
    colors = [BAND_COLORS[ui_helpers.accuracy_band(r["accuracy"])] for r in ordered]

    fig = go.Figure(
        go.Bar(
            x=pcts,
            y=names,
            orientation="h",
            marker_color=colors,
            text=[f"{p}%" for p in pcts],
            textposition="outside",
            customdata=full,
            hovertemplate="%{customdata}: %{x}%<extra></extra>",
        )
    )
    fig.add_vline(
        x=round(pass_threshold * 100), line_dash="dash",
        line_color=COLORS["primary"], line_width=2,
    )
    fig.add_vline(
        x=round(gap_threshold * 100), line_dash="dot",
        line_color=COLORS["muted"], line_width=1,
    )
    fig.update_layout(
        height=max(180, 42 * len(rows) + 60),
        margin={"t": 10, "b": 10, "l": 10, "r": 30},
        xaxis={"range": [0, 108], "ticksuffix": "%", "showgrid": False},
        yaxis={"automargin": True},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=_PLOT_FONT,
        showlegend=False,
    )
    return fig


def history_trend(scores: list[float], pass_threshold: float = ui_helpers.PASS_THRESHOLD) -> go.Figure:
    """Score-over-attempts line with a dashed 70% pass reference line."""
    pcts = [round(s * 100) for s in scores]
    attempts = list(range(1, len(pcts) + 1))
    fig = go.Figure(
        go.Scatter(
            x=attempts, y=pcts, mode="lines+markers",
            line={"color": COLORS["primary"], "width": 3},
            marker={"size": 9, "color": COLORS["primary"]},
            hovertemplate="Attempt %{x}: %{y}%<extra></extra>",
        )
    )
    fig.add_hline(
        y=round(pass_threshold * 100), line_dash="dash",
        line_color=COLORS["success"], line_width=2,
        annotation_text="pass 70%", annotation_position="top left",
    )
    fig.update_layout(
        height=280,
        margin={"t": 20, "b": 10, "l": 10, "r": 10},
        xaxis={"title": "Attempt", "dtick": 1, "showgrid": False},
        yaxis={"title": "Score", "range": [0, 105], "ticksuffix": "%"},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=_PLOT_FONT,
        showlegend=False,
    )
    return fig
