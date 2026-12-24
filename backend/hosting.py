"""
What is different when OPERIX runs on Vercel. That is a demo: Vercel keeps no files, so the database is made
from the starting data each time Vercel starts the backend, and changes are lost when it stops.
"""
import os
import time

ON_VERCEL = bool(os.environ.get("VERCEL"))

# Vercel cuts off every answer after 300 seconds. Ending the live stream before that lets the page reconnect cleanly.
STREAM_SECONDS = 240 if ON_VERCEL else None

if ON_VERCEL:
    # Vercel's clock runs on UTC, and it doesn't allow TZ among its settings. Without this, days and check-in times
    # would be 5.5 hours behind. Written as an offset because the time zone files may be missing there.
    os.environ["TZ"] = "IST-5:30"
    time.tzset()
