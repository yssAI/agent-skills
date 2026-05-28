---
name: data-analysis-agent-skill
description: DB-GPT-style ChatBI and data analysis skill for DeerFlow 2.0, including NL2SQL, safe read-only SQL, file analytics, Plotly charts, and HTML BI reports.
version: 0.1.0
author: yssAI
license: MIT
metadata:
  capabilities:
    - MySQL ChatBI
    - natural-language-to-SQL workflows
    - read-only SQL execution
    - CSV/TSV/Excel/JSON/Parquet file analysis
    - KPI analysis
    - trend analysis
    - attribution analysis
    - funnel analysis
    - cohort analysis
    - anomaly analysis
    - Plotly HTML chart generation
    - HTML BI report generation
  sandbox_paths:
    - /mnt/skills/custom/data-analysis-agent-skill
    - /mnt/user-data/uploads/
    - /mnt/user-data/outputs/
  mysql_environment_variables:
    - MYSQL_HOST
    - MYSQL_PORT
    - MYSQL_USER
    - MYSQL_PASSWORD
    - MYSQL_DATABASE
  commands:
    inspect_schema: python /mnt/skills/custom/data-analysis-agent-skill/scripts/chatbi.py inspect-schema
    query_mysql: python /mnt/skills/custom/data-analysis-agent-skill/scripts/chatbi.py query --sql "SELECT * FROM your_table LIMIT 20"
    generate_mysql_chart: python /mnt/skills/custom/data-analysis-agent-skill/scripts/chatbi.py chart --sql "SELECT dt, revenue FROM sales ORDER BY dt" --chart-type line --x dt --y revenue --output /mnt/user-data/outputs/mysql_chart.html
    generate_mysql_report: python /mnt/skills/custom/data-analysis-agent-skill/scripts/chatbi.py report --sql "SELECT dt, revenue FROM sales ORDER BY dt" --chart-type line --x dt --y revenue --title "Revenue Report" --summary "Revenue trend overview" --output /mnt/user-data/outputs/mysql_report.html
    inspect_uploaded_files: python /mnt/skills/custom/data-analysis-agent-skill/scripts/file_analysis.py inspect --files /mnt/user-data/uploads/data.csv
    profile_uploaded_files: python /mnt/skills/custom/data-analysis-agent-skill/scripts/file_analysis.py profile --files /mnt/user-data/uploads/data.csv
    query_uploaded_files_with_sql: python /mnt/skills/custom/data-analysis-agent-skill/scripts/file_analysis.py query --files /mnt/user-data/uploads/data.csv --sql "SELECT * FROM data LIMIT 20"
    generate_file_chart: python /mnt/skills/custom/data-analysis-agent-skill/scripts/file_analysis.py chart --files /mnt/user-data/uploads/data.csv --sql "SELECT category, SUM(value) AS total_value FROM data GROUP BY category" --chart-type bar --x category --y total_value --output /mnt/user-data/outputs/file_chart.html
  safety_rules:
    - Never execute write SQL.
    - Only read-only SQL is allowed.
    - Allowed SQL starts with SELECT, WITH, SHOW, DESCRIBE, or DESC.
    - Block any statement using INSERT, UPDATE, DELETE, DROP, TRUNCATE, ALTER, CREATE, GRANT, REVOKE, REPLACE, MERGE, CALL, EXEC, EXECUTE.
compatibility:
  deerflow: ">=2.0.0"
  discovery:
    - skills/custom/<skill-name>/
    - /mnt/skills/custom/data-analysis-agent-skill
---
