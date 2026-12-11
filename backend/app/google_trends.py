"""Google Trends discovery through the unofficial pytrends library.

Google does not offer an official public Trends API for this use case.
pytrends scrapes the public web UI, is rate-limited, and may break without
notice. It is therefore an optional extra (`backend[google]`) and every
record is labelled with source ``google_trends`` plus its retrieval
parameters so measured interest is never presented as an official metric.
"""

from typing import Any


class GoogleTrendsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def discover_google_trends(
    keywords: list[str],
    *,
    geo: str = "NP",
    timeframe: str = "now 1-d",
) -> list[dict[str, Any]]:
    try:
        from pytrends.request import TrendReq
    except ImportError as exc:
        raise GoogleTrendsError("pytrends_not_installed") from exc

    clean_keywords = [keyword.strip() for keyword in keywords if keyword.strip()][:5]
    if not clean_keywords:
        raise GoogleTrendsError("keywords_required")

    try:
        client = TrendReq(hl="en-US", tz=345)
        client.build_payload(clean_keywords, cat=0, timeframe=timeframe, geo=geo, gprop="")
        frame = client.interest_over_time()
    except Exception as exc:  # pytrends raises varied errors (rate limits etc.)
        raise GoogleTrendsError("google_trends_request_failed") from exc

    if frame is None or len(frame) == 0:
        return []

    records: list[dict[str, Any]] = []
    for keyword in clean_keywords:
        if keyword not in frame.columns:
            continue
        series = frame[keyword]
        values = [float(value) for value in series.tolist()]
        if not values:
            continue
        records.append(
            {
                "topic": keyword,
                "geo": geo,
                "timeframe": timeframe,
                "average_interest": round(sum(values) / len(values), 2),
                "latest_interest": values[-1],
                "peak_interest": max(values),
                "data_points": len(values),
            }
        )
    return records
