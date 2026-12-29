import heapq
import math

from datetime import datetime

from lib import db, common, jellyfin

def alchemy(positiveIDs:list, negativeIDs:list, limit:int=10) -> list:
    songVectors = common.getExistingVectors(vType="Song")
    ids = positiveIDs + negativeIDs
    if len(ids) == 0:
        return []
    if len(songVectors) == 0:
        print("Looks like there hasn't been any vector analysis done yet.\nAlchemy is currently impossible")
        return []
    q = [0.0] * len(songVectors[ids[0]]["vector"])
    for itemID in positiveIDs:
        if itemID in songVectors:
            vector = common.vectorNormalize(vector=songVectors[itemID]["vector"])   # raw -> unit, equal vote
            q = [x + y for x, y in zip(q, vector)]
    for itemID in negativeIDs:
        if itemID in songVectors:
            vector = common.vectorNormalize(vector=songVectors[itemID]["vector"])
            q = [x - y for x, y in zip(q, vector)]
    norm = math.sqrt(sum(x * x for x in q))
    if norm < 0.05 * len(ids):
        print("alchemy: examples cancel out; no meaningful blend possible")
        return []
    scored = []
    for itemID in songVectors:
        vector = songVectors[itemID]["vector"]
        if itemID in positiveIDs or itemID in negativeIDs:
            continue
        score = common.cosineSimilarity(q, vector)   # one cosine per song
        scored.append({"itemID": itemID, "score": score})
    scored.sort(key=lambda x: x["score"], reverse=True)  # highest = most similar
    songIds = []
    for s in scored[:limit]:
        songIds.append(s["itemID"])
    return songIds

def getNeighbours(itemID:str, allowSameArtist:bool, allowSameAlbum:bool, limit:int=100) -> dict[str, float]:
    q = "SELECT neighbourID, score FROM Similarity WHERE itemID = ? AND (sameArtist = 0 OR ? = 1) AND (sameAlbum = 0 OR ? = 1) ORDER BY score DESC LIMIT ?"
    d = (itemID, allowSameArtist, allowSameAlbum, limit)
    r = db.select(query=q, datatuple=d, tableName="Similarity")
    scoreDict = {}
    for row in r:
        scoreDict[row["neighbourID"]] = row["score"]
    return scoreDict

def getSingleItemScores(itemID:str, allowSameArtist:bool, allowSameAlbum:bool, limit:int=100) -> dict[str, float]:
    return getNeighbours(itemID=itemID, allowSameArtist=allowSameArtist, allowSameAlbum=allowSameAlbum, limit=limit)

def getMiddleSong(id1:str, id2:str, allowSameArtist:bool, allowSameAlbum:bool) -> str | None:
    try:
        limit = 300
        id1Dict = getSingleItemScores(itemID=id1, allowSameArtist=allowSameArtist, allowSameAlbum=allowSameAlbum,limit=limit)
        id2Dict = getSingleItemScores(itemID=id2, allowSameArtist=allowSameArtist, allowSameAlbum=allowSameAlbum, limit=limit)
        combinedDict: dict[str, float] = {}
        for songId in id1Dict:
            if songId in id2Dict:
                combinedDict[songId] = float(id2Dict[songId] + id1Dict[songId])
        middleSong = max(combinedDict, key=combinedDict.get) # type: ignore
        return middleSong
    except Exception as e:
        print("Couldn't get song in between {} and {}.\n{}".format(id1, id2, e))
        analyzerStatus = common.getAnalyzerStatus()
        if analyzerStatus != None:
            print("Current analyzer job running {}.".format(analyzerStatus.running))
            if analyzerStatus.running:
                print("Job name: {}\nStarted: {}".format(analyzerStatus.job, analyzerStatus.timestamp))
        return None
        

def items(itemID:str, sameAlbum:bool, sameArtist:bool, limit:int=10) -> dict:
    # Same behaviour as before for the current False/False callers: the
    # flags must be 0. A future True caller would now mean "no filter".
    return getNeighbours(itemID=itemID, allowSameArtist=sameArtist, allowSameAlbum=sameAlbum, limit=limit)

def songJourney(startItem:dict, endItem:dict, allowSameAlbum:bool, allowSameArtist:bool, limit:int=10) -> list:
    songVectors = common.getExistingVectors(vType="Song")
    if startItem["Id"] not in songVectors.keys() or endItem["Id"] not in songVectors.keys():
        print("Could not build journey from {} by {} to {} by {} as one or both lack analysis vectors to compare.".format(startItem["Name"], startItem.get("Artist", "unknown"), endItem["Name"], endItem.get("Artist", "unknown")))
        return []
    songs = []
    startTime = int(datetime.now().timestamp())
    # Add the first song
    songs.append(startItem["Id"])
    # Add the final song
    songs.append(endItem["Id"])
    timeout = False
    timeLimit = 3600
    usedMiddles = []
    while len(songs) < limit and timeout == False:
        # Iterate through each pair of songs in the list and 
        # get the song in the middle
        newSongs = []
        for a, b in zip(songs, songs[1:]):   # each adjacent pair
            newSongs.append(a)
            middleSong = getMiddleSong(id1=a, id2=b, allowSameArtist=allowSameArtist, allowSameAlbum=allowSameAlbum)
            if middleSong != None and middleSong not in usedMiddles and middleSong not in songs:
                newSongs.append(middleSong)
                usedMiddles.append(middleSong)
        # Append the final song once per pass, so every existing song is
        # kept exactly once and the list can only grow
        newSongs.append(songs[-1])
        if len(newSongs) == len(songs):
            # No pair found a new middle, so no further progress is possible
            print("No more middle songs found for the journey from {} by {} to {} by {} - returning the {} songs I have.".format(startItem["Name"], startItem.get("Artist", "unknown"), endItem["Name"], endItem.get("Artist", "unknown"), len(songs)))
            break
        songs = newSongs
        # Check timeout
        now = int(datetime.now().timestamp())
        if (now - startTime) > timeLimit:
            print("Attempting to build a journey from {} by {} to {} by {} timed out after {}s.\nReturning the {} songs I've got instead of the {} songs that were requested.".format(startItem["Name"], startItem.get("Artist", "unknown"), endItem["Name"], endItem.get("Artist", "unknown"), timeLimit, len(songs), limit))
            timeout = True
    return songs

def fingerprint(user:common.UserInfo, limit:int=10):
    try:
        recents = jellyfin.recentPlays(host=user.host, token=user.token, userID=user.id, limit=500)
        recentPlaysDict = {}
        skipList = []
        print("Got {} recents".format(len(recents)))
        for recentSong in recents:
            if recentSong["Id"] not in recentPlaysDict:
                playCount = jellyfin.songPlayCount(host=user.host, token=user.token, userID=user.id, includePartial=False, dayLimit=300, itemId=recentSong["Id"])
                recentPlaysDict[recentSong["Id"]] = playCount
                lastAction = jellyfin.songLastPlay(host=user.host, token=user.token, userID=user.id, itemId=recentSong["Id"])
                if lastAction != "PLAY":
                    skipList.append(recentSong["Id"])
        halfCount = int(len(recentPlaysDict.keys()) / 2)
        topRecents = heapq.nlargest(halfCount, recentPlaysDict, key=recentPlaysDict.get) #type: ignore
        alchemySubtract = []
        for songId in skipList:
            if songId not in topRecents:
                alchemySubtract.append(songId)
        songList = alchemy(positiveIDs=topRecents, negativeIDs=alchemySubtract, limit=limit)
        return songList
    except Exception as e:
        print("Couldn't get fingerprint\n{}\nSometimes this can be the case because the user ({}) is not an admin and therefore the script cannot build anything fro the playback history".format(e, user.name))
        return []