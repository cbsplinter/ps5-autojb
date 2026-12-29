# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the PS5's jailbreak app through Remote Play, optionally after a restart.

It looks at the picture before every press, so it does not matter where the tile
is. It opens the app's own page first and only presses Start when everything on
that page is right. It does nothing when the jailbreak already runs, and does not
restart while a game is open, unless told to with --force.
"""
import argparse
import asyncio
import faulthandler
import json
import logging
import os
import pathlib
import socket
import sys
import time
import urllib.parse
import urllib.request

import cv2
import numpy as np

from remoteplay import RemotePlay, chiaki_pairing, discover

HERE = pathlib.Path(__file__).resolve().parent
START = time.time()

# Places in the 1280x720 picture.
LIMIT = 40                                 # largest difference in colour that still counts as equal
SHINE = 90                                 # the same for the button: a shine keeps moving over it
TILE = (117, 86, 225, 194)                 # inside of the selected tile: left, top, right, bottom
PAGE = {                                   # what has to be right on the app's own page
    "icon": (34, 34, 84, 84),
    "name": (112, 44, 200, 76),
    "title": (112, 372, 330, 428),
    "Start button": (150, 470, 330, 498),
    "background": (690, 100, 1270, 650),
}
GAMES, MEDIA = (62, 137), (192, 261)       # the two words at the top, "Games" and "Media"


class Stop(Exception):
    """Nothing more to do; the message says why."""


def say(text):
    print(f"{time.time() - START:6.1f}s  {text}", flush=True)


def is_open(host, port, timeout=1.0):
    try:
        socket.create_connection((host, port), timeout).close()
        return True
    except OSError:
        return False


async def wait_for(check, seconds):
    end = time.time() + seconds
    while time.time() < end:
        result = await asyncio.to_thread(check)
        if result:
            return result
        await asyncio.sleep(0.5)
    return None


# ---------------- looking at the picture ----------------

def difference(picture, reference):
    """The largest difference in colour between two pictures, 0 to 255."""
    a, b = (cv2.blur(p, (7, 7)).astype(int) for p in (picture, reference))
    return int(abs(a - b).max())


class Reference:
    """What the real thing looks like."""

    def __init__(self, folder):
        self.tile, self.page = (cv2.imread(str(folder / name)) for name in ("tile.png", "page.png"))
        if self.tile is None or self.page is None:
            raise Stop(f"tile.png or page.png is missing in {folder}")


class Screen:
    def __init__(self, picture, reference):
        self.colour = cv2.cvtColor(picture, cv2.COLOR_RGB2BGR)
        self.gray = cv2.cvtColor(self.colour, cv2.COLOR_BGR2GRAY)
        self.reference = reference

    def _part(self, box, picture=None):
        left, top, right, bottom = box
        return (self.colour if picture is None else picture)[top:bottom, left:right]

    @property
    def selected(self):
        """Is the jailbreak tile in the selected place?"""
        inner = slice(8, -8)  # without its edge, which glows
        return difference(self._part(TILE)[inner, inner], self.reference.tile[inner, inner]) < LIMIT

    @property
    def wrong(self):
        """What does not match on the app's own page. Empty: it is the right one."""
        return [name for name, box in PAGE.items()
                if difference(self._part(box), self._part(box, self.reference.page))
                >= (SHINE if name == "Start button" else LIMIT)]

    @property
    def outlined(self):
        """Is there a glowing line around the selected tile?"""
        line = np.median(self.gray[78:84, 130:212].max(axis=0))
        return line - np.median(self.gray[70:75, 130:212]) > 20

    def word_outlined(self, span):
        """Is one of the words at the top the selected thing?"""
        columns = slice(span[0], span[1])
        line = np.median(self.gray[14:20, columns].max(axis=0))
        return line - np.median(self.gray[6:11, columns]) > 20

    def __eq__(self, other):
        return (self.tab, self.selected, self.outlined, self.wrong) == (
            other.tab, other.selected, other.outlined, other.wrong)

    @property
    def tab(self):
        """'games', 'media' or None when this is not the home screen."""
        def light(span):
            return np.percentile(self.gray[30:55, span[0]:span[1]], 95)
        games, media = light(GAMES), light(MEDIA)
        if max(games, media) < 215 or abs(games - media) < 40:
            return None
        return "games" if games > media else "media"


# ---------------- pressing the buttons ----------------

async def open_app(play, reference, save_to, dry_run=False):
    """Go to the jailbreak tile, open its page, check it and press Start."""
    unknown = steps = to_media = refused = 0
    along = None  # how far along the row, once looking through it
    while steps < 60:
        screen = Screen(await play.picture(), reference)
        await asyncio.sleep(0.4)
        picture = await play.picture()
        again = Screen(picture, reference)
        steps += 1
        if screen != again:  # still moving
            continue
        if not screen.wrong:
            say("This is the jailbreak app: icon, name, title, button and background all match")
            if not dry_run:
                await play.press("CROSS", 0)
            return
        if screen.selected:
            if screen.outlined:  # Down opens the app's page, which starts nothing
                await play.press("DOWN", 2)
                page = Screen(await play.picture(), reference)
                if page.wrong and not page.selected:
                    await asyncio.sleep(2)  # its background can appear late
                    page = Screen(await play.picture(), reference)
                if page.wrong:
                    refused += 1
                    say(f"Not opening it, this does not match: {', '.join(page.wrong)}")
                    if refused == 8:
                        break
                    await play.press("CIRCLE", 2)
                    if along is None:
                        await play.press("CIRCLE")
                        await play.press("LEFT")
                        along = 0
                    else:
                        await play.press("RIGHT")
                        along += 1
            else:  # the selection is on the words above
                await play.press("DOWN")
            continue
        tab = screen.tab
        if tab == "games":
            if screen.word_outlined(MEDIA):
                say("Opening the Media tab")
                await play.press("CROSS", 2)
            else:  # these three are harmless wherever the selection is
                await play.press(("UP", "RIGHT", "CIRCLE")[to_media % 3])
                to_media += 1
        elif tab == "media" and (screen.word_outlined(MEDIA) or screen.word_outlined(GAMES)):
            await play.press("DOWN")
        elif tab == "media" and along is None:
            say("Looking through the row, from the start")
            await play.press("CIRCLE")
            await play.press("LEFT")
            along = 0
        elif tab == "media":
            await play.press("RIGHT")
            along = along + 1 if along < 25 else None
        else:
            unknown += 1
            if unknown == 1:
                say("Waiting for the home screen")
            if unknown > 20:
                break
            await asyncio.sleep(2)
            if unknown % 3 == 0:  # perhaps one page too deep
                await play.press("CIRCLE")
    cv2.imwrite(str(save_to), cv2.cvtColor(picture, cv2.COLOR_RGB2BGR))
    raise Stop(f"Could not find the real jailbreak tile, so nothing was opened. Last picture: {save_to}")


# ---------------- the whole job ----------------

def game_open(args):
    """Is a game open? The console does not say so itself, Payload Manager does."""
    try:
        with urllib.request.urlopen(f"http://{args.host}:8084/processes_list", timeout=8) as reply:
            names = [p["name"].lower() for p in json.load(reply)["processes"]]
    except (OSError, ValueError, KeyError) as error:
        raise Stop(f"Not restarting: could not check whether a game is open ({error}). --force restarts anyway")
    return any("eboot" in name for name in names)


async def restart(args):
    path = urllib.parse.quote(args.restart_payload)
    url = f"http://{args.host}:8080/hbldr?pipe=1&daemon=1&path={path}"
    try:
        with urllib.request.urlopen(url, timeout=8) as reply:
            answer = reply.read(500).decode("utf-8", "replace")
    except OSError as error:
        answer = str(error)
    if not await wait_for(lambda: not is_open(args.host, args.ready_port)
                          and not is_open(args.host, 8080), 60):
        raise Stop(f"The PS5 did not restart: {answer.strip()[-100:]}")
    say("The PS5 went down")
    await asyncio.sleep(5)


async def run(args):
    if args.picture:
        info = discover(args.host)
        if info.get("status") != "200":
            raise Stop("The PS5 is not on")
        async with RemotePlay(args.host, info, *chiaki_pairing(info["host-id"])) as play:
            await play.picture()
            await asyncio.sleep(2)
            cv2.imwrite(str(args.picture), cv2.cvtColor(await play.picture(), cv2.COLOR_RGB2BGR))
        say(f"Saved {args.picture}")
        return
    running = is_open(args.host, args.ready_port)
    if args.force and not args.dry_run:  # no questions asked
        if running or is_open(args.host, 8080):
            say("Restarting the PS5, whatever is open")
            await restart(args)
        else:
            say("Cannot restart without the jailbreak, so only running it")
    elif running and not args.dry_run:
        if not args.restart:
            say("The jailbreak is already running")
            return
        if game_open(args):
            raise Stop("Not restarting: a game is open (--force restarts anyway)")
        say("Restarting the PS5")
        await restart(args)

    reference = Reference(HERE)

    for attempt in range(1, args.attempts + 1):
        info = await wait_for(lambda: (d := discover(args.host)).get("status") == "200"
                              and is_open(args.host, 9295) and d, 120)
        if not info:
            raise Stop("The PS5 is not on, or Remote Play is off")
        say(f"Connecting (attempt {attempt} of {args.attempts})")
        try:
            async with RemotePlay(args.host, info, *chiaki_pairing(info["host-id"])) as play:
                await open_app(play, reference, HERE / "last-picture.png", args.dry_run)
                if args.dry_run:
                    return
                if await wait_for(lambda: is_open(args.host, args.ready_port), args.wait):
                    say("The jailbreak is running")
                    return
        except (OSError, asyncio.TimeoutError) as error:
            say(f"Remote Play: {error or 'timed out'}")
            if await wait_for(lambda: is_open(args.host, args.ready_port), 30):
                say("The jailbreak is running")
                return
        say("The jailbreak did not start")
        await asyncio.sleep(10)
    raise Stop(f"Gave up after {args.attempts} attempts")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="address of the PS5")
    parser.add_argument("--restart", action="store_true", help="restart the PS5 first")
    parser.add_argument("--force", action="store_true",
                        help="restart even if a game is open; what was not saved in it is lost")
    parser.add_argument("--dry-run", action="store_true", help="only move to the tile, do not open it")
    parser.add_argument("--picture", type=pathlib.Path, metavar="FILE", help="only save a picture of the screen")
    parser.add_argument("--restart-payload", default="/data/ps5-restart.elf", help="where ps5-restart.elf is on the PS5")
    parser.add_argument("--ready-port", type=int, default=8084, help="port that answers once the jailbreak runs")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--wait", type=int, default=60, help="seconds to wait for the jailbreak")
    args = parser.parse_args()

    faulthandler.dump_traceback_later(600, exit=True)  # never stay behind
    logging.disable(logging.CRITICAL)
    if sys.platform == "win32":  # the default loop can hang while closing
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    code = 0
    try:
        asyncio.run(run(args))
    except Stop as reason:
        say(str(reason))
        code = 1
    sys.stdout.flush()
    os._exit(code)  # do not wait for the library's threads


if __name__ == "__main__":
    main()
