# poe_leveling

A leveling helper for **Path of Exile 1**: an on-screen guide that tells you what to do next, and an arrow that shows you where to go. The arrow learns from your own runs and, if you agree, from other players' runs.

**[Download the latest release](https://github.com/manaccac/poe_leveling/releases/latest)** (Windows)

## Install

1. Download `PoELeveling.zip` from the release page.
2. Unzip the whole folder (keep `app` and `_internal` next to the exe).
3. Start the game, then run `PoELeveling.exe`. Windows may warn that the app is unknown because it is not signed: click **More info**, then **Run anyway**.

**Requirements:** game client in English, windowed fullscreen. The screen size (1080p, 1440p, 4K, 16:10, 21:9) is detected automatically.

**Language:** the tool starts in French. To switch, open the guide menu **☰** and choose the interface language (English, Spanish or French).

## Game settings (required for the arrow)

In the game, open **Options**, section **Map**:

| Setting | Value |
|---|---|
| Show Corner Map | checked |
| Auto-Center Map | checked |
| Landscape Transparency | all the way left |
| Map Transparency | all the way right |
| Map Zoom | all the way left |

![Map settings](reglages-map.png)

Keep the large map displayed (**Tab**): this is what the arrow reads. If a setting is wrong, the arrow tells you and records nothing.

## How it works

### 1. The guide

<img src="docs/guide.png" alt="The guide panel" width="375">

It follows the zones you enter (read from the game's log file) and shows what to do here, what comes next, the quest passives you have, and tips for the gear you need. It can also import a Path of Building build to tell you when to get your gems.

### 2. The arrow

The arrow compares the map you are uncovering with known zone layouts and earlier runs, then points to where you need to go: the exit, the waypoint or the boss. When it is not sure, it says so.

The arrow circles your character like a compass.

<img src="docs/arrow-mud-flats.png" alt="The arrow in The Mud Flats" width="520">

<img src="docs/arrow-caverns.png" alt="The arrow with its caption" width="420">

*Green means sure, orange means maybe. Screenshots show the French interface.*

### 3. It learns

Each campaign zone you cross is saved as a new plan: the shape of the map, your path, the doors and the boss positions. The next time a similar layout shows up, the arrow can use it.

### Rush mode

Menu **☰** → **Rush mode: shortest path** removes side objectives, trials and labs, so you only do what moves you forward. You miss passives, gems and ascendancy: use it for a throwaway character, for example to collect map data. Only act 1 has been checked on a real run; tell us if a door is closed in a later act.

## Controls

- **F8**: lock or unlock the guide, to move it
- **F9**: change the guide size (detailed, compact, mini)
- **F10**: close the arrow
- **Close everything**: right-click the PoE Leveling icon near the clock (often in the hidden icons, **^**)

## What is shared

Nothing without your consent, asked at first launch (menu **☰** → **Share my runs**). If you say yes: the shape of campaign zones, your path, doors and boss positions, and the arrows the tool showed you, with the date and hour of the run. These arrows appear without any name on a public dashboard. No screenshots, no account or character names, no build. Endgame maps are not recorded.

## Credits

- Zone plans: [Exile-UI](https://github.com/Lailloken/Exile-UI), MIT license.
- Route data: [exile-leveling](https://github.com/HeartofPhos/exile-leveling), MIT license.

This is a fan project, not affiliated with or endorsed by Grinding Gear Games.
