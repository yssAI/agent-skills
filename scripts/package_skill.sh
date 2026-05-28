#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILL_NAME="${1:-data-analysis-agent-skill}"
SKILL_DIR="${REPO_ROOT}/${SKILL_NAME}"
SKILL_MANIFEST="${SKILL_DIR}/SKILL.md"
DIST_DIR="${REPO_ROOT}/dist"
OUTPUT_FILE="${DIST_DIR}/${SKILL_NAME}.skill"

if [[ ! -d "${SKILL_DIR}" ]]; then
  echo "Error: skill directory not found: ${SKILL_DIR}" >&2
  exit 1
fi

if [[ ! -f "${SKILL_MANIFEST}" ]]; then
  echo "Error: missing SKILL.md in skill directory: ${SKILL_MANIFEST}" >&2
  exit 1
fi

mkdir -p "${DIST_DIR}"

# Package as a gzipped tar archive with .skill extension.
tar \
  --exclude='__pycache__' \
  --exclude='.DS_Store' \
  --exclude='*.pyc' \
  --exclude='.venv' \
  --exclude='node_modules' \
  -czf "${OUTPUT_FILE}" \
  -C "${REPO_ROOT}" \
  "${SKILL_NAME}"

echo "Packaged skill: ${OUTPUT_FILE}"
