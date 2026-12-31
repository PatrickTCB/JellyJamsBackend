import hashlib
import json
import os
import random
import sys

from collections import Counter
from datetime import datetime

from lib import db, common, jellyfin, similarity

def resetMixTapes(user:common.UserInfo, playlistSuffix:str, serverPlaylist:str) -> None:
    userPlaylists = jellyfin.getAllPlaylists(host=user.host, token=user.token, userID=user.id)
    for playlist in userPlaylists["Items"]:
        if playlist["Name"] != serverPlaylist:
            if playlistSuffix in playlist["Name"]:
                jellyfin.deletePlaylist(host=user.host, token=user.token, userID=user.id, playlistID=playlist["Id"])

def alchemyListExension(user:common.UserInfo, albumsUsed:list, artistsUsed:list, playlistSongs:list[dict], userBans:list, limit:int):
    if len(playlistSongs) < 2:
        print("Alchemy list extension needs at least 2 songs to work, it cannot do anything with less than that.")
        return playlistSongs
    startTime = int(datetime.now().timestamp())
    timeout = False
    timeLimit = 3600
    lastItem = playlistSongs[-1]
    usedMiddles = []
    while len(playlistSongs) < limit and timeout == False:
        # Iterate through each pair of songs in the list and 
        # get the song in the middle
        new_songs = []
        for a, b in zip(playlistSongs, playlistSongs[1:]):   # each adjacent pair
            new_songs.append(a)
            middleSongID = similarity.getMiddleSong(id1=a["Id"], id2=b["Id"], allowSameAlbum=False, allowSameArtist=False)
            if middleSongID != None and middleSongID not in usedMiddles:
                middleSong = jellyfin.item(host=user.host, token=user.token, userID=user.id, itemID=middleSongID)
                allowed = True
                songIds = []
                songIds.append(middleSong["Id"])
                songIds.append(middleSong.get("AlbumId", "0")) #Album id is 0 for singles / songs without an album
                for artist in middleSong["ArtistItems"]:
                    songIds.append(artist["Id"])
                    if artist["Id"] in artistsUsed:
                        allowed = False
                if any(item in songIds for item in userBans):
                    print("{} isn't allowed in lists for {}.".format(middleSong["Name"], user.name))
                    allowed = False
                if allowed:
                    new_songs.append(middleSong)
                    usedMiddles.append(middleSongID)
                    for artist in middleSong["ArtistItems"]:
                        artistsUsed.append(artist["Id"])
                    albumsUsed.append(middleSong.get("AlbumId", "0"))
        new_songs.append(playlistSongs[-1])
        playlistSongs = new_songs
        # Check timeout
        now = int(datetime.now().timestamp())
        if (now - startTime) > timeLimit:
            timeout = True
    return playlistSongs

def journeyPlaylist(user:common.UserInfo, recents:list, userBans:list, usedSourceBands:list, userLimits:dict, limit:int) -> list:
    playlistSongs = []
    usableRecents = []
    albumsUsed = []
    artistsUsed = []
    for song in recents:
        allowed = True
        songIds = []
        songIds.append(song["Id"])
        songIds.append(song.get("AlbumId", "0")) #Album id is 0 for singles / songs without an album
        for genre in song.get("GenreItems", []):
            songIds.append(genre["Id"])
        for artist in song["ArtistItems"]:
            songIds.append(artist["Id"])
            if artist["Id"] in usedSourceBands:
                allowed = False
        for albumArtist in song["AlbumArtists"]:
            songIds.append(albumArtist["Id"])
            if albumArtist["Id"] in usedSourceBands:
                allowed = False
        if any(item in songIds for item in userBans):
            print("{} isn't allowed in lists for {}.".format(song["Name"], user.name))
            allowed = False
        if allowed:
            usableRecents.append(song)
    if len(usableRecents) > 1:
        #first pick two songs
        songs = random.sample(usableRecents, 2)
        song1 = songs[0]
        song2 = songs[1]
        if song1["Id"] == song2["Id"]:
            notSong1 = []
            # song2 is identical to song1, need another
            # but the recent listens might all be the same song
            # make a list of recent listens that are not song1 first
            for song in usableRecents:
                if song["Id"] != song1["Id"]:
                    notSong1.append(song)
            if len(notSong1) > 0:
                song2 = random.choice(notSong1)
            else:
                # all recent listen seem to be of the
                # same song. That makes this kind of 
                # list impossible
                return playlistSongs
        songPath = similarity.songJourney(startItem=song1, endItem=song2, allowSameAlbum=False, allowSameArtist=False, limit=limit)
        for song in songPath:
            jfItem = jellyfin.item(host=user.host, token=user.token, userID=user.id, itemID=song)
            allowed = True
            songIds = []
            songIds.append(jfItem["Id"])
            songIds.append(jfItem.get("AlbumId", "none"))
            for genre in jfItem.get("GenreItems", []):
                songIds.append(genre["Id"])
            for artist in jfItem["ArtistItems"]:
                songIds.append(artist["Id"])
            for albumArtist in jfItem["AlbumArtists"]:
                songIds.append(albumArtist["Id"])
            if any(item in songIds for item in userBans):
                print("{} isn't allowed in lists for {}.".format(jfItem["Name"], user.name))
                allowed = False
            if albumsUsed.count(jfItem.get("AlbumId", "none")) >= userLimits["sameAlbumLimit"]:
                allowed = False
            for artist in jfItem["ArtistItems"]:
                if artistsUsed.count(artist["Id"]) >= userLimits["sameArtistLimit"]:
                    allowed = False
            if allowed:
                albumsUsed.append(jfItem.get("AlbumId", "none"))
                for artist in jfItem["ArtistItems"]:
                    artistsUsed.append(artist["Id"])
                playlistSongs.append(jfItem)
    # I want to limit the number of repeated artists and albums, because I think that sounds
    # better, but my similarity engine has no such per song preference. So it might give back too many repeats
    # In case that it does, we pad out the "journey" part of the playlist with some alchemy
    if len(playlistSongs) < int(0.75 * limit):
        if len(playlistSongs) < 3:
            # fewer than three songs means we're really low, and the song journey is basically a bust
            # I'll return 0 songs and the script will just build some alchemy out of recent listens
            playlistSongs = []
            print("Could not build a journey for {}.".format(user.name))
        else:
            endSong = playlistSongs[-1]
            playlistSongs.remove(endSong)
            if len(playlistSongs) > 2:
                playlistSongs = alchemyListExension(user=user, albumsUsed=albumsUsed, artistsUsed=artistsUsed, playlistSongs=playlistSongs, userBans=userBans, limit=limit)
            playlistSongs.append(endSong)
    return playlistSongs

def artistAndFriendsPlaylist(user:common.UserInfo, userBans:list, recents:list, usedSourceBands:list, userLimits:dict, limit:int) -> dict:
    candidateArtists = []
    albumsUsed = []
    artistsUsed = []
    artistNameToID = {}
    tapeSongs = []
    for song in recents:
        for artist in song["ArtistItems"]:
            if artist["Id"] not in usedSourceBands and artist["Id"] not in userBans:
                candidateArtists.append(artist["Name"])
                if artist["Name"] not in artistNameToID.keys():
                    artistNameToID[artist["Name"]] = artist["Id"]
    if len(candidateArtists) == 0:
        return {"playlistName": ":(", "tapeSongs": tapeSongs}
    artist = Counter(candidateArtists).most_common(1)[0][0]
    artistId = artistNameToID[artist]
    usedSourceBands.append(artistId)
    playlistName = "{} and Friends{}".format(artist, playlistSuffix)
    # Get as many similar artists as I'm allowed songs just in case
    # the user limits are set to 1
    similarArtists = similarity.items(itemID=artistId, sameAlbum=False, sameArtist=False, limit=tapeSongLimit)
    # Get some songs to work through
    similarArtistsSongs = []
    for similarArtistID in similarArtists:
        if similarArtistID not in userBans:
            extraParams = {
                "artistIds": similarArtistID,
                "sortBy": "PlayCount",
                "sortOrder": "Descending",
                "limit": 10,
                "includeItemTypes": "Audio"
            }
            artistSongs = jellyfin.getItemBySearch(host=user.host, token=user.token, userID=user.id, extraParams=extraParams)
            for artistSong in artistSongs["Items"]:
                similarArtistsSongs.append(artistSong)
    tapeSongs = []
    random.shuffle(similarArtistsSongs)
    for jellyfinItem in similarArtistsSongs:
        # Respect the user's bans
        allowed = True
        songIds = []
        songIds.append(jellyfinItem["Id"])
        songIds.append(jellyfinItem.get("AlbumId", "none"))
        for genre in jellyfinItem.get("GenreItems", []):
            songIds.append(genre["Id"])
        for artist in jellyfinItem["ArtistItems"]:
            songIds.append(artist["Id"])
        for albumArtist in jellyfinItem["AlbumArtists"]:
            songIds.append(albumArtist["Id"])
        if any(item in songIds for item in userBans):
            print("{} isn't allowed in lists for {}.".format(jellyfinItem["Name"], user.name))
            allowed = False
        if albumsUsed.count(jellyfinItem.get("AlbumId", "none")) >= userLimits["sameAlbumLimit"]:
            allowed = False
        for artist in jellyfinItem["ArtistItems"]:
            if artistsUsed.count(artist["Id"]) >= userLimits["sameArtistLimit"]:
                allowed = False
        if len(tapeSongs) > (tapeSongLimit - userLimits["sameArtistLimit"]):
            allowed = False
        if allowed:
            albumsUsed.append(jellyfinItem.get("AlbumId", "none"))
            for artist in jellyfinItem["ArtistItems"]:
                artistsUsed.append(artist["Id"])
            tapeSongs.append(jellyfinItem)
    # Now we add the artist songs
    extraParams = {
        "artistIds": artistId,
        "sortBy": "PlayCount",
        "sortOrder": "Descending",
        "limit": 10,
        "includeItemTypes": "Audio"
    }
    originalArtistSongs = jellyfin.getItemBySearch(host=user.host, token=user.token, userID=user.id, extraParams=extraParams)
    firstLap = True
    random.shuffle(tapeSongs)
    for artistSong in originalArtistSongs["Items"]:
        # Respect the user's bans
        allowed = True
        songIds = []
        songIds.append(artistSong["Id"])
        songIds.append(artistSong.get("AlbumId", "none"))
        for genre in artistSong.get("GenreItems", []):
            songIds.append(genre["Id"])
        for artist in artistSong["ArtistItems"]:
            songIds.append(artist["Id"])
        for albumArtist in artistSong["AlbumArtists"]:
            songIds.append(albumArtist["Id"])
        if any(item in songIds for item in userBans):
            print("{} isn't allowed in lists for {}.".format(artistSong["Name"], user.name))
            allowed = False
        if albumsUsed.count(artistSong.get("AlbumId", "none")) >= userLimits["sameAlbumLimit"]:
            allowed = False
        if len(tapeSongs) > tapeSongLimit:
            allowed = False
        if allowed:
            albumsUsed.append(artistSong.get("AlbumId", "none"))
            if firstLap:
                tapeSongs.insert(0, artistSong)
                firstLap = False
            else:
                pos = random.randint(1, len(tapeSongs))
                tapeSongs.insert(pos, artistSong)
    if len(tapeSongs) < int(0.75 * limit):
        if len(tapeSongs) == 0:
            # I can't extend an empty list, so if instantPlaylist didn't work or only returned banned songs then I'll just grab two random songs from the selected artist.
            extraParams = {
                "includeItemTypes": "Audio",
                "artistIds": [artistId],
                "isFavorite": True
            }
            favsByArtist = jellyfin.getItemBySearch(host=user.host, token=user.token, userID=user.id, extraParams=extraParams, limit=100)
            if len(favsByArtist["Items"]) > 1:
                tapeSongs = random.sample(favsByArtist["Items"], 2)
            else:
                extraParams["isFavorite"] = False
                allByArtist = jellyfin.getItemBySearch(host=user.host, token=user.token, userID=user.id, extraParams=extraParams, limit=100)
                if len(allByArtist["Items"]) == 1:
                    tapeSongs = [allByArtist["Items"][0]]
                else:
                    tapeSongs = random.sample(allByArtist["Items"], 2)
        if len(tapeSongs) > 2:
            tapeSongs = alchemyListExension(user=user, albumsUsed=albumsUsed, artistsUsed=artistsUsed, playlistSongs=tapeSongs, userBans=userBans,limit=limit)
    return {"playlistName": playlistName, "tapeSongs": tapeSongs}

def recentsToAlchemy(user:common.UserInfo, userBans:list, userLimits:dict, limit:int):
    allRecents = jellyfin.recentPlays(host=user.host, token=user.token, userID=user.id, includePartial=True)
    addSongs = []
    subtractSongs = []
    albumsUsed = []
    artistsUsed = []
    usedSongs = []
    for song in allRecents:
        if song["Id"] not in usedSongs:
            if song["PlayBackEvent"] == "play":
                addSongs.append(song["Id"])
            else:
                subtractSongs.append(song["Id"])
            usedSongs.append(song["Id"])
    try:
        alchemySongs = similarity.alchemy(positiveIDs=addSongs, negativeIDs=subtractSongs, limit=limit)
    except Exception as e:
        print("Error: couldn't get alchemy songs\n{}".format(e))
        alchemySongs = []
    playlistSongs = []
    for song in alchemySongs:
        allowed = True
        jellyfinItem = jellyfin.item(host=user.host, token=user.token, userID=user.id, itemID=song)
        songIds = []
        songIds.append(jellyfinItem["Id"])
        songIds.append(jellyfinItem.get("AlbumId", "none"))
        for genre in jellyfinItem.get("GenreItems", []):
            songIds.append(genre["Id"])
        for artist in jellyfinItem["ArtistItems"]:
            songIds.append(artist["Id"])
        for albumArtist in jellyfinItem["AlbumArtists"]:
            songIds.append(albumArtist["Id"])
        if any(item in songIds for item in userBans):
            print("{} isn't allowed in lists for {}.".format(jellyfinItem["Name"], user.name))
            allowed = False
        if albumsUsed.count(jellyfinItem.get("AlbumId", "none")) >= userLimits["sameAlbumLimit"]:
            allowed = False
        for artist in jellyfinItem["ArtistItems"]:
            if artistsUsed.count(artist["Id"]) >= userLimits["sameArtistLimit"]:
                allowed = False
        if allowed:
            albumsUsed.append(jellyfinItem.get("AlbumId", "none"))
            for artist in jellyfinItem["ArtistItems"]:
                artistsUsed.append(artist["Id"])
            playlistSongs.append(jellyfinItem)
    if len(playlistSongs) < int(0.75 * limit) and len(playlistSongs) > 2:
        playlistSongs = alchemyListExension(user=user, albumsUsed=albumsUsed, artistsUsed=artistsUsed, playlistSongs=playlistSongs, userBans=userBans, limit=limit)
    print("Turned {} recent tracks into {} songs for {}.".format(len(allRecents), len(playlistSongs), user.name))
    random.shuffle(playlistSongs)
    return playlistSongs

def getLiveMixtapeHash(user:common.UserInfo, serverPlaylist:str, playlistSuffix:str) -> str:
    customMixtapes = common.getUserPlaylists(userID=user.id)
    customTapeNames = []
    customTapeNames.append(serverPlaylist)
    for tape in customMixtapes:
        customTapeNames.append("{}{}".format(tape.name, playlistSuffix))
    try:
        newUserPlaylists = jellyfin.getAllPlaylists(host=user.host, token=user.token, userID=user.id)
        filteredPlaylists = []
        for playlist in newUserPlaylists["Items"]:
            if playlist["Name"] not in customTapeNames:
                if playlistSuffix in playlist["Name"]:
                    filteredPlaylists.append(playlist)
        newUserPlaylists["Items"] = filteredPlaylists
        newUserPlaylists["TotalRecordCount"] = len(filteredPlaylists)
    except Exception as e:
        print("Couldn't get playlists for {}.".format(user.name))
        print(e)
        newUserPlaylists = {"Items": []}
    newPlaylistHash = hashlib.md5(json.dumps(newUserPlaylists).encode("utf-8")).hexdigest()
    return newPlaylistHash

def getDBMixtapeHash(userID):
    q = "SELECT * FROM MixtapeHash WHERE userID = ? ORDER BY timestamp DESC LIMIT 1"
    d = (userID,)
    r = db.select(query=q, datatuple=d, tableName="MixtapeHash")
    if len(r) > 0:
        return r[0]
    return {"timestamp": 0, "hash": ""}

def saveMixtapeHash(userID, hash):
    now = int(datetime.now().timestamp())
    q = "INSERT INTO MixtapeHash VALUES(?,?,?)"
    d = (now,userID,hash)
    db.insert(query=q, datatuple=d, tableName="MixtapeHash")


if os.environ["JELLY_JAMS_RADIO"] != "true":
    print("Jelly Jams Mixtapes are disabled. This job won't run")
    sys.exit(0)
else:
    print("Building Jelly Jams Mixtapes for every user")

users = common.getUsers()
tapeCount = 10
tapeSongLimit = 25
tapeExpiry = 86400 # 24hrs
playlistSuffix = os.environ["PLAYLIST_SUFFIX"]
serverPlaylistName = "{}{}".format(os.environ["SERVER_PLAYLIST"], os.environ["PLAYLIST_SUFFIX"])
for user in users:
    print("Starting mixtape job for {}.".format(user.name))
    oldMixtapeHash = getDBMixtapeHash(userID=user.id)
    currentMixtapeHash = getLiveMixtapeHash(user=user, serverPlaylist=serverPlaylistName, playlistSuffix=playlistSuffix)
    now = int(datetime.now().timestamp())
    mixtapeAge = int(now - oldMixtapeHash["timestamp"])
    rebuildTapes = False
    if mixtapeAge > tapeExpiry:
        print("The mixtapes have expired.")
        rebuildTapes = True
    if oldMixtapeHash["hash"] != currentMixtapeHash:
        print("The mixtapes didn't match the expected hash")
        rebuildTapes = True
    if rebuildTapes:
        print("Time to make new mixtapes for {}.".format(user.name))
        resetMixTapes(user=user, playlistSuffix=playlistSuffix, serverPlaylist=serverPlaylistName)
        userBans = common.getUserBans(userID=user.id)
        userLimits = common.getUserLimits(userID=user.id)
        recents = jellyfin.recentPlays(host=user.host, token=user.token, userID=user.id)
        # I don't want all the tapes to be based on the same artists so I track which
        # ones were used, and don't use them more than once.
        usedSourceBands = []
        tapesMade = 0
        tapeMethod = 3
        while tapesMade < tapeCount:
            if tapeMethod == 3:
                tapeMethod = 1
            else:
                tapeMethod = tapeMethod + 1
            print("Starting tape {} for {} using method {}.".format(tapesMade, user.name, tapeMethod))
            tapeSongs = []
            playlistName = "Mixtape {}{}".format(tapesMade, playlistSuffix)
            if tapeMethod == 1:
                # Method 1 - Take a journey from one song to another
                tapeSongs = journeyPlaylist(user=user, recents=recents, userBans=userBans, usedSourceBands=usedSourceBands, limit=tapeSongLimit, userLimits=userLimits)
                # The "source" artists are taken from the first and last songs
                if len(tapeSongs) > 0:
                    startSong = tapeSongs[0]
                    for artist in startSong["ArtistItems"]:
                        usedSourceBands.append(artist["Id"])
                    for albumArtist in startSong["AlbumArtists"]:
                        usedSourceBands.append(albumArtist["Id"])
                    endSong = tapeSongs[-1]
                    for artist in endSong["ArtistItems"]:
                        usedSourceBands.append(artist["Id"])
                    for albumArtist in endSong["AlbumArtists"]:
                        usedSourceBands.append(albumArtist["Id"])
                    if "AlbumArtist" in startSong.keys() and "AlbumArtist" in endSong.keys():
                        playlistName = "{} to {}{}".format(startSong["AlbumArtist"], endSong["AlbumArtist"], playlistSuffix)
                    else:
                        playlistName = "{} to {}{}".format(startSong["Name"], endSong["Name"], playlistSuffix)
            if tapeMethod == 2:
                # Method 2 - Make a tape based on some artist the user has
                # been listening to
                i = artistAndFriendsPlaylist(user=user, recents=recents, userBans=userBans, userLimits=userLimits, limit=tapeSongLimit, usedSourceBands=usedSourceBands)
                playlistName = i["playlistName"]
                tapeSongs = i["tapeSongs"]
            # This is a fallback option. But it's also deliberately called with tapeMethod 3
            if len(tapeSongs) == 0:
                if tapeMethod != 3:
                    print("Method {} failed. Falling back to alchemy".format(tapeMethod))
                tapeSongs = recentsToAlchemy(user=user, userBans=userBans, userLimits=userLimits, limit=tapeSongLimit)
                if len(tapeSongs) > 0:
                    playlistName = "{} Alchemy{}".format(tapeSongs[0].get("AlbumArtist", "Mystery"), playlistSuffix)
            if len(tapeSongs) > 0:
                # At this point, the tapeSongs list has the songs we need
                # and the playlist has a name.
                tapeSongIds = []
                for song in tapeSongs:
                    tapeSongIds.append(song["Id"])
                print("Setting up {} for {} with {} songs".format(playlistName, user.name, len(tapeSongIds)))
                jellyfin.playlistSetup(host=user.host, token=user.token, userID=user.id, name=playlistName, songs=tapeSongIds, verbose=False)
            else:
                print("Somehow tape {} for {} ended with 0 songs, despite my best efforts.".format(tapesMade, user.name))
            print("Done tape {} for {}.".format(tapesMade, user.name))
            tapesMade = tapesMade + 1
        # Logic end
        newPlaylistHash = getLiveMixtapeHash(user=user, serverPlaylist=serverPlaylistName, playlistSuffix=playlistSuffix)
        saveMixtapeHash(userID=user.id, hash=newPlaylistHash)
        print("Saved hash for playlists now that mixtapes for {} are built".format(user.name))
    else:
        print("Mixtapes for {} are only {}s old and they expire at {}s.".format(user.name, mixtapeAge, tapeExpiry))
print("Mixtape builder done.")
            
