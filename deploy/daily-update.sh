#!/bin/sh
set -eu

APP=/opt/smartwatch/.venv/bin/smartwatch

"$APP" backup
"$APP" weather-sync --days 30
"$APP" analyze
