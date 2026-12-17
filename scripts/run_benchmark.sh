#!/usr/bin/env bash
# Run the engine's standard benchmark suite and save results.
# Usage: bash run_benchmark.sh [URL] [OUTPUT]
#
# Expects the Strata engine's strata_bench.py at STRATA_BENCH or in ./tools/.

URL="${1:-http://127.0.0.1:8080}"
OUTPUT="${2:-bench_result.txt}"
BENCH="${STRATA_BENCH:-tools/strata_bench.py}"

echo "=== Strata Benchmark ==="
echo "  URL   : $URL"
echo "  Bench : $BENCH"
echo "  Output: $OUTPUT"
echo

if [ ! -f "$BENCH" ]; then
    echo "ERROR: benchmark script not found at '$BENCH'."
    echo "Set STRATA_BENCH=/path/to/strata_bench.py"
    exit 1
fi

python "$BENCH" --url "$URL" 2>&1 | tee "$OUTPUT"

echo
echo "=== Results saved to $OUTPUT ==="
echo "Full suite takes 3-10 minutes. Compare the 'Results (median...)' section"
echo "against results/baseline_bench.txt."
