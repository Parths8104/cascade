#!/usr/bin/env bash
# Quick demo of Cascade against the sample repo.
#
# Requires OPENAI_API_KEY in the environment (or .env file).

set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Listing available tools"
cascade tools

echo
echo "==> Asking about authentication"
cascade ask \
  "How does authentication work in this codebase? Walk me through login and session validation." \
  --workspace examples/sample_repo \
  --show-trace \
  --save-trace
