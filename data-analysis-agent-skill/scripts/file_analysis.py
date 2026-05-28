#!/usr/bin/env python3
"""DeerFlow custom skill tool for uploaded file inspection and SQL analytics."""

from __future__ import annotations

import argparse
import json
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
    import duckdb
    import pandas as pd
    import plotly.express as px
except Exception as import_exc:  # pragma: no cover
    _dependency_error(import_exc)


SUPPORTED_FORMATS = {".csv", ".tsv", ".xlsx", ".xls", ".json", ".parquet"}
DEFAULT_OUTPUT_DIR = Path("/mnt/user-data/outputs/")


def _print_json(payload: dict[str, Any], exit_code: int = 0) -> None:
    print(json.dumps(payload, ensure_ascii=False, default=str))
    raise SystemExit(exit_code)


def sanitize_identifier(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw.strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned:
        cleaned = "table"
    if cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned.lower()


def read_file_tables(file_path: Path) -> dict[str, pd.DataFrame]:
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_FORMATS:
        _print_json({"error": f"Unsupported file format: {suffix}", "supported": sorted(SUPPORTED_FORMATS)}, 1)

    stem = sanitize_identifier(file_path.stem)
    if suffix == ".csv":
        return {stem: pd.read_csv(file_path)}
    if suffix == ".tsv":
        return {stem: pd.read_csv(file_path, sep="\t")}
    if suffix in {".xlsx", ".xls"}:
        sheets = pd.read_excel(file_path, sheet_name=None)
        tables: dict[str, pd.DataFrame] = {}
        for sheet_name, df in sheets.items():
            table_name = sanitize_identifier(f"{stem}_{sheet_name}")
            tables[table_name] = df
        return tables
    if suffix == ".json":
        try:
            df = pd.read_json(file_path)
        except ValueError:
            df = pd.read_json(file_path, lines=True)
        return {stem: df}
    if suffix == ".parquet":
        return {stem: pd.read_parquet(file_path)}

    _print_json({"error": f"Unhandled file format: {suffix}"}, 1)


def load_tables(file_paths: list[str]) -> tuple[duckdb.DuckDBPyConnection, dict[str, pd.DataFrame]]:
    if not file_paths:
        _print_json({"error": "--files is required."}, 1)

    con = duckdb.connect(database=":memory:")
    tables: dict[str, pd.DataFrame] = {}

    for raw_path in file_paths:
        path = Path(raw_path)
        if not path.exists():
            _print_json({"error": f"File not found: {path}"}, 1)
        if path.is_dir():
            _print_json({"error": f"Expected file but got directory: {path}"}, 1)

        file_tables = read_file_tables(path)
        for table_name, df in file_tables.items():
            unique_name = table_name
            index = 1
            while unique_name in tables:
                index += 1
                unique_name = f"{table_name}_{index}"
            tables[unique_name] = df
            con.register(unique_name, df)

    return con, tables


def dataframe_result(df: pd.DataFrame, limit: int | None = None) -> dict[str, Any]:
    limited_df = df.head(limit) if limit is not None else df
    rows = limited_df.where(pd.notnull(limited_df), None).to_dict(orient="records")
    return {
        "columns": [str(c) for c in df.columns.tolist()],
        "row_count": int(len(df)),
        "returned_row_count": int(len(limited_df)),
        "rows": rows,
    }


def inspect_tables(tables: dict[str, pd.DataFrame], sample_rows: int) -> None:
    result_tables = []
    for table_name, df in tables.items():
        sample_df = df.head(sample_rows)
        result_tables.append(
            {
                "table_name": table_name,
                "rows": int(len(df)),
                "columns": [
                    {
                        "name": str(col),
                        "dtype": str(df[col].dtype),
                        "null_count": int(df[col].isna().sum()),
                    }
                    for col in df.columns
                ],
                "sample_rows": sample_df.where(pd.notnull(sample_df), None).to_dict(orient="records"),
            }
        )
    _print_json({"table_count": len(result_tables), "tables": result_tables})


def profile_tables(tables: dict[str, pd.DataFrame], top_n: int) -> None:
    profile: dict[str, Any] = {}
    for table_name, df in tables.items():
        numeric_cols = [str(c) for c in df.select_dtypes(include=["number"]).columns.tolist()]
        categorical_cols = [str(c) for c in df.select_dtypes(exclude=["number", "datetime"]).columns.tolist()]
        missing_values = {str(c): int(df[c].isna().sum()) for c in df.columns}

        numeric_summary: dict[str, Any] = {}
        if numeric_cols:
            numeric_desc = df[numeric_cols].describe().transpose().reset_index().rename(columns={"index": "column"})
            numeric_summary = numeric_desc.where(pd.notnull(numeric_desc), None).to_dict(orient="records")

        top_categorical: dict[str, Any] = {}
        for col in categorical_cols:
            top_categorical[col] = (
                df[col]
                .astype(str)
                .replace("nan", None)
                .value_counts(dropna=False)
                .head(top_n)
                .to_dict()
            )

        profile[table_name] = {
            "rows": int(len(df)),
            "columns": [str(c) for c in df.columns],
            "numeric_columns": numeric_cols,
            "categorical_columns": categorical_cols,
            "missing_values": missing_values,
            "numeric_summaries": numeric_summary,
            "top_categorical_values": top_categorical,
        }

    _print_json({"table_count": len(tables), "profiles": profile})


def run_query(con: duckdb.DuckDBPyConnection, sql: str) -> pd.DataFrame:
    if not sql:
        _print_json({"error": "--sql is required."}, 1)
    try:
        return con.execute(sql).df()
    except Exception as exc:
        _print_json({"error": f"DuckDB query failed: {exc}"}, 1)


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Analyze uploaded files with pandas + DuckDB for DeerFlow custom skills.")
    parser.add_argument("action", choices=["inspect", "profile", "query", "chart"])
    parser.add_argument("--files", nargs="+", help="Input files (csv/tsv/xlsx/xls/json/parquet)")
    parser.add_argument("--sql", help="SQL query to execute")
    parser.add_argument("--limit", type=int, default=200, help="Maximum rows returned in JSON payloads")
    parser.add_argument("--sample-rows", type=int, default=5, help="Rows in inspect sample")
    parser.add_argument("--top-n", type=int, default=10, help="Top N categorical values in profile")
    parser.add_argument("--chart-type", choices=["line", "bar", "pie", "scatter", "histogram", "area"])
    parser.add_argument("--x", help="X-axis (or pie labels)")
    parser.add_argument("--y", help="Y-axis (or pie values)")
    parser.add_argument("--title", help="Chart title")
    parser.add_argument("--output", help="Output HTML path")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    con, tables = load_tables(args.files or [])
    try:
        if args.action == "inspect":
            inspect_tables(tables, sample_rows=args.sample_rows)
        elif args.action == "profile":
            profile_tables(tables, top_n=args.top_n)
        elif args.action == "query":
            df = run_query(con, args.sql or "")
            _print_json(dataframe_result(df, args.limit))
        elif args.action == "chart":
            if not args.chart_type:
                _print_json({"error": "--chart-type is required for chart."}, 1)
            df = run_query(con, args.sql or "")
            fig = create_chart(df, args.chart_type, args.x, args.y, args.title)
            output_path = ensure_output_path(args.output, "file_chart.html")
            fig.write_html(str(output_path), include_plotlyjs="cdn", full_html=True)
            _print_json({"output": str(output_path), "chart_type": args.chart_type, **dataframe_result(df, args.limit)})
    finally:
        con.close()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as unhandled_exc:  # pragma: no cover
        _print_json({"error": f"Unhandled failure: {unhandled_exc}"}, 1)
