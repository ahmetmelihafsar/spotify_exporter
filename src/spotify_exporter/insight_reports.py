"""Dependency-free local HTML rendering for archive insights."""

from html import escape
from typing import Any, cast


def render_dashboard(summary: dict[str, Any], comparison: dict[str, Any]) -> str:
    """Render a dependency-free local HTML dashboard."""
    listening = cast(dict[str, Any], summary["listening"])
    dataset_counts = cast(dict[str, int], summary["dataset_counts"])
    comparisons = cast(dict[str, dict[str, Any]], comparison["datasets"])
    count_cards = "".join(
        f"<div class='card'><strong>{count:,}</strong><span>{escape(name)}</span></div>"
        for name, count in dataset_counts.items()
    )
    top_artists = _render_ranked_list(cast(list[dict[str, Any]], listening["top_artists"]))
    top_tracks = _render_ranked_list(cast(list[dict[str, Any]], listening["top_tracks"]))
    change_rows = "".join(
        "<tr>"
        f"<td>{escape(dataset)}</td>"
        f"<td>{details['added_count']}</td>"
        f"<td>{details['removed_count']}</td>"
        f"<td>{details['updated_count']}</td>"
        "</tr>"
        for dataset, details in comparisons.items()
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Spotify Exporter Insights</title>
  <style>
    :root {{ color-scheme: dark; font-family: system-ui, sans-serif; }}
    body {{ max-width: 1100px; margin: 0 auto; padding: 2rem; background: #0b0f0d;
      color: #f4f7f5; }}
    h1, h2 {{ color: #1ed760; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 1rem; }}
    .card, section {{ background: #151b18; border: 1px solid #29332e; border-radius: 12px;
      padding: 1rem; margin-bottom: 1rem; }}
    .card strong {{ display: block; font-size: 1.8rem; }}
    .card span, small {{ color: #aebbb4; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ padding: .6rem; text-align: left; border-bottom: 1px solid #29332e; }}
    ol {{ line-height: 1.8; }}
  </style>
</head>
<body>
  <h1>Spotify Exporter Insights</h1>
  <small>Generated {escape(str(summary["generated_at"]))}; all analysis is local.</small>
  <h2>Archive</h2><div class="grid">{count_cards}</div>
  <section><h2>Listening</h2>
    <div class="grid">
      <div class="card"><strong>{listening["total_plays"]:,}</strong><span>plays</span></div>
      <div class="card"><strong>{listening["unique_tracks"]:,}</strong><span>unique tracks</span></div>
      <div class="card"><strong>{listening["estimated_listening_hours"]}</strong><span>estimated hours</span></div>
      <div class="card"><strong>{float(listening["repeat_ratio"]):.0%}</strong><span>repeat ratio</span></div>
    </div>
  </section>
  <div class="grid">
    <section><h2>Top artists</h2>{top_artists}</section>
    <section><h2>Top tracks</h2>{top_tracks}</section>
  </div>
  <section><h2>Changes in this run</h2>
    <table><thead><tr><th>Dataset</th><th>Added</th><th>Removed</th><th>Updated</th></tr></thead>
    <tbody>{change_rows}</tbody></table>
  </section>
</body>
</html>
"""


def _render_ranked_list(items: list[dict[str, Any]]) -> str:
    """Render one compact ordered list."""
    if not items:
        return "<p>No listening history archived yet.</p>"
    rows = "".join(
        f"<li>{escape(str(item['name']))} <small>({item['plays']} plays)</small></li>"
        for item in items
    )
    return f"<ol>{rows}</ol>"
