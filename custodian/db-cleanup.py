from datetime import datetime

from lib import db, common, jellyfin

tablesToCleanUp = [
    {
       "tableName": "ListeningSessions",
       "ageLimit": 172800,
    }
]

for table in tablesToCleanUp:
    print("Deleting old items from {}".format(table["tableName"]))
    now = int(datetime.now().timestamp())
    cutoffTimestamp = now - table["ageLimit"]
    q = "DELETE FROM {} WHERE timestamp < ?".format(table["tableName"])
    d = (cutoffTimestamp,)
    db.delete(query=q, datatuple=d, tableName=table["tableName"])
    
# Remove vectors for items that no longer exist in Jellyfin.
users = common.getUsers()
if len(users) == 0:
    print("No users found, skipping vector cleanup")
else:
    user = users[0]
    batchSize = 200
    for vType in ["Song", "Album", "Artist"]:
        tableName = "{}Vectors".format(vType)
        vectors = common.getExistingVectors(vType=vType)
        allIDs = list(vectors.keys())
        existingIDs = set()
        for i in range(0, len(allIDs), batchSize):
            batchIDs = allIDs[i:i + batchSize]
            try:
                r = jellyfin.getItemBySearch(host=user.host, token=user.token, userID=user.id, extraParams={"ids": ",".join(batchIDs)}, limit=batchSize)
                for item in r.get("Items", []):
                    existingIDs.add(item["Id"])
            except Exception as e:
                # If Jellyfin can't be reached, assume the batch is fine
                # rather than deleting good data
                print("Error checking {} vectors: {}. Skipping batch.".format(vType, e))
                for itemID in batchIDs:
                    existingIDs.add(itemID)
        missingIDs = [itemID for itemID in allIDs if itemID not in existingIDs]
        for itemID in missingIDs:
            print("Deleting {} vector for missing item {}".format(vType, itemID))
            q = "DELETE FROM {} WHERE itemID = ?".format(tableName)
            d = (itemID,)
            db.delete(query=q, datatuple=d, tableName=tableName)
            q = "DELETE FROM Similarity WHERE itemID = ? OR neighbourID = ?"
            d = (itemID, itemID,)
            db.delete(query=q, datatuple=d, tableName="Similarity")