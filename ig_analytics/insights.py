"""Per-media insight fetching for videos / reels.

Instagram's media-insight metric names change often (``plays`` -> ``views``,
metrics added/removed per API version) and differ by ``media_product_type``.
Rather than hard-code a list, we *discover* the maximal set the account accepts:
request a broad candidate list against the first media of each product type,
and whittle it down using the API's own error messages (which name the bad
``metric[N]``). The result is cached per product type for the rest of the run.

Everything the API returns is attributed to the video. Watch-time metrics stay
in milliseconds here; the CLI renames them with an ``_ms`` suffix.
"""
import re

from .graph import GraphError

# Superset of every media-insight metric that has existed for videos/reels across
# recent API versions. Unsupported ones are dropped during discovery.
PRIMARY_CANDIDATES = [
    "reach",
    "views",
    "plays",                                   # pre-v22 reels
    "video_views",                             # pre-v22 feed video
    "likes",
    "comments",
    "shares",
    "saved",
    "total_interactions",
    "ig_reels_avg_watch_time",                 # reels, ms
    "ig_reels_video_view_total_time",          # reels, ms
    "reels_skip_rate",                         # reels, percentage of viewers who skipped
    "navigation",                              # feed video: swipe-away / forward / back actions
    "clips_replays_count",                     # legacy reels
    "ig_reels_aggregated_all_plays_count",     # legacy reels
    "profile_visits",                          # some accounts/versions expose at media level
    "follows",                                 # ditto - usually account-only, kept in case
]

# Requested separately because it needs a breakdown parameter and returns a
# different response shape.
BREAKDOWN_METRIC = "profile_activity"

# Fallback when discovery itself can't run (e.g. first media has insights disabled).
SAFE = ["reach", "likes", "comments", "shares", "saved", "total_interactions"]

_supported: dict[str, tuple[list[str], bool]] = {}   # product_type -> (metrics, use_total_value)
_no_breakdown: set[str] = set()                       # product_types where profile_activity 400s


def _looks_like_metric_error(msg: str) -> bool:
    m = msg.lower()
    return any(
        h in m
        for h in (
            "must be one of",
            "metric[",
            "invalid metric",
            "invalid parameter",
            "does not support",
            "not supported for",
            "incompatible",
            "no data available for the metric",
        )
    )


def _raw_insights(client, media_id: str, metrics: list[str], total_value: bool) -> dict:
    params = {"metric": ",".join(metrics)}
    if total_value:
        params["metric_type"] = "total_value"
    return client.get(f"{media_id}/insights", **params)


def _discover(client, media_id: str, _product_type: str) -> tuple[list[str], bool]:
    """Return (working_metric_list, use_total_value). Raises GraphError on a
    non-metric problem so the caller can fall back without caching."""
    for total_value in (False, True):
        metrics = list(PRIMARY_CANDIDATES)
        for _ in range(40):
            if not metrics:
                break
            try:
                _raw_insights(client, media_id, metrics, total_value)
                return metrics, total_value
            except GraphError as e:
                msg = str(e)
                if not _looks_like_metric_error(msg):
                    raise
                bad = sorted({int(i) for i in re.findall(r"metric\[(\d+)\]", msg)}, reverse=True)
                if bad:
                    for i in bad:
                        if 0 <= i < len(metrics):
                            metrics.pop(i)
                else:
                    metrics.pop()          # error didn't say which - drop the last, retry
    return SAFE, False


def _extract(row: dict):
    vals = row.get("values")
    if vals:
        return vals[0].get("value")
    tv = row.get("total_value")
    if isinstance(tv, dict):
        return tv.get("value")
    return None


def _parse_primary(data: dict) -> dict:
    raw = {row["name"]: _extract(row) for row in data.get("data", [])}
    views = raw.get("views")
    if views is None:
        views = raw.get("plays")
    if views is None:
        views = raw.get("video_views")
    if views is not None:
        raw["views"] = views
    raw.pop("plays", None)
    raw.pop("video_views", None)
    return {k: v for k, v in raw.items() if v is not None}


def _parse_profile_activity(data: dict) -> dict:
    out: dict = {}
    for row in data.get("data", []):
        if row.get("name") != BREAKDOWN_METRIC:
            continue
        tv = row.get("total_value") or {}
        if "value" in tv and tv["value"] is not None:
            out["profile_activity_total"] = tv["value"]
        for bd in tv.get("breakdowns", []):
            for res in bd.get("results", []):
                dim = "_".join(str(x) for x in res.get("dimension_values", [])) or "unknown"
                out[f"profile_activity_{dim}"] = res.get("value")
        for v in row.get("values", []) or []:
            val = v.get("value")
            if isinstance(val, dict):
                for k, n in val.items():
                    out[f"profile_activity_{k}"] = n
    return out


def fetch_insights(client, media: dict) -> dict:
    """{metric_name: value} for one media item, with every metric the API exposes."""
    pt = (media.get("media_product_type") or media.get("media_type") or "UNKNOWN").upper()
    mid = media["id"]

    if pt not in _supported:
        try:
            _supported[pt] = _discover(client, mid, pt)
        except GraphError:
            # discovery blocked by a non-metric issue on this item; use SAFE now,
            # try discovery again on the next item of this type.
            try:
                return _parse_primary(_raw_insights(client, mid, SAFE, False))
            except GraphError:
                return {}

    metrics, total_value = _supported[pt]
    out: dict = {}
    try:
        out.update(_parse_primary(_raw_insights(client, mid, metrics, total_value)))
    except GraphError:
        try:
            out.update(_parse_primary(_raw_insights(client, mid, SAFE, False)))
        except GraphError:
            pass

    if pt not in _no_breakdown:
        try:
            data = client.get(
                f"{mid}/insights",
                metric=BREAKDOWN_METRIC,
                breakdown="action_type",
                metric_type="total_value",
            )
            out.update(_parse_profile_activity(data))
        except GraphError:
            _no_breakdown.add(pt)

    return out
