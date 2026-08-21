"""
Load the player table into SQLite and run the analysis queries.

Writes data/ab_test.db and reports/sql_results.md.
"""

import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT / "data" / "processed"
DB_PATH = ROOT / "data" / "ab_test.db"
SQL_PATH = ROOT / "sql" / "analysis.sql"
OUT_PATH = ROOT / "reports" / "sql_results.md"

# The two columns every query filters or groups on.
INDEXES = """
CREATE INDEX IF NOT EXISTS idx_players_version ON players(version);
CREATE INDEX IF NOT EXISTS idx_players_rounds  ON players(sum_gamerounds);
"""

# Written as booleans by transform.py; SQLite has no boolean type, so they go
# in as 0/1 integers and the queries compare against 0/1 rather than TRUE.
BOOL_COLUMNS = [
    "retention_1",
    "retention_7",
    "played",
    "reached_own_gate",
    "reached_level_40",
    "implausible_volume",
]


def split_queries(text: str) -> list[tuple[str, str]]:
    """Split the SQL file into (title, statement) pairs on '-- Qn.' markers."""
    queries = []
    for block in re.split(r"\n(?=-- Q\d+\.)", text):
        if not block.strip().startswith("-- Q"):
            continue
        lines = block.strip().splitlines()
        title = lines[0].lstrip("- ").strip()
        sql = "\n".join(l for l in lines if not l.strip().startswith("--"))
        if sql.strip():
            queries.append((title, sql.strip()))
    return queries


def main() -> None:
    players = pd.read_csv(PROCESSED_DIR / "players.csv")
    for column in BOOL_COLUMNS:
        players[column] = players[column].astype(int)

    with sqlite3.connect(DB_PATH) as conn:
        players.to_sql("players", conn, if_exists="replace", index=False)
        conn.executescript(INDEXES)

        n = conn.execute("SELECT COUNT(*) FROM players").fetchone()[0]
        print(f"Loaded {n:,} players into {DB_PATH.name}\n")

        out = [
            "# SQL analysis results",
            "",
            f"Source: `sql/analysis.sql` against `{DB_PATH.name}` "
            f"({n:,} rows, one per randomised player).",
            "",
        ]
        for title, sql in split_queries(SQL_PATH.read_text(encoding="utf-8")):
            frame = pd.read_sql_query(sql, conn)
            print(f"{title}  ->  {len(frame)} rows")

            shown = frame.head(20) if len(frame) > 40 else frame
            note = (
                f"\n_Showing first 20 of {len(frame)} rows._\n"
                if len(frame) > 40
                else ""
            )
            out += [f"## {title}", "", shown.to_markdown(index=False), note, ""]

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text("\n".join(out), encoding="utf-8")
    print(f"\nWrote {OUT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
