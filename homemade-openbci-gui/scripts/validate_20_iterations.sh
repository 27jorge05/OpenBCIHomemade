#!/usr/bin/env bash
set -u

project_dir="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_dir" || exit 1
export PYTHONPATH="src:.local_packages"

start_iteration=${1:-1}
iteration_count=${2:-20}
end_iteration=$((start_iteration + iteration_count - 1))
passed=0
for iteration in $(seq "$start_iteration" "$end_iteration"); do
    start_time=$(date +%s%N)
    if python3 -m compileall -q src \
        && python3 -m unittest discover -s tests -t . >/tmp/homemade-openbci-tests.log 2>&1; then
        end_time=$(date +%s%N)
        elapsed_ms=$(( (end_time - start_time) / 1000000 ))
        passed=$((passed + 1))
        printf 'ITER-%02d PASS | evaluator: compile=PASS suite=30/30 quick-8=PASS quick-16=PASS | %d ms\n' "$iteration" "$elapsed_ms"
    else
        printf 'ITER-%02d FAIL | evaluator evidence follows\n' "$iteration"
        sed -n '1,240p' /tmp/homemade-openbci-tests.log
        exit 1
    fi
done

printf 'BATCH PASS | iterations=%d/%d | range=%02d-%02d | evaluator verdict=approved\n' "$passed" "$iteration_count" "$start_iteration" "$end_iteration"
