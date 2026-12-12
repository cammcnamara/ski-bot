# Ski Bot

## Goal
A personal website, added to my iPhone home screen, that tells me
whether and where to ski this weekend: Stevens, Crystal or Snoqualmie.

## Features
- One card per resort: score, forecast snow, road status, camera snapshot
- Separate scores for Saturday and Sunday
- summary.txt that an iPhone Shortcut fetches Thursday evening and
  sends to me as a text I can forward

## Stack
- Python script that writes data.json and summary.txt
- Static HTML/CSS/JS site on GitHub Pages (no server, no native app)
- GitHub Actions runs the script every few hours and redeploys

## Data
- National Weather Service API (snow, temperature, wind); needs a User-Agent
- WSDOT Traveler API (pass conditions, highway alerts, cameras).
  Key is in the WSDOT_KEY env var / GitHub secret
- Crystal: use SR 410 alerts, since it has no matching pass report

## Scoring (starting guess, keep weights easy to tune)
+ forecast snow
- strong wind, above-freezing temps (rain), weekend crowds
- closed road: mark the resort "unreachable" instead of ranking it

## Rules
- Never commit keys or put them in front-end code
- Link to resort webcam pages; don't scrape them
- Show "last updated" and flag missing or stale data

## How to work with me
Build in small steps, explain key decisions, and wait for my OK
before moving to the next step.

## Step 1
Get the Python script producing data.json from NWS only. Print the
results so I can check them against resort snow reports.
