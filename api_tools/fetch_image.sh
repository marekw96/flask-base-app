#!/bin/bash

# Usage: ./fetch_image.sh <calendar_id> <token> [date]
# Example: ./fetch_image.sh 1 my_secret_token 2026-08

if [ "$#" -lt 2 ]; then
    echo "Usage: $0 <calendar_id> <token> [date]"
    echo "Example: $0 1 my_secret_token 2026-08"
    exit 1
fi

CAL_ID=$1
TOKEN=$2
DATE=$3

URL="http://127.0.0.1:5000/api/calendars/$CAL_ID/image"
if [ -n "$DATE" ]; then
    URL="$URL?date=$DATE"
fi

OUTPUT_FILE="calendar_$CAL_ID.png"
if [ -n "$DATE" ]; then
    OUTPUT_FILE="calendar_${CAL_ID}_${DATE}.png"
fi

echo "Fetching image from: $URL"
curl -sS -X GET "$URL" \
     -H "Authorization: Bearer $TOKEN" \
     --output "$OUTPUT_FILE"

if [ $? -eq 0 ]; then
    echo "Successfully saved image to $OUTPUT_FILE"
else
    echo "Failed to fetch image."
fi
