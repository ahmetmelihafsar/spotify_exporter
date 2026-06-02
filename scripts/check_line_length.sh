#!/usr/bin/env bash

# This script checks that no Python file exceeds 650 lines.
# It acts as a hard stop against monolithic files, encouraging
# agents and engineers to rethink architecture instead of piling on code.

MAX_LINES=650
VIOLATIONS=0

for file in "$@"; do
    if [[ "$file" == *.py ]]; then
        LINES=$(wc -l < "$file" | tr -d ' ')
        if [ "$LINES" -gt "$MAX_LINES" ]; then
            echo "🚨 ARCHITECTURE WARNING 🚨"
            echo "File $file is $LINES lines long (limit is $MAX_LINES)."
            echo "Do not just append to this file. Think like a senior engineer:"
            echo "Is this module doing too many things? Is it time to extract a subclass or a utility module?"
            echo "Refactor cleanly, don't over-engineer, and keep boundaries tight."
            VIOLATIONS=1
        fi
    fi
done

if [ "$VIOLATIONS" -ne 0 ]; then
    exit 1
fi
