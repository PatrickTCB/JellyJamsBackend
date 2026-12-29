#!/bin/bash
# The similarity engine bulids vectors for every song,
# artist, and album. Then those vectors, and their 300
# closest friends are stored in the db to power smart
# playlist stuff
echo "Container started `date`"
echo "Will sleep for 2 minutes. Giving the db setup a chance to run"
sleep 120
while true; do
    echo "====="
    echo `date`
    python3 -u main.py
    echo "Sleeping for 10h"
    sleep 36000
done