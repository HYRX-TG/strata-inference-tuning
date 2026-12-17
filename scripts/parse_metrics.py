#!/usr/bin/env python3
"""
Parse Strata engine /metrics endpoint into a human-readable summary.

Usage:
    python parse_metrics.py [URL]

Default URL: http://127.0.0.1:8080/metrics

The engine exposes a JSON document with an "engine" object (config/state),
a "requests" array (per-request latency/throughput), and a "live" object.
This script extracts the fields that matter for performance tuning.
"""

import json
import sys
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8080/metrics"

ENGINE_FIELDS = [
    ("model", "Model"),
    ("max_context", "Max context"),
    ("kv", "KV format"),
    ("kv_resident", "KV resident cells"),
    ("spec", "Spec window depth"),
    ("mtp_max", "MTP max drafts"),
    ("drafting", "Drafter"),
    ("vram_free_mib", "VRAM free (MiB)"),
    ("expert_cache_mib", "Expert cache (MiB)"),
    ("pcie_frac", "PCIe fraction"),
    ("spec_min_p", "Spec min-p"),
]

REQUEST_FIELDS = [
    ("prompt_tokens", "prompt"),
    ("output_tokens", "generated"),
    ("reused", "reused"),
    ("decode_tok_s", "decode"),
    ("first_engine_token_s", "ttft"),
    ("hit_rate", "cache_hit"),
    ("drafts_accepted", "drafts_ok"),
    ("drafts_offered", "drafts_total"),
]


def fetch(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.loads(resp.read())


def fmt(value, suffix=""):
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.3f}{suffix}"
    return f"{value}{suffix}"


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    print(f"Fetching {url} ...\n")
    try:
        data = fetch(url)
    except Exception as exc:
        print(f"ERROR: could not fetch metrics: {exc}")
        sys.exit(1)

    engine = data.get("engine", {})
    print("=== ENGINE CONFIG & STATE ===")
    for key, label in ENGINE_FIELDS:
        if key in engine:
            print(f"  {label:22s}: {fmt(engine[key])}")

    requests = data.get("requests", [])
    print(f"\n=== RECENT REQUESTS ({len(requests)}) ===")
    for i, req in enumerate(requests[:8], 1):
        parts = []
        for key, label in REQUEST_FIELDS:
            if key in req:
                val = req[key]
                if isinstance(val, float):
                    val = round(val, 3)
                parts.append(f"{label}={val}")
        print(f"  [{i}] " + "  ".join(parts))

    live = data.get("live", {})
    if live:
        print("\n=== LIVE STATE ===")
        for key, value in live.items():
            if isinstance(value, (int, float, str, bool)):
                print(f"  {key:22s}: {fmt(value)}")

    print("\nTip: look at 'drafts_ok/drafts_total' for speculation acceptance,")
    print("     'hit_rate' for expert/KV cache, and 'VRAM free' for OOM risk.")


if __name__ == "__main__":
    main()
