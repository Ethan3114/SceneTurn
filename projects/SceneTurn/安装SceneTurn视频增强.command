#!/bin/bash
set -euo pipefail
product="$(cd "$(dirname "$0")" && pwd -P)"
bash "$product/scripts/codex-bridge/video/setup.sh"
