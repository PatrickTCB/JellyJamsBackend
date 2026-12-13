#!/usr/bin/env bash
#
# Register a Jellyfin user with the Jelly Jams backend.
# This bare bones registration script offers people without the Jelly Jams
# app to use the Jelly Jams Backend to build playlists of their music.
# Requires: curl and jq.

set -euo pipefail

BACKEND_URL="http://127.0.0.1:8080" # <- change this if your backend lives elsewhere

if [ "$#" -ne 3 ]; then
    echo "Usage: $0 <jellyfin-host> <username> <userID>" >&2
    exit 1
fi

HOST="${1%/}"
USERNAME="$2"
USER_ID="$3"

# Start the registration; the backend answers with a Quick Connect code.
REG=$(curl -fsS -X POST "$BACKEND_URL/register" \
    --data-urlencode "userName=$USERNAME" \
    --data-urlencode "userID=$USER_ID" \
    --data-urlencode "jellyfinHost=$HOST") || {
    echo "Registration request failed. Is the backend running at $BACKEND_URL?" >&2
    exit 1
}
CODE=$(jq -r '.Code' <<<"$REG")

echo
echo "Quick Connect code: $CODE"
echo "Approve it on your Jellyfin server (Dashboard -> Quick Connect), then come back here."
echo
read -r -p "Press Enter once you've approved the code... "

# The backend checks Jellyfin every 2 seconds, so give it a few tries to catch up.
for _ in 1 2 3 4 5; do
    sleep 2
    VERIFY=$(curl -fsS "$BACKEND_URL/verify?userID=$USER_ID") || break
    if [ "$(jq -r '.Created' <<<"$VERIFY")" = "true" ]; then
        echo "Done! $USERNAME is registered with Jelly Jams."
        exit 0
    fi
done

echo "Registration didn't complete. The code may have expired — run this script again for a fresh one." >&2
exit 1
