from datetime import datetime

from lib import db

print("Container starting at {} and running the initial DB custodial work.".format(int(datetime.now().timestamp())))
# At startup make sure the db and required tables all exist
db.create(useExisting=True, verbose=False)
# Create 'Users' table if it doesn't exist
usersColumns = ["id", "name", "token", "jellyfinHost"]
db.table(tableName="Users", tableColumns=usersColumns, verbose=False)
# Create 'UsersVerification' table if it doesn't exist
usersColumns = ["id", "name", "code", "jellyfinHost"]
db.table(tableName="UserVerification", tableColumns=usersColumns, verbose=False)
# Create 'Bans' table
banColumns = ["userID", "id"]
db.table(tableName="Bans", tableColumns=banColumns)
# Create 'User Limits' table. Helps users generate playlists without
# them being dominated by too many of the same artist/album songs
dupColumns = ["userID", "sameAlbumLimit", "sameArtistLimit"]
db.table(tableName="userLimits", tableColumns=dupColumns)
# Create 'Playlists' table
playlistsColumns = ["userID", "name", "recents", "favourites", "fingerprint", "alchemyPercent", "freshAlchemy", "songCount"]
db.table(tableName="Playlists", tableColumns=playlistsColumns)
# Create 'Family Blend' table.
serverPlaylistColumns = ["userID"]
db.table(tableName="ServerPlaylist", tableColumns=serverPlaylistColumns)
print("DB Setup is done.")
# Create 'PlaylistBuilds' table
playlistBuildsColumns = ["timestamp", "name", "userID", "built", "reason"]
db.table(tableName="PlaylistBuilds", tableColumns=playlistBuildsColumns)
# Create 'MixtapeHash' table
mixtapeHashColumns = ["timestamp", "userID", "hash"]
db.table(tableName="MixtapeHash", tableColumns=mixtapeHashColumns)
# Create 'CustomJobHash' table
mixtapeHashColumns = ["timestamp", "userID", "jobName", "hash"]
db.table(tableName="CustomJobHash", tableColumns=mixtapeHashColumns)
# Create 'lyrics' table
lyricsUnindexedColumns = ["id"]
lyricsIndexdColumns = ["text"]
db.indexedTable(tableName="Lyrics", indexedColumns=lyricsIndexdColumns, unindexedColumns=lyricsUnindexedColumns)
# Listening session table
listeningSessionColumns = ["userID", "listeningSession", "albumID", "timestamp"]
db.table(tableName="ListeningSessions", tableColumns=listeningSessionColumns)
# Create 'SongVectors' table for the similarity engine
songVectorsColumns = ["itemID", "artistID", "albumID", "vector", "timestamp"]
db.table(tableName="SongVectors", tableColumns=songVectorsColumns)
# Create 'AlbumVectors' table for the similarity engine
songVectorsColumns = ["itemID", "artistID", "vector", "timestamp"]
db.table(tableName="AlbumVectors", tableColumns=songVectorsColumns)
# Create 'ArtistVectors' table for the similarity engine
songVectorsColumns = ["itemID", "vector", "timestamp"]
db.table(tableName="ArtistVectors", tableColumns=songVectorsColumns)
# Create 'Similarity' table: one row per (item, neighbour); only each
# item's top-k neighbours are kept, so queries are one indexed lookup
similarityColumns = ["itemID", "neighbourID", "score", "sameArtist", "sameAlbum", "timestamp"]
db.table(tableName="Similarity", tableColumns=similarityColumns)
# db.delete just executes SQL, so it doubles as our DDL runner
db.delete(query="CREATE INDEX IF NOT EXISTS idxSimilarityItem ON Similarity(itemID)", datatuple=(), tableName="Similarity")
# Create 'AnalyzerStatus' table for the similarity engine
songVectorsColumns = ["running", "job", "timestamp"]
db.table(tableName="AnalyzerStatus", tableColumns=songVectorsColumns)
# Setup is done, now for the task loop.