#!/usr/bin/env bash
# Manages the cron job that adds new keys to the pool every minute.
#
#   ./scripts/populate_keys_cron.sh start [count]   add `count` keys a minute (default 100)
#   ./scripts/populate_keys_cron.sh status          show the cron entry and recent log lines
#   ./scripts/populate_keys_cron.sh stop            remove the cron entry
set -euo pipefail

SERVICE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$SERVICE_DIR/.venv/bin/python"
LOG_FILE="$SERVICE_DIR/populate_keys.log"
# Marks the line this script owns. Other crontab lines are left alone.
MARKER="# key-service-populate-keys:$SERVICE_DIR"
DEFAULT_COUNT=100

fail() {
    echo "$1" >&2
    exit 1
}

usage() {
    fail "Usage: $0 start [count] | status | stop"
}

# Prints the crontab, or nothing if there is none. Any other failure is an error,
# so an unreadable crontab is never overwritten.
read_crontab() {
    local output
    if output="$(crontab -l 2>&1)"; then
        printf '%s\n' "$output"
    elif [[ "$output" != *"no crontab"* ]]; then
        echo "Could not read the crontab: $output" >&2
        return 1
    fi
}

# Prints every line of the crontab except this script's.
other_entries() {
    local current
    # `set -e` does not apply inside $(...), so failures are passed on by hand.
    current="$(read_crontab)" || return 1
    printf '%s\n' "$current" | grep -vF -- "$MARKER" || true
}

start() {
    local count="$1" others entry
    [[ "$count" =~ ^[1-9][0-9]*$ ]] || fail "count must be a positive integer"
    [[ -x "$PYTHON" ]] || fail "No virtual environment at $SERVICE_DIR/.venv"
    # Quotes would break the cron line, and cron treats % as a new line.
    [[ "$SERVICE_DIR" != *[\'%]* ]] || fail "The folder path must not contain ' or %"

    others="$(other_entries)" || exit 1

    echo "Running the job once to check that it works"
    (cd "$SERVICE_DIR" && "$PYTHON" -m app.jobs.populate_keys --count "$count") ||
        fail "The job failed, so no cron entry was installed"

    entry="* * * * * cd '$SERVICE_DIR' && '$PYTHON' -m app.jobs.populate_keys --count $count >> '$LOG_FILE' 2>&1 $MARKER"
    {
        [[ -z "$others" ]] || printf '%s\n' "$others"
        printf '%s\n' "$entry"
    } | crontab -

    echo "Started: $count keys every minute. Log: $LOG_FILE"
    if [[ -n "${POSTGRES_DSN:-}" ]]; then
        echo "Note: cron does not see POSTGRES_DSN from this shell, so it uses the default database"
    fi
}

stop() {
    local others
    others="$(other_entries)" || exit 1
    printf '%s\n' "$others" | crontab -
    echo "Stopped"
}

status() {
    local current
    current="$(read_crontab)" || exit 1
    if ! printf '%s\n' "$current" | grep -F -- "$MARKER"; then
        echo "The job is not running"
    elif [[ -f "$LOG_FILE" ]]; then
        echo "Recent log lines:"
        tail -n 5 "$LOG_FILE"
    fi
}

case "${1:-}" in
    start)
        [[ $# -le 2 ]] || usage
        start "${2-$DEFAULT_COUNT}"
        ;;
    stop)
        [[ $# -eq 1 ]] || usage
        stop
        ;;
    status)
        [[ $# -eq 1 ]] || usage
        status
        ;;
    *)
        usage
        ;;
esac
