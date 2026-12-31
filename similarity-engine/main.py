import json
import librosa
import math
import numpy
import os
import requests
import soundfile
import subprocess
import sys
import tempfile
import time
import traceback

from datetime import datetime
from typing import Literal
from pathlib import Path

from lib import db, jellyfin, common

batchQueries = []

def rebuildNeighbours(vType: Literal["Song", "Album", "Artist"], k:int=100) -> None:
    vectors = common.getExistingVectors(vType=vType)
    itemIDs = list(vectors.keys())
    lengths = {}
    for itemID in itemIDs:
        length = len(vectors[itemID]["vector"])
        lengths[length] = lengths.get(length, 0) + 1
    if len(lengths) == 0:
        return
    dimensions = max(lengths, key=lengths.get) #type: ignore
    itemIDs = [itemID for itemID in itemIDs if len(vectors[itemID]["vector"]) == dimensions]
    n = len(itemIDs)
    if n < 2:
        print("Not enough {} vectors to build neighbours".format(vType))
        return
    k = min(k, n - 1)
    mat = numpy.array([vectors[itemID]["vector"] for itemID in itemIDs], dtype=numpy.float32)
    norms = numpy.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    mat = mat / norms
    # Flag metadata, precomputed once per item
    albumIDs = []
    artistSets = []
    for itemID in itemIDs:
        row = vectors[itemID]
        albumIDs.append(row.get("albumID") or "unknown")
        artistSets.append(set((row.get("artistID") or "unknown").split("-")))
    now = int(datetime.now().timestamp())
    # Clear this type's old rows (itemIDs never collide across types)
    db.delete(query="DELETE FROM Similarity WHERE itemID IN (SELECT itemID FROM {}Vectors)".format(vType), datatuple=(), tableName="Similarity")
    # Score in ~64MB blocks so small machines don't swap
    blockRows = max(1, int(64 * 1024 * 1024 / (n * 4)))
    pendingQueries = []
    print("Building top-{} neighbours for {} {}s".format(k, n, vType))
    for start in range(0, n, blockRows):
        scores = mat[start:start + blockRows] @ mat.T
        for i in range(scores.shape[0]):
            row = scores[i]
            row[start + i] = -2.0  # drop self (cosine range is -1..1)
            idx = numpy.argpartition(-row, k)[:k]
            idx = idx[numpy.argsort(-row[idx])]
            itemID = itemIDs[start + i]
            for j in idx:
                sameAlbum = False
                sameArtist = False
                if vType == "Song":
                    sameAlbum = albumIDs[start + i] == albumIDs[j] and albumIDs[start + i] != "unknown"
                    sameArtist = bool(artistSets[start + i] & artistSets[j])
                elif vType == "Album":
                    sameArtist = bool(artistSets[start + i] & artistSets[j])
                insertQuery = db.BatchQuery()
                insertQuery.query = "INSERT INTO Similarity VALUES(?,?,?,?,?,?)"
                insertQuery.dataTuple = (itemID, itemIDs[j], float(row[j]), sameArtist, sameAlbum, now)
                pendingQueries.append(insertQuery)
            if len(pendingQueries) >= 10000:
                db.batchJob(queries=pendingQueries, tableName="Similarity")
                pendingQueries = []
    if len(pendingQueries) > 0:
        db.batchJob(queries=pendingQueries, tableName="Similarity")
    print("Done: {} {} neighbour rows written".format(n * k, vType))

def averageVectors(vectors:list) -> list:
    if len(vectors) == 0:
        return []
    dimensions = len(vectors[0])
    usable = []
    for vector in vectors:
        if len(vector) != dimensions:
            print("Skipping vector with {} dimensions, expected {}".format(len(vector), dimensions))
            continue
        normalizedVector = common.vectorNormalize(vector)
        usable.append(normalizedVector)
    if len(usable) == 0:
        return []
    totals = [sum(column) for column in zip(*usable)]
    return [x / len(usable) for x in totals]

def probeFormat(audioPath:str) -> str:
    # What the bytes on disk actually are, for error messages.
    command = ["ffprobe", "-v", "error", "-show_entries", "format=format_name", "-of", "csv=p=0", audioPath]
    result = subprocess.run(command, capture_output=True, timeout=60)
    if result.returncode != 0:
        return ""
    return result.stdout.decode().strip().strip('"')

def probeDuration(audioPath:str) -> float:
    # Real length of the bytes on disk. Jellyfin's RunTimeTicks can be stale
    # or estimated, which misplaces chunks or seeks them past the end.
    command = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", audioPath]
    result = subprocess.run(command, capture_output=True, timeout=60)
    if result.returncode != 0:
        return 0.0
    try:
        return float(result.stdout.decode().strip())
    except ValueError:
        return 0.0

def ensureOpenable(audioPath:str, itemID:str) -> bool:
    try:
        with soundfile.SoundFile(audioPath):
            pass
        return True
    except Exception:
        pass
    transcodePath = audioPath + ".transcode.flac"
    try:
        formatName = probeFormat(audioPath=audioPath)
        command = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", audioPath, "-c:a", "flac", "-f", "flac", transcodePath]
        result = subprocess.run(command, capture_output=True, timeout=300)
        if result.returncode != 0:
            print("Error transcoding {} (detected format: {}): {}".format(itemID, formatName or "unreadable", result.stderr.decode().strip()))
            return False
        os.replace(transcodePath, audioPath)
        return True
    finally:
        if os.path.exists(transcodePath):
            os.unlink(transcodePath)

def downloadAudio(host:str, token:str, userID:str, itemID:str, outputPath:str) -> bool:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Audio/{}/stream".format(itemID)
    headers = {
        "Authorization": authorization
    }
    params = {
        "userId": userID,
        "static": "true"
    }
    url = "{}{}".format(host, jPath)
    try:
        r = requests.get(url=url, headers=headers, params=params, stream=True, timeout=60)
        if r.status_code != 200:
            print("ERROR: Jellyfin stream response {} for {}".format(r.status_code, itemID))
            return False
        with open(outputPath, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                f.write(chunk)
        return ensureOpenable(audioPath=outputPath, itemID=itemID)
    except Exception as e:
        print("Error downloading {}: {}".format(itemID, e))
        return False


def planChunks(trackDuration:float) -> list:
    chunkLength = 40.0
    chunks = []
    if trackDuration > 0:
        candidateOffsets = [
            0.05 * trackDuration,
            0.5 * trackDuration - chunkLength / 2,
            0.95 * trackDuration - chunkLength
        ]
        previousEnd = 0.0
        for offset in candidateOffsets:
            if offset < previousEnd or offset + chunkLength > trackDuration:
                chunks = []
                break
            chunks.append((offset, chunkLength))
            previousEnd = offset + chunkLength
    if len(chunks) == 0:
        chunks = [(0.0, 120.0)]
    return chunks

def extractFeatures(audioPath:str, dimensions:int, trackDuration:float, label:str) -> list:
    sampleRate = 22050
    fmin = 160.0
    maxFftBins = 1025
    maxContrastRows = math.floor(math.log2((sampleRate / 2) / fmin)) + 1
    scalarCount = 5
    tonnetzCount = max(1, min(6, round(dimensions * 6 / 56)))
    contrastCount = max(2, min(maxContrastRows, round(dimensions * 7 / 56)))
    mfccCount = max(1, min(maxFftBins, round(dimensions * 13 / 56)))
    chromaCount = dimensions - (2 * mfccCount) - contrastCount - tonnetzCount - scalarCount
    while chromaCount < 1 and mfccCount > 1:
        mfccCount = mfccCount - 1
        chromaCount = chromaCount + 2
    if chromaCount > maxFftBins:
        # Huge requests: hand the overflow to MFCC, chroma takes what's left
        overflow = chromaCount - maxFftBins
        mfccCount = min(maxFftBins, mfccCount + (overflow + 1) // 2)
        chromaCount = dimensions - (2 * mfccCount) - contrastCount - tonnetzCount - scalarCount
    chromaCount = max(1, min(maxFftBins, chromaCount))
    totals = None
    usedChunks = 0
    for offset, length in planChunks(trackDuration=trackDuration):
        try:
            y, sr = librosa.load(audioPath, sr=sampleRate, mono=True, offset=offset, duration=length)
            if len(y) == 0:
                continue
            mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=mfccCount, n_mels=max(128, mfccCount))
            mfccMean = numpy.mean(mfcc, axis=1)
            mfccStd = numpy.std(mfcc, axis=1)
            chroma = librosa.feature.chroma_stft(y=y, sr=sr, n_chroma=chromaCount)
            chromaMean = numpy.mean(chroma, axis=1)
            contrast = librosa.feature.spectral_contrast(y=y, sr=sr, fmin=fmin, n_bands=contrastCount - 1)
            contrastMean = numpy.mean(contrast, axis=1)
            if numpy.isnan(contrastMean).any():
                print("WARNING: NaN in contrast bands for {} - fmin/n_bands exceed Nyquist".format(label))
            tonnetz = librosa.feature.tonnetz(y=y, sr=sr)
            tonnetzMean = numpy.mean(tonnetz, axis=1)[:tonnetzCount]
            tempo = librosa.feature.tempo(y=y, sr=sr)[0]
            zcrMean = numpy.mean(librosa.feature.zero_crossing_rate(y))
            rolloffMean = numpy.mean(librosa.feature.spectral_rolloff(y=y, sr=sr))
            centroidMean = numpy.mean(librosa.feature.spectral_centroid(y=y, sr=sr))
            bandwidthMean = numpy.mean(librosa.feature.spectral_bandwidth(y=y, sr=sr))
            vector = []
            vector.extend(mfccMean.tolist())
            vector.extend(mfccStd.tolist())
            vector.extend(chromaMean.tolist())
            vector.extend(contrastMean.tolist())
            vector.extend(tonnetzMean.tolist())
            vector.append(float(tempo))
            vector.append(float(zcrMean))
            vector.append(float(rolloffMean))
            vector.append(float(centroidMean))
            vector.append(float(bandwidthMean))
            if len(vector) != dimensions:
                print("Requested {} dimensions but built {} (FFT-bin cap) for {}, skipping chunk".format(dimensions, len(vector), label))
                continue
            if totals is None:
                totals = numpy.zeros(dimensions)
            totals += numpy.array(vector)
            usedChunks = usedChunks + 1
        except Exception as e:
            print("Error extracting features from {}: {}".format(label, e))
            traceback.print_exc()
    if usedChunks == 0:
        return []
    return [float(x) for x in totals / usedChunks]

def getSongVectorsByAlbum(albumID:str) -> dict:
    tableName = "{}Vectors".format("Song")
    q = "SELECT * FROM {} WHERE albumID = ?".format(tableName)
    d = (albumID,)
    r = db.select(query=q, datatuple=d, tableName=tableName)
    vectors = {}
    for row in r:
        row["vector"] = json.loads(row["vector"])
        vectors[row["itemID"]] = row
    return vectors

def getSongVectorsByArtist(artistID:str) -> dict:
    tableName = "{}Vectors".format("Song")
    q = "SELECT * FROM {} WHERE artistID LIKE ?".format(tableName)
    d = ("%{}%".format(artistID),)
    r = db.select(query=q, datatuple=d, tableName=tableName)
    vectors = {}
    for row in r:
        row["vector"] = json.loads(row["vector"])
        vectors[row["itemID"]] = row
    return vectors
    
def storeSongVector(item:dict, vector:list) -> None:
    global batchQueries
    tableName = "SongVectors"
    # AlbumId/ArtistItems/AlbumArtists are optional in Jellyfin: treat
    # missing, null and empty values all as "unknown"
    albumID = item.get("AlbumId") or "unknown"
    artistID = "unknown"
    artistIDList = []
    allArtists = (item.get("ArtistItems") or []) + (item.get("AlbumArtists") or [])
    for artist in allArtists:
        artistItemID = artist.get("Id")
        if artistItemID:
            artistIDList.append(artistItemID)
    if len(artistIDList) > 0:
        artistID = "-".join(artistIDList)
    else:
        print("Couldn't find any artists for {} on {} by {}".format(item["Name"], item.get("Album") or "", item.get("AlbumArtist") or ""))
    q = "DELETE FROM {} WHERE itemID = ?".format(tableName)
    d = (item["Id"],)
    deleteBatchQuery = db.BatchQuery()
    deleteBatchQuery.query = q
    deleteBatchQuery.dataTuple = d
    batchQueries.append(deleteBatchQuery)
    q = "INSERT INTO {} VALUES(?,?,?,?,?)".format(tableName)
    d = (item["Id"], artistID, albumID, json.dumps(vector), int(datetime.now().timestamp()))
    insertQuery = db.BatchQuery()
    insertQuery.query = q
    insertQuery.dataTuple = d
    batchQueries.append(insertQuery)

def storeAlbumVector(itemID:str, artistID:str, vector:list) ->None:
    global batchQueries
    tableName = "{}Vectors".format("Album")
    dq = "DELETE FROM {} WHERE itemID = ?".format(tableName)
    dd = (itemID,)
    deleteQuery = db.BatchQuery()
    deleteQuery.query = dq
    deleteQuery.dataTuple = dd
    batchQueries.append(deleteQuery)
    q = "INSERT INTO {} VALUES(?,?,?,?)".format(tableName)
    d = (itemID,artistID,json.dumps(vector),int(datetime.now().timestamp()),)
    insertQuery = db.BatchQuery()
    insertQuery.query = q
    insertQuery.dataTuple = d
    batchQueries.append(insertQuery)
    
def storeArtistVector(itemID:str, vector:list) ->None:
    global batchQueries
    tableName = "{}Vectors".format("Artist")
    dq = "DELETE FROM {} WHERE itemID = ?".format(tableName)
    dd = (itemID,)
    deleteQuery = db.BatchQuery()
    deleteQuery.query = dq
    deleteQuery.dataTuple = dd
    batchQueries.append(deleteQuery)
    q = "INSERT INTO {} VALUES(?,?,?)".format(tableName)
    d = (itemID,json.dumps(vector),int(datetime.now().timestamp()),)
    insertQuery = db.BatchQuery()
    insertQuery.query = q
    insertQuery.dataTuple = d
    batchQueries.append(insertQuery)

def analyzeUser(userInfo:common.UserInfo, similarityDimensions:int, verbose:bool=False) -> dict:
    startTime = int(datetime.now().timestamp())
    print("Analyzing library for {}...".format(userInfo.name))
    existingVectors = common.getExistingVectors(vType="Song")
    print("Found {} existing song vectors".format(len(existingVectors)))
    extraParams = {
        "includeItemTypes": "Audio",
        "recursive": "true"
    }
    allSongs = jellyfin.getItemBySearch(host=userInfo.host, token=userInfo.token, userID=userInfo.id, extraParams=extraParams, limit=100000)
    songs = allSongs.get("Items", [])
    print("Found {} songs in library for {}".format(len(songs), userInfo.name))
    analyzed = 0
    skipped = 0
    failed = 0
    for song in songs:
        itemID = song["Id"]
        if itemID in existingVectors.keys():
            skipped = skipped + 1
            continue
        songName = song.get("Name", "Unknown")
        if verbose:
            print("Analyzing: {}".format(songName))
        tmpPath = ""
        try:
            with tempfile.NamedTemporaryFile(delete=False) as tmp:
                tmpPath = tmp.name
            downloaded = downloadAudio(host=userInfo.host, token=userInfo.token, userID=userInfo.id, itemID=itemID, outputPath=tmpPath)
            if not downloaded:
                print("Download failed for {} ({})".format(songName, itemID))
                failed = failed + 1
                continue
            trackDuration = probeDuration(audioPath=tmpPath)
            if trackDuration <= 0:
                trackDuration = (song.get("RunTimeTicks") or 0) / 10000000.0
            vector = extractFeatures(audioPath=tmpPath, dimensions=similarityDimensions, trackDuration=trackDuration, label=songName)
            if len(vector) == 0:
                print("Feature extraction failed for {} ({})".format(songName, itemID))
                failed = failed + 1
                continue
            storeSongVector(item=song, vector=vector)
            analyzed = analyzed + 1
            if analyzed % 10 == 0:
                timeNow = int(datetime.now().timestamp())
                timeSoFar = timeNow - startTime
                secondsPerSong = int(timeSoFar / analyzed)
                secondsRemaining = int((len(songs) - analyzed) * secondsPerSong)
                timeRemainingUnit = "seconds"
                timeRemainingInt = secondsRemaining
                if timeRemainingInt > 180:
                    timeRemainingUnit = "minutes"
                    timeRemainingInt = int(secondsRemaining / 60)
                    if timeRemainingInt > 100:
                        timeRemainingUnit = "hours"
                        timeRemainingInt = int((secondsRemaining / 60) / 60)
                print("Analyzed {} songs for {}. About {} {} remaining...".format(analyzed, userInfo.name, timeRemainingInt, timeRemainingUnit))
        except Exception as e:
            print("Error analyzing {}: {}".format(songName, e))
            failed = failed + 1
        finally:
            if tmpPath != "" and os.path.exists(tmpPath):
                os.unlink(tmpPath)
    global batchQueries
    db.batchJob(queries=batchQueries, tableName="SongVectors")
    batchQueries = []
    result = {
        "userID": userInfo.id,
        "userName": userInfo.name,
        "total": len(songs),
        "analyzed": analyzed,
        "skipped": skipped,
        "failed": failed
    }
    print("Done with {}: {} analyzed, {} skipped, {} failed out of {}".format(userInfo.name, analyzed, skipped, failed, len(songs)))
    return result


triggerFile = "/data/wipe-similarity"
waitForDelete = Path(triggerFile).is_file()
didDelete = False
while waitForDelete:
    didDelete = True
    print("Trigger file is present which means data is being wiped. Waiting...")
    time.sleep(30)
    waitForDelete = Path(triggerFile).is_file()

if didDelete:
    print("Starting fresh similarity engine run after previous data was deleted.")

users = common.getUsers()
if len(users) > 0:
    user = users[0]
else:
    print("So far nobody has signed up. At least one user needs to sign up before the cache can be populated.")
    sys.exit(1)

gotNewSongs = False
similarityDimensions = int(os.environ["SIMILARITY_DIMENSIONS"])
# Check for previously crashed analyzer step.
lastAnalyzerStatus = common.getAnalyzerStatus(job="Analysis")
if lastAnalyzerStatus != None:
    if lastAnalyzerStatus.running == True:
        # No clean exist would leave this as 'true'
        # So encountering 'true' here means the last
        # run crashed and I should rebuild as much as
        # possible
        gotNewSongs = True
    
tableName = "AnalyzerStatus"
now = int(datetime.now().timestamp())
q = "INSERT INTO {} VALUES(?,?,?)".format(tableName)
d = (True, "Analysis", now)
db.insert(query=q, datatuple=d, tableName=tableName)

for user in users:
    print("Starting Analysis job with user id {}.".format(user.id))
    # Analyze Songs
    iv = common.getExistingVectors(vType="Song")
    startingVectors = len(iv.keys())
    print("{} vectors currently exist for user id {}".format(startingVectors, user.id))
    analyzeUser(userInfo=user, similarityDimensions=similarityDimensions, verbose=False)
    songVectors = common.getExistingVectors(vType="Song")
    endingVectors = len(songVectors.keys())
    if gotNewSongs == False:
        gotNewSongs = bool(endingVectors > startingVectors)
    # Analyze Albums
    # chcek that batchQueries has been reset to 0
    if len(batchQueries) > 0:
        print("Error: batchQueries had {} items when 0 are expected before album analysis is done")
        sys.exit(3)
    albumVectors = common.getExistingVectors(vType="Album")
    for songID in songVectors.keys():
        song = songVectors[songID]
        rebuildAlbumVectors = False
        albumID = song["albumID"]
        if albumID not in albumVectors.keys():
            rebuildAlbumVectors = True
        else:
            currentAlbumVectors = albumVectors[song["albumID"]]
            if song["timestamp"] > currentAlbumVectors["timestamp"]:
                rebuildAlbumVectors = True
        if rebuildAlbumVectors:
            albumSongs = getSongVectorsByAlbum(albumID=song["albumID"])
            albumSongVectors = []
            albumArtistsList = []
            for albumSongID in albumSongs.keys():
                albumSong = albumSongs[albumSongID]
                albumSongVectors.append(albumSong["vector"])
                albumSongArtistsList = albumSong["artistID"].split("-")
                for albumSongArtistID in albumSongArtistsList:
                    if albumSongArtistID not in albumArtistsList:
                        albumArtistsList.append(albumSongArtistID)
            albumArtist = "-".join(albumArtistsList)
            albumVector = averageVectors(albumSongVectors)
            storeAlbumVector(itemID=albumID, artistID=albumArtist, vector=albumVector)
    if len(batchQueries) > 0:
        print("Running {} db queries in order to update album vectors".format(len(batchQueries)))
        db.batchJob(queries=batchQueries, tableName="AlbumVectors")
        batchQueries = []
    # Analyze Artists
    if len(batchQueries) > 0:
        print("Error: batchQueries had {} items when 0 are expected before artist analysis is done")
        sys.exit(3)
    artistVectors = common.getExistingVectors(vType="Artist")
    for songID in songVectors.keys():
        song = songVectors[songID]
        for artistID in song["artistID"].split("-"):
            rebuildArtistVectors = False
            if artistID not in artistVectors.keys():
                rebuildArtistVectors = True
            else:
                currentArtistVectors = artistVectors[artistID]
                if song["timestamp"] > currentArtistVectors["timestamp"]:
                    rebuildArtistVectors = True
            if rebuildArtistVectors:
                artistSongs = getSongVectorsByArtist(artistID=artistID)
                artistSongVectors = []
                for artistSongID in artistSongs:
                    artistSong = artistSongs[artistSongID]
                    artistSongVectors.append(artistSong["vector"])
                artistVector = averageVectors(artistSongVectors)
                storeArtistVector(itemID=artistID, vector=artistVector)
    if len(batchQueries) > 0:
        print("Running {} db queries in order to update artist vectors")
        db.batchJob(queries=batchQueries, tableName="ArtistVectors")
        batchQueries = []
now = int(datetime.now().timestamp())
nd = (False, "Analysis", now,)
db.insert(query=q, datatuple=nd, tableName=tableName)

print("===\nAnalysis done for all users")
# Check for previously crashed analyzer step.
lastAnalyzerStatus = common.getAnalyzerStatus(job="Neighbours")
if lastAnalyzerStatus != None:
    if lastAnalyzerStatus.running == True:
        # No clean exist would leave this as 'true'
        # So encountering 'true' here means the last
        # run crashed and I should rebuild as much as
        # possible
        gotNewSongs = True
if gotNewSongs:
    print("New vectors detected. Rebuilding nearest neighbours.")
    db.insert(query="INSERT INTO AnalyzerStatus VALUES(?,?,?)", datatuple=(True, "Neighbours", int(datetime.now().timestamp())), tableName="AnalyzerStatus")
    rebuildNeighbours(vType="Song", k=300)
    rebuildNeighbours(vType="Album", k=300)
    rebuildNeighbours(vType="Artist", k=300)
    db.insert(query="INSERT INTO AnalyzerStatus VALUES(?,?,?)", datatuple=(False, "Neighbours", int(datetime.now().timestamp())), tableName="AnalyzerStatus")
