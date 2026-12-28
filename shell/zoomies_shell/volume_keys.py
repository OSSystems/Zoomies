"""The volume keys, for whichever kid is playing.

A game covers every Zoomies screen and takes the keys, and the two kinds of
kid use different window systems, so the keys are read from the keyboards
themselves. The kernel is asked for the volume keys only: nothing else a
kid or a grown-up types, such as a PIN, ever reaches this service.
"""

import ctypes
import fcntl
import glob
import os
import selectors
import struct
import subprocess
import sys

from . import session, state, volume

EV_SYN, EV_KEY = 0, 1
KEY_MUTE, KEY_VOLUMEDOWN, KEY_VOLUMEUP = 113, 114, 115
KEYS = (KEY_MUTE, KEY_VOLUMEDOWN, KEY_VOLUMEUP)
KEY_CNT = 0x300
EV_CNT = 0x20
RELEASED, PRESSED, HELD = 0, 1, 2
# struct input_event: a time of two longs, then type, code and value.
EVENT = struct.Struct("@llHHi")
# struct input_mask: type, size in bytes, and where the bits are.
MASK = struct.Struct("@IIQ")
EVIOCSMASK = 0x40104593
# How soon a keyboard plugged in later starts to work.
RESCAN_SECONDS = 5


def bits(codes, count):
    # The kernel takes whole longs only.
    size = struct.calcsize("@l")
    mask = bytearray((count // 8 + size - 1) // size * size)
    for code in codes:
        mask[code // 8] |= 1 << code % 8
    return bytes(mask)


def only_volume_keys(fd):
    # Type 0 selects which kinds of event come at all.
    for kind, codes, count in ((EV_KEY, KEYS, KEY_CNT), (0, (EV_SYN, EV_KEY), EV_CNT)):
        mask = bits(codes, count)
        buffer = ctypes.create_string_buffer(mask, len(mask))
        fcntl.ioctl(fd, EVIOCSMASK, MASK.pack(kind, len(mask), ctypes.addressof(buffer)))


def presses(data):
    """What the events ask for: steps louder or quieter, and whether to
    turn muting on or off. A held key counts each time it repeats."""
    steps, mute = 0, False
    for _seconds, _micros, kind, code, value in EVENT.iter_unpack(data):
        if kind != EV_KEY or value == RELEASED:
            continue
        if code == KEY_VOLUMEUP:
            steps += 1
        elif code == KEY_VOLUMEDOWN:
            steps -= 1
        elif code == KEY_MUTE and value == PRESSED:
            mute = not mute
    return steps, mute


def active_user():
    """Who is on the screen."""

    def ask(*argv):
        result = subprocess.run(["loginctl", *argv, "--value"], capture_output=True, text=True)
        return result.stdout.strip()

    current = ask("show-seat", "seat0", "--property=ActiveSession")
    return ask("show-session", current, "--property=Name") if current else None


def apply(steps, mute):
    user = active_user()
    # A grown-up's own desktop has volume keys of its own.
    if user not in state.kids_by_user():
        return

    def run(commands):
        return "".join(
            subprocess.run(
                session.command(user, *command), timeout=5, stdout=subprocess.PIPE, text=True
            ).stdout
            for command in commands
        )

    now = volume.parse(run(volume.READ))
    if now is None:
        return
    if steps:
        run(volume.change_commands(now, steps))
    if mute:
        run([volume.mute_command(now)])


class Keyboards:
    def __init__(self):
        self.selector = selectors.DefaultSelector()
        self.known = {}

    def scan(self):
        present = set(glob.glob("/dev/input/event*"))
        for path in present - set(self.known):
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                # Unplugged again, or not ready; the next scan retries.
                continue
            try:
                only_volume_keys(fd)
            except OSError as error:
                print(f"{path}: cannot ask for the volume keys only: {error}", file=sys.stderr)
                os.close(fd)
                self.known[path] = None
                continue
            self.known[path] = fd
            self.selector.register(fd, selectors.EVENT_READ, path)
        for path in set(self.known) - present:
            self.forget(path)

    def forget(self, path):
        fd = self.known.pop(path)
        if fd is not None:
            self.selector.unregister(fd)
            os.close(fd)

    def wait(self):
        data = b""
        for key, _events in self.selector.select(RESCAN_SECONDS):
            try:
                data += os.read(key.fd, EVENT.size * 64)
            except BlockingIOError:
                continue
            except OSError:
                self.forget(key.data)
        return data


def main():
    keyboards = Keyboards()
    while True:
        keyboards.scan()
        steps, mute = presses(keyboards.wait())
        if steps or mute:
            try:
                apply(steps, mute)
            except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
                print(f"cannot change the volume: {error}", file=sys.stderr, flush=True)
