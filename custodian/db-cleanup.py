from datetime import datetime

from lib import db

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