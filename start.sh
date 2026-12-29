#!/usr/bin/env bash
# Termux: keeps the phone awake and restarts the bot if it crashes.
cd "$(dirname "$0")" || exit 1
command -v termux-wake-lock >/dev/null && termux-wake-lock
trap 'exit 0' INT TERM
while true; do
    python bot.py
    code=$?
    # 0 = stopped by you, 2 = settings are wrong
    if [ "$code" -eq 0 ] || [ "$code" -eq 2 ]; then break; fi
    echo "বট থেমে গেছে (code $code), ৫ সেকেন্ডে আবার চালু হবে..."
    sleep 5
done
command -v termux-wake-unlock >/dev/null && termux-wake-unlock
