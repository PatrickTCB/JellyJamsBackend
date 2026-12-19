# AGENTS.md

Companion backend for the Jelly Jams Jellyfin music client. Python 3, Docker Compose, no tests, no CI. Read `README.md` for architecture and setup — this file covers only what the README doesn't: how to write code that fits.

## Personal overrides

Always read `AGENTS.local.md` first for machine-specific notes that should always take priority over anything written here.

## Build and run

```sh
docker compose up --build -d          # rebuild and restart all services
docker compose logs -f <container>    # tail logs (container: jellyjams-backend, jellyjams-playlist-builder, jellyjams-custodian)
```

There is no non-Docker dev path. Changes to any `.py` file require a rebuild to take effect.

## Code style

- **camelCase** for function and variable names (`getUserInfo`, `playlistBuildTime`, `userID`). This is consistent across the entire codebase — match it.
- **`.format()`** for string interpolation, not f-strings: `"{} built".format(name)`.
- **Type hints** on function signatures: `def getUserInfo(userID:str) -> UserInfo | None:`.
- **`print()`** for logging, not the `logging` module. Services are long-running loops; output goes to Docker logs.
- **kwargs everywhere** for function calls: `jellyfin.item(host=user.host, token=user.token, userID=user.id, itemID=songId)`.

## Architecture constraints

- **Shared encrypted SQLite** at `/data/jellyjams-server.db` (SQLCipher, key from `DB_PW`). All three services read/write the same database. Access it only through `lib/db.py` helpers (`select`, `insert`, `delete`, `batchJob`) — they handle the SQLCipher key, WAL mode, and write-retry logic. Never open a raw connection.
- **`lib/` is shared code.** All services import from it: `from lib import db, jellyfin, audiomuse, common`. If you add a helper used by more than one service, it goes in `lib/`.
- **`_automatic` suffix** (`PLAYLIST_SUFFIX` env var) marks backend-managed playlists. AudioMuse-AI wipes and rebuilds these on its own schedule, so the playlist-builder re-checks every 2 minutes and rebuilds anything missing or stale. Any playlist you create programmatically that should be treated as a "mixtape" needs this suffix.
- **Bans are per-user and applied at build time.** When generating any playlist, filter candidates against `common.getUserBans(userID)`. A ban does not retroactively remove tracks from an existing playlist.
- **REST API has no authentication.** It trusts the `userID` parameter. Do not add auth — this is a home-network sidecar by design.

## Custom jobs

Drop Python files into `custodian/custom-jobs/` and they run every 2 minutes alongside the lyrics cache refresh. They can import `lib/` helpers. These files are **gitignored** — they're per-deployment, not part of the repo. See `custodian/custom-jobs/example.job.py` for the pattern (hash-check to avoid redundant work, per-user iteration, try/except around Jellyfin calls).

## What not to do

- Don't add tests, linters, or CI — none exist and none are wanted.
- Don't add f-strings, `logging`, or snake_case — the codebase style is deliberate.
- Don't commit `.env` or anything in `custodian/custom-jobs/` (both gitignored).
- Don't modify `docker-compose.yml` service definitions without understanding that all three app containers share the same DB volume and must stay in sync schema-wise.
- Don't be wordy. This code base is meant to be as lean and easy to read as possible.