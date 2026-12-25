#!/bin/sh
# Start the service, wait until it is ready, run smoke.py against it, and stop the service again.
limit=${READY_SECONDS:-10}
rm -f run/port
python3 service.py &
service=$!
trap 'kill "$service" 2>/dev/null; wait "$service" 2>/dev/null' EXIT

tries=0
until [ -f run/port ]; do
    if [ "$tries" -ge $((limit * 10)) ]; then
        echo "the service was not ready after $limit seconds" >&2
        exit 1
    fi
    tries=$((tries + 1))
    sleep 0.1
done
python3 smoke.py
