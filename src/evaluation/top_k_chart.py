"""Render a top_k sweep result as a self-contained HTML page with an SVG recall chart."""

import html

_WIDTH, _HEIGHT = 720, 380
_LEFT, _RIGHT, _TOP, _BOTTOM = 56, 150, 24, 48
_LABEL_GAP = 14
_SERIES_SLOTS = 4

_STYLE = """
.viz-root { color-scheme: light; --surface-1:#ffffff; --text-primary:#191919;
  --text-secondary:#666666; --grid:#e6e6e6; --series-1:#257de0; --series-2:#f47230;
  --series-3:#00b894; --series-4:#f2a600; font:14px system-ui,sans-serif;
  background:var(--surface-1); color:var(--text-primary); padding:16px; max-width:760px; }
@media (prefers-color-scheme: dark) { :root:where(:not([data-theme="light"])) .viz-root {
  color-scheme: dark; --surface-1:#191919; --text-primary:#efefef; --text-secondary:#9c9c9c;
  --grid:#333333; --series-1:#338ced; --series-2:#e76624; --series-3:#00a888;
  --series-4:#d28e05; } }
body { margin:0; background:var(--surface-1); }
.axis text, .note { fill:var(--text-secondary); color:var(--text-secondary); font-size:12px; }
.grid line { stroke:var(--grid); stroke-width:1; }
.series path { fill:none; stroke-width:2; }
.series circle { stroke:var(--surface-1); stroke-width:2; }
.end-label { fill:var(--text-primary); font-size:12px; }
.legend { display:flex; gap:16px; margin:8px 0; font-size:12px; }
.legend span::before { content:""; display:inline-block; width:16px; height:0;
  border-top:2px solid var(--swatch); margin-right:6px; vertical-align:middle; }
.legend span.dashed::before { border-top-style:dashed; }
#tip { position:fixed; pointer-events:none; background:var(--surface-1); color:var(--text-primary);
  border:1px solid var(--grid); border-radius:6px; padding:6px 8px; font-size:12px; display:none; }
table { border-collapse:collapse; font-size:12px; margin-top:12px; }
td, th { padding:4px 10px; text-align:right; border-bottom:1px solid var(--grid); }
th:first-child, td:first-child { text-align:left; }
"""

_SCRIPT = """
const tip = document.getElementById('tip');
document.querySelectorAll('[data-tip]').forEach(el => {
  el.addEventListener('mousemove', e => { tip.textContent = el.dataset.tip;
    tip.style.display = 'block'; tip.style.left = (e.clientX + 12) + 'px';
    tip.style.top = (e.clientY + 12) + 'px'; });
  el.addEventListener('mouseleave', () => { tip.style.display = 'none'; });
});
"""


def _x_position(k: int, k_min: int, k_max: int) -> float:
    span = max(k_max - k_min, 1)
    return _LEFT + (k - k_min) / span * (_WIDTH - _LEFT - _RIGHT)


def _y_position(value: float) -> float:
    return _TOP + (1 - value) * (_HEIGHT - _TOP - _BOTTOM)


def _spread_labels(positions: list[float]) -> list[float]:
    """Push end labels apart vertically so they never overlap."""
    order = sorted(range(len(positions)), key=lambda i: positions[i])
    spread = list(positions)
    for previous, current in zip(order, order[1:]):
        spread[current] = max(spread[current], spread[previous] + _LABEL_GAP)
    return spread


def _axes_svg(k_values: list[int]) -> str:
    k_min, k_max = k_values[0], k_values[-1]
    parts = ['<g class="grid axis">']
    for tick in [0, 0.25, 0.5, 0.75, 1.0]:
        y = _y_position(tick)
        parts.append(f'<line x1="{_LEFT}" x2="{_WIDTH - _RIGHT}" y1="{y}" y2="{y}"/>')
        parts.append(f'<text x="{_LEFT - 8}" y="{y + 4}" text-anchor="end">{tick:.0%}</text>')
    for k in k_values:
        x = _x_position(k, k_min, k_max)
        parts.append(f'<text x="{x}" y="{_HEIGHT - _BOTTOM + 18}" text-anchor="middle">{k}</text>')
    parts.append(
        f'<text x="{(_LEFT + _WIDTH - _RIGHT) / 2}" y="{_HEIGHT - 8}" '
        'text-anchor="middle">top_k</text></g>'
    )
    return "".join(parts)


def _series_svg(result: dict) -> str:
    k_values = result["k_values"]
    k_min, k_max = k_values[0], k_values[-1]
    labels = list(result["variants"])[:_SERIES_SLOTS]
    parts = []
    end_ys = []
    for slot, label in enumerate(labels, start=1):
        variant = result["variants"][label]
        dash = ' stroke-dasharray="6 4"' if variant["rerank"] else ""
        coords = [
            (_x_position(p["k"], k_min, k_max), _y_position(p["recall"]), p)
            for p in variant["points"]
        ]
        path = " ".join(
            f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y, _) in enumerate(coords)
        )
        parts.append(
            f'<g class="series" style="stroke:var(--series-{slot});fill:var(--series-{slot})">'
        )
        parts.append(f'<path d="{path}" style="stroke:var(--series-{slot})"{dash}/>')
        for x, y, point in coords:
            tip = (
                f"{label} at k={point['k']}: recall {point['recall']:.1%}, "
                f"first-hit score {point['context_precision']:.2f}, "
                f"precision {point['precision']:.1%}"
            )
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" data-tip="{html.escape(tip)}"/>')
        parts.append("</g>")
        end_ys.append(coords[-1][1])

    for label, y in zip(labels, _spread_labels(end_ys)):
        parts.append(
            f'<text class="end-label" x="{_WIDTH - _RIGHT + 10}" y="{y + 4:.1f}">'
            f"{html.escape(label)}</text>"
        )
    return "".join(parts)


def _legend_html(result: dict) -> str:
    items = []
    for slot, (label, variant) in enumerate(list(result["variants"].items())[:_SERIES_SLOTS], 1):
        css_class = ' class="dashed"' if variant["rerank"] else ""
        items.append(
            f'<span{css_class} style="--swatch:var(--series-{slot})">{html.escape(label)}</span>'
        )
    return f'<div class="legend">{"".join(items)}</div>'


def _table_html(result: dict) -> str:
    rows = [
        "<tr><th>variant</th><th>k</th><th>recall</th><th>first-hit score</th>"
        "<th>precision</th><th>failed</th><th>rerank fell back</th></tr>"
    ]
    for label, variant in result["variants"].items():
        for point in variant["points"]:
            rows.append(
                f"<tr><td>{html.escape(label)}</td><td>{point['k']}</td>"
                f"<td>{point['recall']:.1%}</td><td>{point['context_precision']:.2f}</td>"
                f"<td>{point['precision']:.1%}</td><td>{point['failed_questions']}</td>"
                f"<td>{point.get('rerank_fallbacks', 0)}</td></tr>"
            )
    return f"<table>{''.join(rows)}</table>"


def _suggestions_html(result: dict) -> str:
    items = [
        f"<li>{html.escape(label)}: k = {variant['suggested_k']}</li>"
        for label, variant in result["variants"].items()
    ]
    return f"<p>Suggested top_k (smallest k near the best recall):</p><ul>{''.join(items)}</ul>"


def render_sweep_html(result: dict, title: str, notes: list[str]) -> str:
    """Build the full HTML page for a sweep result.

    Args:
        result: Output of ``sweep_top_k`` plus optional metadata.
        title: Page heading.
        notes: Plain-text caveats shown under the chart.

    Returns:
        A complete HTML document as a string. Only the first four variants are drawn;
        all variants appear in the table.
    """
    notes_html = "".join(f'<p class="note">{html.escape(note)}</p>' for note in notes)
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title><style>{_STYLE}</style></head>"
        f'<body><div class="viz-root"><h2>{html.escape(title)}</h2>{_legend_html(result)}'
        f'<svg viewBox="0 0 {_WIDTH} {_HEIGHT}" width="100%" role="img" '
        f'aria-label="Recall by top_k for each search variant">'
        f"{_axes_svg(result['k_values'])}{_series_svg(result)}</svg>"
        f"{notes_html}{_suggestions_html(result)}{_table_html(result)}</div>"
        f'<div id="tip"></div><script>{_SCRIPT}</script></body></html>'
    )
