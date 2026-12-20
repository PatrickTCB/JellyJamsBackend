import datetime
import requests
import sys

def quickConnectInitialize(host:str, userID:str) -> dict:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Version=\"1.x\"".format(userID)
    path = "/QuickConnect/Initiate"
    headers = {
        "Accept": "application/json",
        "Authorization": authorization
    }
    url = "{}{}".format(host, path)
    d = requests.post(url=url, headers=headers)
    return d.json()

def quickConnectCheck(host:str, secret:str):
    path = "/QuickConnect/Connect"
    headers = {
        "Accept": "application/json",
    }
    params = {
        "secret": secret
    }
    url = "{}{}".format(host, path)
    try:
        d = requests.get(url=url, headers=headers, params=params)
        if d.status_code == 200:
            resp = d.json()
            resp["Expired"] = False
            return resp
        else:
            resp = {"Authenticated": False, "Expired": True}
    except Exception as e:
        print("Error {} trying to check quick connect".format(e))
        resp = {"Authenticated": False, "Expired": True}
    return resp

def quickConnectAuthorize(host:str, secret:str, userID:str):
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Version=\"1.x\"".format(userID)
    path = "/Users/AuthenticateWithQuickConnect"
    headers = {
        "Accept": "application/json",
        "Authorization": authorization
    }
    body = {
        "secret": secret
    }
    url = "{}{}".format(host, path)
    d = requests.post(url=url, headers=headers, json=body)
    return d.json()

def credentialCheck(host:str, token:str, userID:str, verbose:bool=False) -> dict:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Users/Me".format(userID)
    headers = {
        "Authorization":authorization,
    }
    params = {
        "userId": userID
    }
    url = "{}{}".format(host, jPath)
    d = requests.get(url=url, headers=headers, params=params)
    return d.json()

def item(host:str, token:str, userID:str, itemID:str, verbose:bool=False) -> dict:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Items/{}".format(itemID)
    headers = {
        "Authorization": authorization,
    }
    url = "{}{}".format(host, jPath)
    params = {
        "userId": userID
    }
    d = requests.get(url=url, headers=headers, params=params)
    return d.json()

def getLyrics(host:str, token:str, userID:str, itemID:str, verbose:bool=False) -> dict:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Audio/{}/Lyrics".format(itemID)
    headers = {
        "Authorization": authorization,
    }
    url = "{}{}".format(host, jPath)
    d = requests.get(url=url, headers=headers)
    return d.json()

def favourites(host:str, token:str, userID:str, verbose:bool=False) -> dict:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Users/{}/Items".format(userID)
    headers = {
        "Authorization": authorization,
    }
    url = "{}{}".format(host, jPath)
    params = {
        "IncludeItemTypes": "Audio",
        "Recursive": "true",
        "IsFavorite": "true"
    }
    d = requests.get(url=url, headers=headers, params=params)
    return d.json()

def recentPlays(host:str, token:str, userID:str, limit:int=100, includePartial:bool=False, verbose:bool=False) -> list:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    q = "SELECT ROWID, * FROM PlaybackActivity WHERE UserId = '{}' AND ItemType = 'Audio' ORDER BY rowid DESC LIMIT {}".format(userID, limit)
    jPath = "/user_usage_stats/submit_custom_query"
    params = {
        "CustomQueryString": q,
        "ReplaceUserId": False
    }
    headers = {
        "Authorization": authorization,
    }
    url = "{}{}".format(host, jPath)
    d = requests.post(url=url, headers=headers, json=params)
    try:
        j = d.json()
    except Exception as e:
        print(q)
        print(d.status_code)
        print(d.text)
        print("Couldn't get playback info for {}.".format(userID))
        return []
    playList = []
    jellyfinItems = []
    for result in j["results"]:
        i = 0
        e = {}
        for line in result:
            e[j["colums"][i]] = line
            i = i + 1
        playList.append(e)
    if verbose:
        print("Got {} recent play events".format(len(playList)))
    for r in playList:
        i = item(host=host, token=token, userID=userID, itemID=r["ItemId"], verbose=verbose)
        if i.get("RunTimeTicks", 0) == 0:
            i["RunTimeTicks"] = 10000000
        songLength = int(i["RunTimeTicks"] / 10000000)
        playbackProgress = int((int(r["PlayDuration"]) / songLength) * 100)
        if playbackProgress >= 80:
            i["PlayBackEvent"] = "play"
        else:
            i["PlayBackEvent"] = "skip"
        if playbackProgress >= 80 or includePartial:
            jellyfinItems.append(i)
        else:
            if verbose:
                print("Playback progress only {}% for {}".format(playbackProgress, r["ItemName"]), end="\r")
    if verbose:
        print("Got {} tracks listened to at least 80%".format(len(jellyfinItems)))
    return jellyfinItems

def songLastPlay(host:str, token:str, userID:str, itemId:str, verbose:bool=False) -> str:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    action = "SKIP"
    q = "SELECT ROWID, * FROM PlaybackActivity WHERE UserId = '{}' AND ItemId = '{}' ORDER BY rowid DESC LIMIT 1".format(userID, itemId)
    jPath = "/user_usage_stats/submit_custom_query"
    params = {
        "CustomQueryString": q,
        "ReplaceUserId": False
    }
    headers = {
        "Authorization": authorization,
    }
    url = "{}{}".format(host, jPath)
    d = requests.post(url=url, headers=headers, json=params)
    try:
        j = d.json()
    except Exception as e:
        print(q)
        print(d.status_code)
        print(d.text)
        print("Couldn't get playback info for {} by {}.".format(itemId, userID))
        return action
    playList = []
    for result in j["results"]:
        i = 0
        e = {}
        for line in result:
            e[j["colums"][i]] = line
            i = i + 1
        playList.append(e)
    if verbose:
        print("Got {} recent play events".format(len(playList)))
    for r in playList:
        i = item(host=host, token=token, userID=userID, itemID=r["ItemId"], verbose=verbose)
        if i.get("RunTimeTicks", 0) == 0:
            i["RunTimeTicks"] = 10000000
        songLength = int(i["RunTimeTicks"] / 10000000)
        playbackProgress = int((int(r["PlayDuration"]) / songLength) * 100)
        if playbackProgress >= 80:
            action = "PLAY"
        else:
            if verbose:
                print("Playback progress only {}% for {}. That's a skip".format(playbackProgress, r["ItemName"]), end="\r")
    if verbose:
        print("Last action for this song was: {}".format(action))
    return action

def songPlayCount(host:str, token:str, userID:str, itemId:str, includePartial:bool=False, dayLimit:int=300, verbose:bool=False) -> int:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    playCount = 0
    q = "SELECT ROWID, * FROM PlaybackActivity WHERE UserId = '{}' AND ItemId = '{}' AND DateCreated >= date('now','-{} day') ORDER BY rowid DESC".format(userID, itemId, dayLimit)
    jPath = "/user_usage_stats/submit_custom_query"
    params = {
        "CustomQueryString": q,
        "ReplaceUserId": False
    }
    headers = {
        "Authorization": authorization,
    }
    url = "{}{}".format(host, jPath)
    d = requests.post(url=url, headers=headers, json=params)
    try:
        j = d.json()
    except Exception as e:
        print(q)
        print(d.status_code)
        print(d.text)
        print("Couldn't get playback info for {} by {}.".format(itemId, userID))
        return 0
    playList = []
    for result in j["results"]:
        i = 0
        e = {}
        for line in result:
            e[j["columns"][i]] = line
            i = i + 1
        playList.append(e)
    if verbose:
        print("Got {} recent play events".format(len(playList)))
    for r in playList:
        i = item(host=host, token=token, userID=userID, itemID=r["ItemId"], verbose=verbose)
        if i.get("RunTimeTicks", 0) == 0:
            i["RunTimeTicks"] = 10000000
        songLength = int(i["RunTimeTicks"] / 10000000)
        playbackProgress = int((int(r["PlayDuration"]) / songLength) * 100)
        if playbackProgress >= 80 or includePartial:
            playCount = playCount + 1
        else:
            if verbose:
                print("Playback progress only {}% for {}".format(playbackProgress, r["ItemName"]), end="\r")
    if verbose:
        print("Got {} plays listened to at least 80%".format(playCount))
    return playCount

def library(host:str, token:str, userID:str, verbose:bool=False) -> dict:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Items"
    params = {
        "userId": userID,
        "recursive": "true"
    }
    headers = {
        "Authorization": authorization
    }
    url = "{}{}".format(host, jPath)
    r = requests.get(url=url, headers=headers, params=params)
    if verbose:
        print("Received all Jellyfin Items from {}.".format(host))
    return r.json()

def getAllPlaylists(host:str, token:str, userID:str, verbose=False) -> dict:
    # https://api.jellyfin.org/#tag/Items/operation/GetItems
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Items"
    params = {
        "userId": userID,
        "recursive": "true",
        "includeItemTypes": "Playlist"
    }
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    url = "{}{}".format(host, jPath)
    r = requests.get(url=url, headers=headers, params=params)
    if r.status_code != 200:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    resp = r.json()
    audioPlaylists = []
    for playlist in resp["Items"]:
        if playlist["MediaType"] == "Audio":
            audioPlaylists.append(playlist)
    resp["Items"] = audioPlaylists
    resp["TotalRecordCount"] = len(audioPlaylists)
    return resp

def getPlaylistBySearch(host:str, token:str, userID:str, playlistName:str, limit:int=100, verbose=False) -> dict:
    # https://api.jellyfin.org/#tag/Items/operation/GetItems
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Items"
    params = {
        "userId": userID,
        "limit": "{}".format(limit),
        "recursive": "true",
        "searchTerm": playlistName,
        "includeItemTypes": "Playlist",
        "fields": "ProviderIds,Path,MediaSources,MediaStreams"
    }
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    url = "{}{}".format(host, jPath)
    r = requests.get(url=url, headers=headers, params=params)
    if r.status_code != 200:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    result = {}
    searchResults = r.json()
    if searchResults["TotalRecordCount"] > 0:
        for item in searchResults["Items"]:
            if item["Type"] == "Playlist" and playlistName == item["Name"]:
                result = item
    return result

def getItemBySearch(host:str, token:str, userID:str, searchTerm:str="", extraParams:dict={}, limit:int=100, verbose=False) -> dict:
    # https://api.jellyfin.org/#tag/Items/operation/GetItems
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Items"
    params = {
        "userId": userID,
        "limit": "{}".format(limit),
        "recursive": "true"
    }
    if searchTerm != "":
        params["searchTerm"] = searchTerm
    for k in extraParams.keys():
        params[k] = extraParams[k]
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    url = "{}{}".format(host, jPath)
    r = requests.get(url=url, headers=headers, params=params)
    if r.status_code != 200:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    return r.json()

def getSimilarArtists(host:str, token:str, userID:str, artistId:str="", limit:int=10, verbose=False) -> dict:
    # https://api.jellyfin.org/#tag/Items/operation/GetItems
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Artists/{}/Similar".format(artistId)
    params = {
        "userId": userID,
        "limit": "{}".format(limit),
        "recursive": "true"
    }
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    url = "{}{}".format(host, jPath)
    r = requests.get(url=url, headers=headers, params=params)
    if r.status_code != 200:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    return r.json()

def createPlaylist(host:str, token:str, userID:str, name:str, items:list=[], public:bool=False, editingUserIDs:list=[]):
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    userList = []
    for uID in editingUserIDs:
        d = {
            "UserId": uID,
            "CanEdit": True
        }
        userList.append(d)
    body = {
        "Name": name,
        "Ids": items,
        "UserId": userID,
        "MediaType": "Audio",
        "Users": userList,
        "IsPublic": public
    }
    jPath = "/Playlists"
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    url = "{}{}".format(host, jPath)
    r = requests.post(url=url, headers=headers, json=body)
    if r.status_code != 200:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    return r.json()

def renamePlaylist(host:str, token:str, userID:str, name:str, playlistID:str, items:list=[]) -> bool:
    editingUsers = []
    isPublic = False
    existingPermissions = getPlaylist(host=host, token=token, userID=userID, playlistID=playlistID)
    for u in existingPermissions["Shares"]:
        editingUsers.append(u)
    isPublic = existingPermissions["OpenAccess"]
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    body = {
        "Name": name,
        "UserId": userID,
        "MediaType": "Audio",
        "Users": editingUsers,
        "IsPublic": isPublic
    }
    if len(items) > 0:
        body["Ids"] = items
    jPath = "/Playlists/{}".format(playlistID)
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    url = "{}{}".format(host, jPath)
    r = requests.post(url=url, headers=headers, json=body)
    if r.status_code != 204:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
        return False
    return True

def getPlaylist(host: str, token:str, userID:str, playlistID:str):
    # https://api.jellyfin.org/#tag/Playlists/operation/GetPlaylist
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Playlists/{}".format(playlistID)
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    params = {
        "userId": userID
    }
    url = "{}{}".format(host, jPath)
    r = requests.get(url=url, headers=headers, params=params)
    if r.status_code != 200:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    return r.json()

def deletePlaylist(host: str, token:str, userID:str, playlistID:str) -> bool:
    # https://api.jellyfin.org/#tag/Library/operation/DeleteItem
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Items/{}".format(playlistID)
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    params = {
        "userId": userID
    }
    url = "{}{}".format(host, jPath)
    r = requests.delete(url=url, headers=headers, params=params)
    if r.status_code != 204:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
        return False
    return True

def addToPlaylist(host: str, token:str, name:str, itemIDs:str, userID:str, playlistID: str):
    editingUsers = []
    isPublic = False
    existingPermissions = getPlaylist(host=host, token=token, userID=userID, playlistID=playlistID)
    for u in existingPermissions["Shares"]:
        editingUsers.append(u)
    isPublic = existingPermissions["OpenAccess"]
    # https://api.jellyfin.org/#tag/Playlists/operation/RemoveItemFromPlaylist
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Playlists/{}".format(playlistID)
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    body = {
        "Name": name,
        "Ids": itemIDs,
        "UserId": userID,
        "MediaType": "Audio",
        "Users": editingUsers,
        "IsPublic": isPublic
    }
    url = "{}{}".format(host, jPath)
    r = requests.post(url=url, headers=headers, json=body)
    if r.status_code != 204:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    return r.text

def removeFromPlaylist(host: str, token:str, entryIDs: str, userID:str, playlistID: str):
    # https://api.jellyfin.org/#tag/Playlists/operation/RemoveItemFromPlaylist
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Playlists/{}/Items".format(playlistID)
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    params = {
        "entryIds": entryIDs,
        "userId": userID
    }
    url = "{}{}".format(host, jPath)
    r = requests.delete(url=url, headers=headers, params=params)
    if r.status_code != 204:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    return r.text

def playlistPermissions(host:str, token:str, userID:str, playlistID:str) -> dict:
    authorization = "MediaBrowser Client=\"Jelly Jams Backend\", Device=\"Jelly Jams Backend\", DeviceId=\"JJB-{}\", Token=\"{}\", Version=\"1.x\"".format(userID, token)
    jPath = "/Playlists/{}".format(playlistID)
    headers = {
        "Authorization": authorization,
        "Accept": "application/json"
    }
    url = "{}{}".format(host, jPath)
    r = requests.get(url=url, headers=headers)
    if r.status_code != 200:
        print("ERROR: Jellyfin response {}\n{}".format(r.status_code, r.text))
    return r.json()
    

def playlistSetup(host:str, token:str, userID:str, name:str, songs:list, public:bool=False, editingUsers:list=[], verbose:bool=False):
    # attempt to find existing list
    s = getPlaylistBySearch(host=host, token=token, userID=userID, playlistName=name, verbose=verbose)
    # Check permissions match
    permissionsMatch = True
    createFreshPlaylist = True
    if len(s.keys()) > 0:
        if len(editingUsers) > 0:
            permissions = playlistPermissions(host=host, token=token, userID=userID, playlistID=s["Id"])
            editingUsersFoundDict = {}
            for u in permissions["Shares"]:
                editingUsersFoundDict[u["UserId"]] = u["CanEdit"]
                if u["UserId"] not in editingUsers:
                    permissionsMatch = False
            for uid in editingUsers:
                if uid not in editingUsersFoundDict.keys():
                    permissionsMatch = False
                else:
                    if editingUsersFoundDict[uid]["CanEdit"] == False:
                        permissionsMatch = False
            if permissions["OpenAccess"] != public:
                permissionsMatch = False
    if len(s.keys()) > 0 and permissionsMatch:
        createFreshPlaylist = False
        existingList = getPlaylist(host=host, token=token, userID=userID, playlistID=s["Id"])
        removeFromPlaylist(host=host, token=token, playlistID=s["Id"], entryIDs=",".join(existingList["ItemIds"]), userID=userID)
        addToPlaylist(host=host, token=token, userID=userID, name=name, itemIDs=",".join(songs), playlistID=s["Id"])
    elif len(s.keys()) > 0 and permissionsMatch == False:
        deletePlaylist(host=host, token=token, userID=userID, playlistID=s["Id"])
    if createFreshPlaylist:
        eU = []
        eU.append(userID)
        for user in editingUsers:
            eU.append(user)
        createPlaylist(host=host, token=token, userID=userID, name=name, editingUserIDs=eU, public=public, items=songs)

