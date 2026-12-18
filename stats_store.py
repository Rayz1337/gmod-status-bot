from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from gmod_query import ServerStatus


RETENTION_SECONDS = 90 * 24 * 3600


@dataclass(frozen=True)
class StatsSummary:
    period_hours: int
    points: tuple[tuple[int, int], ...]
    peak_players: int
    avg_players: int
    uptime_pct: float
    record_players: int
    record_ts: int | None
    sample_count: int


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS online_samples (
            ts INTEGER PRIMARY KEY,
            online INTEGER NOT NULL,
            player_count INTEGER NOT NULL,
            max_players INTEGER NOT NULL,
            map_name TEXT NOT NULL
        )
        """
    )
    return conn


def record_sample(db_path: Path, status: ServerStatus, *, ts: int | None = None) -> None:
    sample_ts = int(ts if ts is not None else time.time())
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO online_samples (ts, online, player_count, max_players, map_name)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                sample_ts,
                1 if status.online else 0,
                max(0, int(status.player_count)) if status.online else 0,
                max(0, int(status.max_players)) if status.online else 0,
                status.map_name or "",
            ),
        )
        cutoff = sample_ts - RETENTION_SECONDS
        conn.execute("DELETE FROM online_samples WHERE ts < ?", (cutoff,))


def get_stats_summary(
    db_path: Path,
    *,
    period_hours: int = 24,
    now_ts: int | None = None,
) -> StatsSummary:
    end_ts = int(now_ts if now_ts is not None else time.time())
    start_ts = end_ts - period_hours * 3600

    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT ts, online, player_count
            FROM online_samples
            WHERE ts >= ? AND ts <= ?
            ORDER BY ts ASC
            """,
            (start_ts, end_ts),
        ).fetchall()

        rec_row = conn.execute(
            """
            SELECT player_count, ts
            FROM online_samples
            WHERE online = 1
            ORDER BY player_count DESC, ts DESC
            LIMIT 1
            """
        ).fetchone()

    record_players = int(rec_row[0]) if rec_row else 0
    record_ts = int(rec_row[1]) if rec_row else None

    if not rows:
        return StatsSummary(
            period_hours=period_hours,
            points=(),
            peak_players=0,
            avg_players=0,
            uptime_pct=100.0,
            record_players=record_players,
            record_ts=record_ts,
            sample_count=0,
        )

    online_counts = [int(r[2]) for r in rows if int(r[1]) == 1]
    peak_players = max(online_counts) if online_counts else 0
    avg_players = round(sum(online_counts) / len(online_counts)) if online_counts else 0
    uptime_pct = (len(online_counts) / len(rows)) * 100.0

    # Bucket samples into ~24-30 clean points for the chart
    if period_hours <= 24:
        bucket_sec = 3600
    elif period_hours <= 168:
        bucket_sec = 6 * 3600
    else:
        bucket_sec = 24 * 3600

    buckets: dict[int, list[int]] = {}
    for ts_val, online_val, count_val in rows:
        b_key = (int(ts_val) // bucket_sec) * bucket_sec
        buckets.setdefault(b_key, []).append(int(count_val) if int(online_val) == 1 else 0)

    points = tuple(
        (b_ts, round(sum(vals) / len(vals)))
        for b_ts, vals in sorted(buckets.items())
    )

    return StatsSummary(
        period_hours=period_hours,
        points=points,
        peak_players=peak_players,
        avg_players=avg_players,
        uptime_pct=uptime_pct,
        record_players=record_players,
        record_ts=record_ts,
        sample_count=len(rows),
    )
