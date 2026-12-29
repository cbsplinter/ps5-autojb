# ps5-autojb

Restarts a jailbroken PS5 and runs the jailbreak again, from a computer, without
a window and without touching the console.

It connects with Remote Play, which works before the jailbreak, looks at the
picture, finds the tile of the jailbreak app and opens it. It looks before every
press, so it does not matter where the tile is.

It opens the app's own page first, which starts nothing, and only presses Start
when the icon, name, title, button and background picture there all match in
colour. If anything differs, it opens nothing and says what was different.

## Use

Double-click `Restart PS5 and jailbreak.cmd`. The first time it asks for the
address of the PS5 and installs what it needs in its own folder. Or:

```
python jailbreak.py <PS5 address> --restart     restart, then jailbreak
python jailbreak.py <PS5 address> --force       the same, even if a game is open
python jailbreak.py <PS5 address>               jailbreak, if it is not running yet
python jailbreak.py <PS5 address> --dry-run     only go to the app's page
python jailbreak.py <PS5 address> --picture x.png   only save the screen
```

- It refuses to restart while a game is open, also in the background, and when it
  cannot check that. It asks Payload Manager for this. `--force` restarts anyway,
  and what was not saved in the game is lost. The start file takes it too:
  `"Restart PS5 and jailbreak.cmd" --force`.
- It cannot restart a PS5 on which the jailbreak is not running.
- It stops after three failed attempts and saves the last picture it saw.
- It always ends by itself, at the latest after ten minutes.

## Set up

1. On the PS5, have [Payload Manager](https://github.com/itsPLK/ps5-payload-manager)
   (port 8084) and [websrv](https://github.com/ps5-payload-dev/websrv) (port 8080)
   start with the jailbreak, and turn on Remote Play.
2. Copy `ps5-restart.elf` from [ps5-restart](https://github.com/cbsplinter/ps5-restart)
   to `/data/ps5-restart.elf`. For another place use `--restart-payload`, or add
   `set OPTIONS=--restart-payload /your/place.elf` to `my-ps5.cmd`.
3. On the PC (Windows, Python 3.11), pair
   [chiaki-ng](https://github.com/streetpea/chiaki-ng) with the PS5 once. The
   pairing is read from its settings and is not copied anywhere.
4. Try `--dry-run` first.

`tile.png` and `page.png` show the Y2JB Autoloader on an English PS5. For another
app, icon or language make new ones, in 1280x720:

- `page.png`: select the tile, press Down so that the app's page shows with Start
  selected, and use `--picture page.png`. Take it while no shine is moving over
  the Start button.
- `tile.png`: press Circle, use `--picture`, and cut out the inside of the selected
  tile: x 117 to 225, y 86 to 194.

## Limits

- The home screen has to be showing. Without the jailbreak it cannot tell whether
  a game is open, so do not run it in the middle of one.
- Tested on one PS5 with firmware 8.20: ten restarts in a row worked at the first
  attempt, in 72 to 82 seconds. The retries after a failed jailbreak have not
  been needed yet, so they are untested.

## What was learned

For whoever builds on this:

- Remote Play cannot open a chosen app over the home network. Sony's own app asks
  Sony's servers to do it (`launchTitle`), which needs a PS5 that is online and
  signed in. The `extTitleId` that every connection sends is ignored by the PS5
  (tested with an installed game).
- Once the jailbreak runs, websrv opens a game by its ID without any tiles:
  `http://<PS5 address>:8080/launch?titleId=PPSA00000`. It can answer 503 and
  still open it. Media apps can fail this way with CE-105773-3.
- The PS5 does not report the open app on port 9302; Payload Manager's process
  list shows `eboot.bin` while a game is open.
- pyremoteplay still connects to firmware 8.20 with chiaki-ng's pairing, after the
  small fixes in `remoteplay.py`. After a disconnect the PS5 says "in use" for 6
  to 9 seconds.
- The stream can freeze when an app closes, so old pictures must not count.
- Selected tiles and buttons glow and shine; do not compare their edges strictly.

## Built on

[pyremoteplay](https://github.com/ktnrg45/pyremoteplay) (GPL-3.0) for the
connection. That project is archived, so `remoteplay.py` works around what no
longer fits.

## Licence

GPL-3.0-or-later. Written with the help of Claude. The two pictures show the PS5's
own screen and belong to their owners.
