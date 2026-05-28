# data-analysis-agent-skill

A DeerFlow 2.0-compatible custom skill package for DB-GPT-style ChatBI and file-based data analysis.

## Install into DeerFlow

Copy this directory into your DeerFlow project:

```bash
cp -R data-analysis-agent-skill /path/to/deerflow/skills/custom/data-analysis-agent-skill
```

DeerFlow discovers this skill from `skills/custom/data-analysis-agent-skill/SKILL.md`.

## Install Python dependencies

```bash
pip install -r data-analysis-agent-skill/requirements.txt
```

## MySQL setup

Use environment variables:

```bash
export MYSQL_HOST=127.0.0.1
export MYSQL_PORT=3306
export MYSQL_USER=readonly_user
export MYSQL_PASSWORD=readonly_password
export MYSQL_DATABASE=analytics
```

Or pass CLI args (`--host --port --user --password --database`).

## Example commands

### MySQL ChatBI

```bash
python data-analysis-agent-skill/scripts/chatbi.py inspect-schema
python data-analysis-agent-skill/scripts/chatbi.py query --sql "SELECT * FROM orders LIMIT 20"
python data-analysis-agent-skill/scripts/chatbi.py chart --sql "SELECT order_date, SUM(amount) AS revenue FROM orders GROUP BY order_date ORDER BY order_date" --chart-type line --x order_date --y revenue --output /mnt/user-data/outputs/revenue_line.html
python data-analysis-agent-skill/scripts/chatbi.py report --sql "SELECT region, SUM(amount) AS revenue FROM orders GROUP BY region ORDER BY revenue DESC" --chart-type bar --x region --y revenue --title "Regional Revenue" --summary "Revenue by region" --output /mnt/user-data/outputs/regional_revenue_report.html
```

### Uploaded file analysis

```bash
python data-analysis-agent-skill/scripts/file_analysis.py inspect --files /mnt/user-data/uploads/sales.csv
python data-analysis-agent-skill/scripts/file_analysis.py profile --files /mnt/user-data/uploads/sales.csv
python data-analysis-agent-skill/scripts/file_analysis.py query --files /mnt/user-data/uploads/sales.csv --sql "SELECT * FROM sales LIMIT 20"
python data-analysis-agent-skill/scripts/file_analysis.py chart --files /mnt/user-data/uploads/sales.csv --sql "SELECT product, SUM(revenue) AS total_revenue FROM sales GROUP BY product" --chart-type bar --x product --y total_revenue --output /mnt/user-data/outputs/file_revenue_bar.html
```
