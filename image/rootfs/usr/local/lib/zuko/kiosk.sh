#!/bin/sh
# Runs inside cage: wait for the PIN screen or the application, then show it.
url=http://127.0.0.1:8000/web/
until curl -sf -o /dev/null $url; do sleep 0.5; done
exec chromium --kiosk --incognito --ozone-platform=wayland --no-first-run --noerrdialogs \
    --disable-infobars --disable-pinch --overscroll-history-navigation=0 --disable-features=Translate \
    --user-data-dir=/run/kiosk/profile --disk-cache-size=1 $url
