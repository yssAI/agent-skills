#!/usr/bin/env python3
"""DeerFlow custom skill ChatBI tool for read-only MySQL analytics."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from pathlib import Path
from typing import Any


def _dependency_error(exc: Exception) -> None:
    print(
        json.dumps(
            {
                "error": (
                    f"Missing dependency: {exc}. Install requirements with "
                    "`pip install -r data-analysis-agent-skill/requirements.txt`."
                )
            },
            ensure_ascii=False,
        ),
        file=sys.stderr,
    )
    sys.exit(1)


try:
    import pandas as pd
    import plotly.express as px
    import pymysql
except Exception as import_exc:  # pragma: no cover
    _dependency_error(import_exc)


DANGEROUS_SQL = {
    "insert",
    "update",
    "delete",
    "drop",
    "truncate",
    "alter",
    "create",
    "grant",
    "revoke",
    "replace",
    "merge",
    "call",
    "exec",
    "execute",
}
ALLOWED_PREFIX = ("select", "with", "show", "describe", "desc")
NUMERIC_TYPE_MARKERS = (
    "int",
    "decimal",
    "numeric",
    "float",
    "double",
    "real",
    "bit",
)
DATETIME_TYPE_MARKERS = ("date", "time", "year", "timestamp")
DEFAULT_OUTPUT_DIR = Path("/mnt/user-data/outputs/")
DEFAULT_TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "chatbi_report_template.html"
SENSITIVE_KEYS = {"password", "mysql_password", "token", "secret", "api_key", "access_key"}
SENSITIVE_TEXT_PATTERNS = [
    re.compile(r"(?i)(password\s*[=:]\s*)([^\s,;]+)"),
    re.compile(r"(?i)(mysql_password\s*[=:]\s*)([^\s,;]+)"),
]


def _redact_text(text: str) -> str:
    redacted = text
    for pattern in SENSITIVE_TEXT_PATTERNS:
        redacted = pattern.sub(r"\1***REDACTED***", redacted)
    return redacted


def _sanitize_payload(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE_KEYS:
                sanitized[key] = "***REDACTED***"
            else:
                sanitized[key] = _sanitize_payload(item)
        return sanitized
    if isinstance(value, list):
        return [_sanitize_payload(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_payload(item) for item in value]
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()  # datetime/date/time safe conversion
        except Exception:
            pass
    if isinstance(value, Path):
        return str(value)
    return "<non-serializable>"


def _print_json(payload: dict[str, Any], exit_code: int = 0) -> None:
    print(json.dumps(_sanitize_payload(payload), ensure_ascii=False))
    raise SystemExit(exit_code)


def _strip_sql_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    sql = re.sub(r"--.*?$", " ", sql, flags=re.MULTILINE)
    return sql.strip()


def guard_sql_read_only(sql: str) -> None:
    cleaned = _strip_sql_comments(sql)
    if not cleaned:
        _print_json({"error": "SQL cannot be empty."}, 1)

    statements = [s.strip() for s in cleaned.split(";") if s.strip()]
    if len(statements) != 1:
        _print_json({"error": "Only a single read-only SQL statement is allowed."}, 1)

    statement = statements[0]
    lowered = statement.lower()
    if not lowered.startswith(ALLOWED_PREFIX):
        _print_json(
            {
                "error": "SQL must start with one of: SELECT, WITH, SHOW, DESCRIBE, DESC."
            },
            1,
        )

    for keyword in DANGEROUS_SQL:
        if re.search(rf"\b{re.escape(keyword)}\b", lowered):
            _print_json({"error": f"Blocked dangerous SQL keyword: {keyword.upper()}"}, 1)


def mysql_config_from_args(args: argparse.Namespace) -> dict[str, Any]:
    host = args.host or os.getenv("MYSQL_HOST")
    port_raw = args.port or os.getenv("MYSQL_PORT", "3306")
    user = args.user or os.getenv("MYSQL_USER")
    password = args.password if args.password is not None else os.getenv("MYSQL_PASSWORD")
    database = args.database or os.getenv("MYSQL_DATABASE")

    missing = [
        name
        for name, value in {
            "MYSQL_HOST": host,
            "MYSQL_USER": user,
            "MYSQL_DATABASE": database,
        }.items()
        if not value
    ]
    if missing:
        _print_json(
            {
                "error": "Missing MySQL configuration.",
                "missing": missing,
                "hint": "Set env vars or pass --host --user --database (and optional --port/--password).",
            },
            1,
        )

    try:
        port = int(port_raw)
    except Exception:
        _print_json({"error": f"Invalid MySQL port: {port_raw}"}, 1)

    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": database,
        "cursorclass": pymysql.cursors.DictCursor,
        "charset": "utf8mb4",
        "autocommit": True,
    }


def fetch_dataframe(connection_kwargs: dict[str, Any], sql: str) -> pd.DataFrame:
    guard_sql_read_only(sql)
    try:
        with pymysql.connect(**connection_kwargs) as conn:
            return pd.read_sql(sql, conn)
    except Exception as exc:
        _print_json({"error": "MySQL query failed.", "error_type": exc.__class__.__name__}, 1)


def inspect_schema(connection_kwargs: dict[str, Any]) -> None:
    sql = """
    SELECT
      c.table_name,
      c.column_name,
      c.data_type,
      c.column_key,
      c.column_comment,
      c.is_nullable
    FROM information_schema.columns c
    WHERE c.table_schema = %s
    ORDER BY c.table_name, c.ordinal_position
    """

    try:
        with pymysql.connect(**connection_kwargs) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (connection_kwargs["database"],))
                rows = cur.fetchall()
    except Exception as exc:
        _print_json({"error": "Schema inspection failed.", "error_type": exc.__class__.__name__}, 1)

    tables: dict[str, dict[str, Any]] = {}
    candidate_metrics: list[str] = []
    candidate_dimensions: list[str] = []
    candidate_datetime: list[str] = []

    for row in rows:
        table_name = row["table_name"]
        column_name = row["column_name"]
        data_type = str(row["data_type"] or "").lower()
        full_col = f"{table_name}.{column_name}"

        tables.setdefault(table_name, {"table": table_name, "columns": []})
        tables[table_name]["columns"].append(
            {
                "name": column_name,
                "data_type": data_type,
                "key": row["column_key"],
                "nullable": row["is_nullable"] == "YES",
                "comment": row["column_comment"] or "",
            }
        )

        if any(marker in data_type for marker in NUMERIC_TYPE_MARKERS):
            candidate_metrics.append(full_col)
        elif any(marker in data_type for marker in DATETIME_TYPE_MARKERS):
            candidate_datetime.append(full_col)
        else:
            candidate_dimensions.append(full_col)

    payload = {
        "database": connection_kwargs["database"],
        "table_count": len(tables),
        "tables": list(tables.values()),
        "candidate_metrics": sorted(set(candidate_metrics)),
        "candidate_dimensions": sorted(set(candidate_dimensions)),
        "candidate_datetime_columns": sorted(set(candidate_datetime)),
    }
    _print_json(payload)


def dataframe_result(df: pd.DataFrame, limit: int | None = None) -> dict[str, Any]:
    limited_df = df.head(limit) if limit is not None else df
    rows = limited_df.where(pd.notnull(limited_df), None).to_dict(orient="records")
    return {
        "columns": [str(c) for c in df.columns.tolist()],
        "row_count": int(len(df)),
        "returned_row_count": int(len(limited_df)),
        "rows": rows,
    }


def create_chart(df: pd.DataFrame, chart_type: str, x: str | None, y: str | None, title: str | None):
    if df.empty:
        _print_json({"error": "Chart requires at least one result row."}, 1)

    if chart_type in {"line", "bar", "scatter", "area"} and (not x or not y):
        _print_json({"error": f"--x and --y are required for {chart_type} charts."}, 1)
    if chart_type == "pie" and (not x or not y):
        _print_json({"error": "--x and --y are required for pie charts (labels/values)."}, 1)
    if chart_type == "histogram" and not x:
        _print_json({"error": "--x is required for histogram charts."}, 1)

    if chart_type == "line":
        return px.line(df, x=x, y=y, title=title)
    if chart_type == "bar":
        return px.bar(df, x=x, y=y, title=title)
    if chart_type == "pie":
        return px.pie(df, names=x, values=y, title=title)
    if chart_type == "scatter":
        return px.scatter(df, x=x, y=y, title=title)
    if chart_type == "histogram":
        return px.histogram(df, x=x, y=y, title=title)
    if chart_type == "area":
        return px.area(df, x=x, y=y, title=title)

    _print_json({"error": f"Unsupported chart type: {chart_type}"}, 1)


def ensure_output_path(path_arg: str | None, default_name: str) -> Path:
    path = Path(path_arg) if path_arg else DEFAULT_OUTPUT_DIR / default_name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def action_query(args: argparse.Namespace) -> None:
    df = fetch_dataframe(mysql_config_from_args(args), args.sql)
    _print_json(dataframe_result(df, args.limit))


def action_chart(args: argparse.Namespace) -> None:
    df = fetch_dataframe(mysql_config_from_args(args), args.sql)
    fig = create_chart(df, args.chart_type, args.x, args.y, args.title)
    output_path = ensure_output_path(args.output, "mysql_chart.html")
    fig.write_html(str(output_path), include_plotlyjs="cdn", full_html=True)
    _print_json({"output": str(output_path), "chart_type": args.chart_type, **dataframe_result(df, args.limit)})


def action_report(args: argparse.Namespace) -> None:
    df = fetch_dataframe(mysql_config_from_args(args), args.sql)
    fig = create_chart(df, args.chart_type, args.x, args.y, args.title)

    template_path = Path(args.template) if args.template else DEFAULT_TEMPLATE
    if not template_path.exists():
        _print_json({"error": f"Report template not found: {template_path}"}, 1)

    chart_html = fig.to_html(include_plotlyjs="cdn", full_html=False)
    table_html = df.head(args.limit).to_html(index=False, classes="data-table")
    result_payload = dataframe_result(df, args.limit)

    html_doc = template_path.read_text(encoding="utf-8")
    html_doc = (
        html_doc.replace("{{TITLE}}", html.escape(args.title or "ChatBI Report"))
        .replace("{{SQL}}", html.escape(args.sql))
        .replace("{{SUMMARY}}", html.escape(args.summary or "Data analysis report generated by data-analysis-agent-skill."))
        .replace("{{CHART_HTML}}", chart_html)
        .replace("{{INSIGHTS}}", html.escape(args.insights or "No additional insights provided."))
        .replace("{{RECOMMENDATIONS}}", html.escape(args.recommendations or "No additional recommendations provided."))
        .replace("{{TABLE_HTML}}", table_html)
        .replace("{{RESULT_JSON}}", html.escape(json.dumps(result_payload, ensure_ascii=False, default=str, indent=2)))
    )

    output_path = ensure_output_path(args.output, "mysql_report.html")
    output_path.write_text(html_doc, encoding="utf-8")
    _print_json({"output": str(output_path), "template": str(template_path), **result_payload})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only MySQL ChatBI helper for DeerFlow custom skills.")
    parser.add_argument("action", choices=["inspect-schema", "query", "chart", "report"])
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--user")
    parser.add_argument("--password")
    parser.add_argument("--database")

    parser.add_argument("--sql", help="SQL to run")
    parser.add_argument("--limit", type=int, default=200, help="Maximum rows returned in JSON/table payloads")
    parser.add_argument("--chart-type", choices=["line", "bar", "pie", "scatter", "histogram", "area"])
    parser.add_argument("--x", help="X-axis (or pie labels)")
    parser.add_argument("--y", help="Y-axis (or pie values)")
    parser.add_argument("--title", help="Chart/report title")
    parser.add_argument("--summary", help="Report summary")
    parser.add_argument("--insights", help="Report insights section")
    parser.add_argument("--recommendations", help="Report recommendations section")
    parser.add_argument("--template", help="Path to HTML template")
    parser.add_argument("--output", help="Output HTML path")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.action == "inspect-schema":
        inspect_schema(mysql_config_from_args(args))
    elif args.action == "query":
        if not args.sql:
            _print_json({"error": "--sql is required for query."}, 1)
        action_query(args)
    elif args.action == "chart":
        if not args.sql:
            _print_json({"error": "--sql is required for chart."}, 1)
        if not args.chart_type:
            _print_json({"error": "--chart-type is required for chart."}, 1)
        action_chart(args)
    elif args.action == "report":
        if not args.sql:
            _print_json({"error": "--sql is required for report."}, 1)
        if not args.chart_type:
            _print_json({"error": "--chart-type is required for report."}, 1)
        action_report(args)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as unhandled_exc:  # pragma: no cover
        _print_json({"error": "Unhandled failure.", "error_type": unhandled_exc.__class__.__name__}, 1)
