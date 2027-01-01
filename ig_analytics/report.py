"""Write videos.json / videos.csv / report.html from the collected rows.

Metric columns are computed from whatever the API actually returned, so newly
discovered metrics show up automatically.
"""
import csv
import html
import json
from pathlib import Path

_META = [
    "id", "timestamp", "media_type", "media_product_type", "permalink",
    "shortcode", "username", "is_shared_to_feed", "is_comment_enabled",
    "caption", "hook_text",
]
_TAIL = [
    "hook_status", "hook_frame_path",
    "transcript_status", "transcript_chars", "transcript_path", "video_path", "video_hd_path",
]

# Preferred left-to-right order for known metrics; anything else is appended A-Z.
_PREFERRED = [
    "views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
    "ig_reels_avg_watch_time_ms", "ig_reels_video_view_total_time_ms", "reels_skip_rate",
    "navigation", "clips_replays_count", "ig_reels_aggregated_all_plays_count",
    "profile_visits", "follows",
    "profile_activity_total", "profile_activity_bio_link_clicked",
    "profile_activity_call", "profile_activity_direction", "profile_activity_text",
    "profile_activity_email", "profile_activity_other",
]

_LABELS = {
    "views": "Views",
    "reach": "Reach",
    "likes": "Likes",
    "comments": "Comments",
    "shares": "Shares",
    "saved": "Saves",
    "total_interactions": "Interactions",
    "ig_reels_avg_watch_time_ms": "Avg watch (s)",
    "ig_reels_video_view_total_time_ms": "Total watch (s)",
    "reels_skip_rate": "Skip rate",
    "navigation": "Navigation",
    "clips_replays_count": "Replays",
    "ig_reels_aggregated_all_plays_count": "All plays",
    "profile_visits": "Profile visits",
    "follows": "Follows",
    "profile_activity_total": "Profile actions",
    "profile_activity_bio_link_clicked": "Bio link taps",
    "profile_activity_call": "Call taps",
    "profile_activity_direction": "Directions taps",
    "profile_activity_text": "Text taps",
    "profile_activity_email": "Email taps",
    "profile_activity_other": "Other actions",
}


def _metric_columns(rows: list[dict]) -> list[str]:
    keys: set[str] = set()
    for r in rows:
        keys.update(k for k in r if k not in _META and k not in _TAIL)
    ordered = [k for k in _PREFERRED if k in keys]
    extra = sorted(k for k in keys if k not in _PREFERRED)
    return ordered + extra


def _label(col: str) -> str:
    if col in _LABELS:
        return _LABELS[col]
    return col.replace("_ms", " (s)").replace("ig_reels_", "").replace("_", " ").capitalize()


def write_json(rows: list[dict], out: str | Path) -> None:
    Path(out).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(rows: list[dict], out: str | Path) -> None:
    fieldnames = _META + _metric_columns(rows) + _TAIL
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore", restval="")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _n(x) -> str:
    try:
        return f"{float(x):,.0f}"
    except (TypeError, ValueError):
        return "—"


def _secs(ms) -> str:
    try:
        return f"{float(ms) / 1000:.1f}"
    except (TypeError, ValueError):
        return "—"


def write_html(rows: list[dict], out: str | Path) -> None:
    esc = lambda x: html.escape("" if x is None else str(x))  # noqa: E731
    metric_cols = _metric_columns(rows)

    total_views = sum(float(r["views"]) for r in rows if r.get("views"))
    total_reach = sum(float(r["reach"]) for r in rows if r.get("reach"))
    awts = [float(r["ig_reels_avg_watch_time_ms"]) for r in rows if r.get("ig_reels_avg_watch_time_ms")]
    avg_awt = (sum(awts) / len(awts) / 1000) if awts else 0.0
    total_follows = sum(float(r["follows"]) for r in rows if r.get("follows"))

    head = """<!doctype html><html><head><meta charset="utf-8">
<title>Instagram video report</title>
<style>
:root{color-scheme:light dark}
body{font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;margin:24px;max-width:1800px}
h1{font-size:20px;margin:0 0 4px}
.sub{opacity:.6;margin:0 0 16px}
.tiles{display:flex;gap:14px;flex-wrap:wrap;margin:16px 0}
.tile{border:1px solid #8883;border-radius:10px;padding:10px 16px;min-width:120px}
.tile b{display:block;font-size:21px;font-variant-numeric:tabular-nums}
.tile span{opacity:.6;font-size:12px}
.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid #8883;padding:6px 9px;text-align:left;vertical-align:top}
th{cursor:pointer;position:sticky;top:0;background:Canvas;white-space:nowrap}
th[data-num]{text-align:right}
td.num{text-align:right;font-variant-numeric:tabular-nums}
img{width:74px;height:auto;border-radius:6px;display:block}
.cap{min-width:240px;max-width:320px;white-space:pre-wrap;opacity:.75}
.hook{max-width:230px}
.hook img{width:110px;margin-bottom:4px}
.hook span{font-weight:600}
.tr{max-width:320px;white-space:pre-wrap;opacity:.65;font-size:12px}
a{color:inherit}
</style></head><body>
"""

    tiles = [
        f'<div class="tile"><b>{len(rows)}</b><span>videos</span></div>',
        f'<div class="tile"><b>{total_views:,.0f}</b><span>total views</span></div>',
        f'<div class="tile"><b>{total_reach:,.0f}</b><span>total accounts reached</span></div>',
        f'<div class="tile"><b>{avg_awt:,.1f}s</b><span>avg watch time (reels)</span></div>',
    ]
    if total_follows:
        tiles.append(f'<div class="tile"><b>{total_follows:,.0f}</b><span>follows from videos</span></div>')

    header = (
        "<h1>Instagram video report</h1>"
        f'<p class="sub">{len(rows)} videos &middot; {len(metric_cols)} metrics &middot; '
        "sorted by views &middot; click a header to re-sort</p>"
        '<div class="tiles">' + "".join(tiles) + "</div>"
    )

    thead = (
        "<tr><th>#</th><th>Thumb</th><th>Date</th><th>Type</th><th>Caption</th><th>Hook (frame text)</th>"
        + "".join(f'<th data-num="1">{esc(_label(c))}</th>' for c in metric_cols)
        + "<th>Transcript</th></tr>"
    )

    body_rows = []
    ordered = sorted(rows, key=lambda r: (r.get("views") or 0), reverse=True)
    for i, r in enumerate(ordered, 1):
        rid = esc(r["id"])
        link = esc(r.get("permalink") or "#")
        thumb = (
            f'<img loading="lazy" src="../thumbs/{rid}.jpg" '
            f"onerror=\"this.style.visibility='hidden'\">"
        )
        tr_text = ""
        if r.get("transcript_path"):
            try:
                tr_text = Path(r["transcript_path"]).read_text(encoding="utf-8")[:600]
            except OSError:
                pass
        hook_img = (
            f'<img loading="lazy" src="../frames/{rid}.jpg" '
            f"onerror=\"this.style.display='none'\">"
            if r.get("hook_frame_path") else ""
        )
        hook_cell = (
            f'<td class="hook">{hook_img}<span>{esc(r.get("hook_text") or "")}</span></td>'
        )
        cells = [
            f"<td>{i}</td>",
            f'<td><a href="{link}" target="_blank" rel="noreferrer">{thumb}</a></td>',
            f"<td>{esc((r.get('timestamp') or '')[:10])}</td>",
            f"<td>{esc(r.get('media_product_type'))}</td>",
            f'<td class="cap">{esc(r.get("caption"))}</td>',
            hook_cell,
        ]
        for col in metric_cols:
            raw = r.get(col)
            if col.endswith("_ms"):
                disp = _secs(raw)
            elif col.endswith("_rate"):
                disp = f"{float(raw):.1f}%" if raw is not None else "—"
            else:
                disp = _n(raw)
            sort_val = raw if raw is not None else ""
            cells.append(f'<td class="num" data-v="{esc(sort_val)}">{disp}</td>')
        cells.append(f'<td class="tr">{esc(tr_text)}</td>')
        body_rows.append("<tr>" + "".join(cells) + "</tr>")

    script = """<script>
document.querySelectorAll('th').forEach(function(th){
  th.addEventListener('click', function(){
    var table = th.closest('table'), tb = table.tBodies[0];
    var col = Array.prototype.indexOf.call(th.parentNode.children, th);
    var num = th.hasAttribute('data-num');
    var dir = th._dir = -(th._dir || -1);
    Array.prototype.slice.call(tb.rows).sort(function(a,b){
      var x = a.cells[col].dataset.v != null ? a.cells[col].dataset.v : a.cells[col].innerText;
      var y = b.cells[col].dataset.v != null ? b.cells[col].dataset.v : b.cells[col].innerText;
      if (num){ x = parseFloat(x)||0; y = parseFloat(y)||0; return (x-y)*dir; }
      return String(x).localeCompare(String(y))*dir;
    }).forEach(function(row){ tb.appendChild(row); });
  });
});
</script>"""

    Path(out).write_text(
        head + header + '<div class="wrap"><table><thead>' + thead
        + "</thead><tbody>" + "".join(body_rows) + "</tbody></table></div>" + script
        + "</body></html>",
        encoding="utf-8",
    )
