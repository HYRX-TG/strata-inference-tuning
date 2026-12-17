#!/usr/bin/env bash
# Probe the local inference engine: process, command line, ports, metrics.
# Usage: bash probe_engine.sh [PORT]   (default 8080)

PORT="${1:-8080}"
echo "=== Inference Engine Probe (port $PORT) ==="
echo

echo "--- 1. Listening process on port $PORT ---"
if command -v netstat >/dev/null 2>&1; then
    netstat -ano | grep ":$PORT " | grep LISTENING
fi
echo

echo "--- 2. Metrics endpoint ---"
curl -s --max-time 5 "http://127.0.0.1:$PORT/metrics" -o /tmp/engine_metrics.json
if [ -s /tmp/engine_metrics.json ]; then
    echo "Metrics available ($(wc -c < /tmp/engine_metrics.json) bytes)"
    python -c "
import json
d = json.load(open('/tmp/engine_metrics.json'))
e = d.get('engine', {})
print('  model      :', e.get('model'))
print('  kv         :', e.get('kv'))
print('  spec       :', e.get('spec'))
print('  drafting   :', e.get('drafting'))
print('  vram_free  :', e.get('vram_free_mib'), 'MiB')
print('  expert_cache:', e.get('expert_cache_mib'), 'MiB')
" 2>/dev/null || echo "  (install Python to parse)"
else
    echo "No metrics endpoint (engine may use a different path, e.g. /metrics)"
fi
echo

echo "--- 3. Engine health ---"
curl -s --max-time 5 -o /dev/null -w "  /health  -> HTTP %{http_code}\n" "http://127.0.0.1:$PORT/health"
curl -s --max-time 5 -o /dev/null -w "  /v1/models -> HTTP %{http_code}\n" "http://127.0.0.1:$PORT/v1/models"
echo

echo "--- 4. GPU state ---"
nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu --format=csv,noheader 2>/dev/null || echo "  nvidia-smi not available"
echo

echo "=== Done. See docs/01-environment-discovery.md for interpretation. ==="
