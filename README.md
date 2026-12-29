# Jelly Jams Backend

**The optional companion server for [Jelly Jams](https://github.com/PatrickTCB/JellyJams), my Jellyfin music client for iOS, iPadOS, and macOS.**

I try to make Jelly Jams a great Jellyfin music client all on its own. This backend / sidecar service is purely additive: run it next to your Jellyfin server and the app gains AI-built mixtapes, personal bans, an infinite queue, lyric search, and a few other tricks.

You could also take all these playlists and just use them with whatever other Jellyfin music player you prefer. If you roll your own player, the API's documentation should make it pretty easy to integrate your player with the backend.

If you want to use the Jelly Jams Backend without Jelly Jams at all just register a user using the `register.sh` script and the backend will start building you playlists. You'll need to do it once per user. 

If the features below sound like your kind of thing, this README will get you from zero to a running instance.

---

## What you get

### Mixtapes

Any playlist whose name ends in `_automatic` shows up in the app in their own **Mixtapes** library section. This section then gets quick-link tiles on the app's home screen. Tap one and playback starts immediately. The idea here is that because you didn't pick the songs on this playlist, it makes no sense to "View" it like you would for one that you hand crafted. Additionally, the app shows the name without the `_automatic` ending since that ending is meant to tell these services and the app how to treat the playlist — it's not really part of the name.

<img src="./app-images/Mixtapes.png" alt="Mixtapes view in Jelly Jams on an iPhone" height="300"/>

### Jelly Jams Radio

The backend builds mixtapes of its own, no recipe required. Every registered user gets a stack of ten tapes, about 25 tracks each, and they land in the Mixtapes section like any other `_automatic` list. Each tape is one of three flavours: a journey that walks from one of your recent songs to another through the similarity engine's song-path finder (these come out named like `Artist A to Artist B`), an `Artist and Friends` tape built around whoever you've been listening to most lately, or an alchemy tape seeded from your recents — what you played gets added, what you skipped gets subtracted. I spread the source artists across the tapes so they don't all lean on the same band, and your bans filter every one of them.

The stack refreshes about once a day, and sooner if something deletes or changes the tapes: the builder keeps a hash of your automatic playlists and rebuilds when it drifts. Set `JELLY_JAMS_RADIO` to anything other than `true` to turn this job off.

### Custom mixtape recipes

Build your own mixtapes from a recipe you define. They draw tracks from your recent listens, your favourites, and your similarity-engine fingerprint, then top the list up with alchemy (tracks from the same neighbourhood of musical space). Per recipe controls exist for the song count, the alchemy percentage, and whether alchemy tracks must be *fresh* (nothing you've played in the last year). Separately, per-account *Mixtape Limits* cap how many tracks from one album or one artist may land in any one generated tape (defaults: 3 per album, 5 per artist).

<img src="./app-images/CreateMixtape.png" alt="Creating a mixtape in Jelly Jams on an iPhone" height="300"/>

### Bans that are yours alone

On a Jellyfin server where multiple people add music, there are always songs, albums, or artists you never want to hear. Once your app install is connected to your backend, you can ban songs, albums, or artists straight from context menus or the now-playing screen (the same mechanism covers any Jellyfin item, genres included).

Your bans are only yours. If a massive N'Sync fan on your server bans the Backstreet Boys, it won't keep "Larger Than Life", "Backstreet's Back", or "I Want It That Way" out of *your* playlists and vice versa.

Bans are respected everywhere the backend picks music: radio tapes, mixtape builds, queue extension, alchemy results, and text search. They apply at build time, so a song you ban today can linger in a tape that already exists until that tape's next rebuild. The app keeps a *Banned items* screen in its backend settings where you can review what you've banned and unban things one at a time or all at once.


<img src="./app-images/BanMenu.png" alt="Banning example in Jelly Jams on an iPhone" height="300"/>

### Infinite queue

The **Infinite Queue** offers the app a chance to keep the music going whenever the running queue runs short. For an unshuffled, in-order album listen it appends the next album the backend picks: the same artist's next release by premiere date, or an album from a similar artist once you've reached the end of their discography. Non-album listening sessions get alchemy seeded from the queue so far by adding what you've listen to, subtracting what you skipped.

<img src="./app-images/PlayerViewInfiniteQueue.png" alt="Player view showing the Infite Queue option in Jelly Jams on an iPhone" height="300"/>

### Lyric search

Half-remember a line but not the song? The custodian keeps a full-text cache of the lyrics Jellyfin knows about (embedded tags or a lyrics plugin) and refreshes it every 2 minutes, updating only what changed. `/lyric-search` matches your words against that cache and hands back track IDs. It's word matching, not vibe matching, and it doesn't filter by your bans — it just finds the songs whose lyrics contain what you typed. The cache is built using the first registered user's account, so it only starts filling once somebody has signed up.

<img src="./app-images/LyricsSearch1.png" alt="Search view with lyrics matches in Jelly Jams on an iPhone" height="300"/>
<img src="./app-images/LyricsSearch2.png" alt="Search view with lyrics matches in Jelly Jams on an iPhone" height="300"/>

### A shared server playlist

Flip the join toggle in the app's backend settings, and you contribute to a communal playlist named `Family Blend` by default, but configurable in an environment variable. The list blends every signed-up user's recents, favourites, and fingerprints, plus a splash of alchemy to glue it together. It's then written into each member's library. Each user's bans still filter what *they* contribute, but the finished blend isn't scrubbed per user.

---

## How it fits together

```mermaid
flowchart LR
  app["Jelly Jams app<br/>(iOS / iPadOS / macOS)"]
  rest["rest-api<br/>jellyjams-backend"]
  pb["playlist-builder"]
  cust["custodian"]
  sim["similarity-engine"]
  jf[("Jellyfin server<br/>+ Playback Reporting")]
  db[("encrypted SQLite<br/>on shared volume")]

  app -- "quick connect, bans, recipes,<br/>queue extension, lyric search" --> rest
  rest -- "Jellyfin API" --> jf
  pb -- "radio tapes, mixtapes,<br/>server playlist" --> jf
  cust -- "lyrics cache / custom jobs" --> jf
  sim -- "audio download / analysis" --> jf
  rest --> db
  pb --> db
  cust --> db
  sim --> db
```

Everything runs in four Docker containers, all of them built from this repo.

| Container | Built from | What it does |
|---|---|---|
| `jellyjams-backend` | `Dockerfile.rest-api` | The FastAPI REST API the Jelly Jams app talks to: Quick Connect registration, bans, mixtape recipes, queue extension, lyric search. Exposed on `${REST_IP}:${REST_PORT}` (loopback by default). |
| `jellyjams-playlist-builder` | `Dockerfile.playlist-builder` | Every 2 minutes: refreshes each user's Jelly Jams Radio tapes (daily, or sooner if something deleted or changed them), and rebuilds each user's custom mixtapes and the shared server playlist whenever one is missing or older than ~23.5 h. |
| `jellyjams-custodian` | `Dockerfile.custodian` | Creates and validates the encrypted SQLite schema at startup, then loops every 2 minutes refreshing the lyrics cache, running any custom jobs you've dropped into `custom-jobs/`, and cleaning up old listening sessions. |
| `jellyjams-similarity-engine` | `Dockerfile.similarity-engine` | Downloads audio from Jellyfin and extracts feature vectors (MFCC, chroma, spectral contrast, tonnetz, tempo, and more) using librosa. Builds song, album, and artist vectors, then precomputes each item's 300 nearest neighbours. Runs every 2 minutes, only analyzing new tracks. |

The four containers share one database. It's an SQLCipher-encrypted SQLite database at `${SHARED_DATA}/jellyjams-server.db`, keyed with `DB_PW`, bind-mounted at `/data` in each of them. That's where users, bans, limits, recipes, mixtape build history, the lyrics cache, and all similarity vectors live.

---

## Prerequisites

- **Docker** (with Compose). Everything runs in containers; there is no supported non-Docker path.
- **A Jellyfin server** with a music library, reachable from the Docker host.
- **Quick Connect enabled on that Jellyfin server** (Dashboard → General). Registration uses Jellyfin's Quick Connect flow instead of a password: the backend hands the app a code, you approve it on the server, and the backend keeps the resulting token.
- **The [Jellyfin Playback Reporting plugin](https://github.com/jellyfin/jellyfin-plugin-playbackreporting).** Recent-listen data powers mixtape recipes, fresh-alchemy, and skip-aware queue extension. The backend queries playback history through the plugin's custom-query endpoint, which requires the registered Jellyfin user to have admin access. Without it (or without admin), those features degrade gracefully to favourites/fingerprint/alchemy only.
- **The [Jelly Jams app](https://github.com/PatrickTCB/JellyJams)** on at least one device, to actually use all of this.
- **Patience for the first analysis.** The similarity engine has to download and analyze your whole library before anything smart can happen. It extracts audio features from 2 minutes of each track using librosa: three 40-second chunks (one starting at 5%, one centered on 50%, one ending at 95%) for longer tracks, or the first 2 minutes for shorter ones. I can't say how long that will take for you, but it depends on your library size and hardware. Subsequent runs only analyze new tracks, so after changing how analysis works, wipe the vector tables (`SongVectors`, `AlbumVectors`, `ArtistVectors`, `Similarity`) to force a full re-analysis.

---

## Setup

1. **Clone this repository** and `cd` into it.

2. **Create your environment file** and fill in every variable (see [Environment variables](#environment-variables) below):

   ```sh
   cp env.example .env
   $EDITOR .env
   ```

   You'll need a secure password for the database. On macOS this command generates one and puts it straight on your clipboard:

   ```sh
   openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | pbcopy
   ```

   (`pbcopy` is macOS only, so on Linux you can use something like `xclip` and then replace `pbcopy` with `xclip -selection clipboard`. On Windows, replace `pbcopy` with `scb`)

3. **Create the host directory** you referenced in `.env` (`SHARED_DATA`) if it doesn't exist yet. Docker will create missing bind-mount sources for you, but doing it yourself keeps ownership and permissions predictable.

4. **Bring up the stack:**

   ```sh
   docker compose up --build -d
   ```

   This builds all four images from this repo. You now have four containers.

5. **Install the Playback Reporting plugin** on your Jellyfin server (Dashboard → Plugins → Catalog), if you haven't already, and make sure the Jellyfin users who will register with the backend have admin access (see Prerequisites).

6. **Connect the Jelly Jams app.** In the app, open Settings → *Jelly Jams Backend*, enter `http://<your-host>:${REST_PORT}` as the server address, and press **Save**. If the app runs on a different device than the Docker host (the usual case), set `REST_IP` in `.env` to the server's LAN or Tailscale IP — or `0.0.0.0` — and `docker compose up --build -d` before connecting, since the default binds loopback only (see [Networking](#networking)). Saving starts a Jellyfin Quick Connect handshake: the backend answers with a code, you approve it on your Jellyfin server, and the app polls until the registration completes. The answer also tells the app the mixtape suffix and server-playlist name, which unlocks the Mixtapes section, bans, Infinite Queue extensions, and the rest of the backend settings.
    <img src="./app-images/QuickConnect.png" alt="Quick connect login view in Jelly Jams on an iPhone" height="300"/>

7. **Enjoy.** Registering finishes the Quick Connect handshake and stores the resulting Jellyfin token in the encrypted database. From there: the similarity engine starts analyzing your library, your Jelly Jams Radio tapes start showing up once analysis has enough data to work with, and you can create mixtape recipes in the app, ban Baby Shark or whatever you don't want to hear, opt into the server playlist, and let the builders do their rounds (they check every 2 minutes). How good your mixtapes or other generated playlists are will depend some on how many songs you've favourited, how much listening you do, and how much of your library the similarity engine has analyzed so far.

---

## Networking

- **REST API bind.** `docker-compose.yml` publishes the API as `${REST_IP}:${REST_PORT}:8000`. With the default `REST_IP=127.0.0.1` it is reachable only from the Docker host itself — a sane default for a reverse-proxy setup, but phones and other devices can't reach it. If your clients connect directly, set `REST_IP` in `.env` to the server's LAN IP (e.g. `192.168.0.2`) or Tailscale IP, or to `0.0.0.0` for every interface, then `docker compose up -d` to republish the port. Alternatively leave it on loopback and front it with a reverse proxy of your choice. Personally, I use nginx.
- **The REST API itself has no authentication** — it trusts the `userID` its clients present, which is fine for a home network where the backend is a personal sidecar. Treat it accordingly: keep `REST_IP` on a private interface or behind an authenticated proxy, never bare on the internet.

---

## Environment variables

All variables live in `.env` (see `env.example`). Grouped by what consumes them:

### Core (rest-api, playlist-builder, custodian, similarity-engine)

| Name | Example | Explanation |
|---|---|---|
| `DB_PW` | `double-secret-password` | SQLCipher key for the shared SQLite database. Change it. If you lose it, the database is unrecoverable by design. |
| `REST_PORT` | `8080` | Host port the REST API is published on. |
| `REST_IP` | `127.0.0.1` | Host interface the REST API port is published on. The default binds loopback only, so only the Docker host can reach the API; set it to the server's LAN/Tailscale IP (or `0.0.0.0`) if clients connect directly. See [Networking](#networking). |
| `SHARED_DATA` | `/data/shared` | Host directory bind-mounted to `/data` in all four containers; holds `jellyjams-server.db`. |
| `PLAYLIST_SUFFIX` | `"_automatic"` | Suffix that marks managed mixtapes. The backend tells the app this suffix in its `/register` answer, so the app's Mixtapes section follows whatever you set here. |
| `SERVER_PLAYLIST` | `"Family Blend"` | Display name of the opt-in shared playlist; it is built as `<SERVER_PLAYLIST>_automatic`. |
| `JELLY_JAMS_RADIO` | `true` | Set to `true` to let the playlist-builder build Jelly Jams Radio tapes for every registered user. Any other value turns that job off; custom recipes and the server playlist keep building either way. |

### Similarity engine

| Name | Example | Explanation |
|---|---|---|
| `SIMILARITY_DIMENSIONS` | `128` | Length of the feature vector extracted from each track. Higher values capture more detail but take more storage and compute. The default of 128 is a good starting point. If you change this after analysis has already run, you'll want to wipe the vector tables so everything gets re-analyzed at the new length. |

---

## REST API

The API is what the Jelly Jams app calls; you normally never touch it by hand. It's a FastAPI app, so once it's running you get interactive OpenAPI docs at `http://${REST_IP}:${REST_PORT}/docs` and Redocly documentation at `http://${REST_IP}:${REST_PORT}/redoc`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/ping` | Liveness check (`pong` + server time). |
| `POST` | `/register` | Start registering a Jellyfin user via Jellyfin Quick Connect; the answer carries a code to approve on your Jellyfin server. Re-registering starts a fresh handshake and refreshes the stored token. |
| `GET` | `/verify` | Poll a Quick Connect registration started by `/register`: still in progress (with the code), or complete. |
| `DELETE` | `/delete-me` | Remove a user and everything belonging to them (bans, limits, recipes, signups). The stored token is checked against Jellyfin first. |
| `GET` | `/tapes` | List a user's mixtape recipes. |
| `POST` | `/new-tape` | Create or update a mixtape recipe (sources, alchemy %, fresh-alchemy flag, song count). |
| `DELETE` | `/delete-tape` | Delete a mixtape recipe. |
| `GET` | `/extend-queue` | Return up to 5 more track IDs via alchemy over the given queue, subtracting tracks the user skipped. |
| `GET` | `/extend-queue-by-album` | Return the track IDs of the "next album" (same artist's next release by premiere date, else a similar artist's album), falling back to alchemy. |
| `GET` | `/lyric-search` | Full-text search over the cached lyrics: a word or phrase in, matching track IDs out. |
| `POST` / `DELETE` | `/ban` | Ban / unban a Jellyfin item (song, album, or artist) for one user. |
| `GET` | `/bans` | List everything a user has banned, grouped by item type. |
| `DELETE` | `/reset-bans` | Clear all of a user's bans. |
| `GET` / `POST` | `/limits` | Read / set a user's per-playlist limits (max songs per album, max songs per artist; defaults 3 and 5). |
| `GET` / `POST` / `DELETE` | `/server-playlist` | Read / opt in to / opt out of the shared server playlist. |

See `/redoc` or `/docs` for more details and response models.

---

## Repository layout

| Path | Contents |
|---|---|
| `rest-api/` | The FastAPI service (`main.py`). |
| `playlist-builder/` | `loop.sh` scheduler, `radio.py` (Jelly Jams Radio tapes), `main.py` (per-user mixtape recipes), `server-playlist.py` (the shared playlist). |
| `custodian/` | `setup.py` (startup schema creation), `populate-cache.py` (the lyrics cache), `db-cleanup.py` (old listening session cleanup), `loop.sh`, and `custom-jobs/` — drop-in Python jobs run on every pass, with `example.job.py` showing the pattern. Jobs can import the same `lib/` helpers as everything else. Add your job and then run `docker compose up --build -d` to rebuild the custodian with your new job in it. |
| `similarity-engine/` | `main.py` (audio analysis and neighbour computation), `loop.sh`. Downloads tracks from Jellyfin, extracts feature vectors with librosa, and precomputes nearest neighbours. |
| `lib/` | Shared clients and helpers: `jellyfin.py` (Jellyfin API), `similarity.py` (vector math: alchemy, neighbours, journeys, fingerprints), `db.py` (SQLCipher helpers), `common.py` (shared types and queries). |
| `Dockerfile.*` | One image per service from this repo. |
| `docker-compose.yml` | The four-container stack. |

---

## Troubleshooting

- **The app can't reach the backend.** The REST port is published on `${REST_IP}`, which defaults to `127.0.0.1` — loopback only. Set `REST_IP` to the server's LAN/Tailscale IP (or `0.0.0.0`) and `docker compose up -d` to republish. See [Networking](#networking).
- **Registration sits at "in progress" forever.** Quick Connect has to be enabled on your Jellyfin server (Dashboard → General), and the code expires after ~10 minutes if nobody approves it. Start the registration over from the app's backend settings.
- **"Couldn't get playback info for …" or mixtapes with no recent-listen tracks.** The Playback Reporting plugin is missing, or the registered Jellyfin user lacks admin access (the playback-history endpoint requires it).
- **Mixtapes and radio tapes are empty or low quality.** The similarity engine needs to analyze your library first. Check `docker compose logs -f jellyjams-similarity-engine` to see analysis progress. It only analyzes new tracks on each pass, so the first run is the long one.
- **Lyric search finds nothing.** The cache only holds lyrics Jellyfin already has (embedded tags or a lyrics plugin), and it's built with the first registered user's account — so nothing lands until somebody has registered and the custodian has made a pass. Check `docker compose logs -f jellyjams-custodian`.
- **Everything was fine and then a container restarted.** All services use `restart: unless-stopped`; a crash loop usually shows its reason in `docker compose logs <container>`.

## Notes for Jelly Jams Backend users without Jelly Jams

If you're running the Jelly Jams Backend and using another Jellyfin music client for the playlists, features like bans might be hard or annoying to use. 

In that case, I'd recommend that you just create custom-jobs that handle anything like that you're interested. In your custom jobs you can do stuff like hard code user ids, artist ids, or whatever else you want. They're your jobs, make 'em as janky as you want.

---

## Credits

- [Jellyfin](https://jellyfin.org/) and the [Playback Reporting plugin](https://github.com/jellyfin/jellyfin-plugin-playbackreporting).
- [librosa](https://librosa.org/) for audio feature extraction in the similarity engine.
