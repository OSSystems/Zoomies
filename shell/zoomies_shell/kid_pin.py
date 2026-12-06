"""Kid PINs: a grown-up can give a kid a PIN, so a brother or sister cannot
play on that kid's account. Without one, picking the avatar is the login.

A kid PIN is not the account's password. The kid's /etc/shadow entry stays
locked, so a text console, su or SSH never let a kid in: only the profile
screen does, through PAM, which also checks screen time there.

The hashes live in a file that only root can read: anyone who reads the hash
of a 4-digit PIN finds the PIN at once by trying all of them.
"""

import argparse
import contextlib
import fcntl
import grp
import json
import os
import pwd
import re
import subprocess
import sys

from . import hashing, state

PINS = os.path.join(state.STATE_DIR, "kid-pins.json")
FAILLOCK_DIR = os.path.join(state.STATE_DIR, "faillock")
KID_GROUPS = ("zoomies-kids", "zoomies-older")
# A picture PIN is the places tapped on a grid of these, 1 to 9, so it is
# stored and checked like digits. The pictures never move: little kids
# remember where they tap, not what the pictures are.
PICTURES = "🍎 🍌 🍓 ⭐ 🌙 🌈 🚗 🚀 ⚽".split()
FORMATS = {"digits": re.compile(r"[0-9]{4}"), "pictures": re.compile(r"[1-9]{4}")}
# What the profile screen sends when a grown-up opens a kid's account with
# the grown-ups PIN instead of the kid's.
GROWN_UP = "grown-up:"


def load():
    """Every kid's PIN, by user; a file that cannot be read raises, so PAM
    keeps kids out instead of letting everyone in without one."""
    try:
        with open(PINS) as f:
            pins = json.load(f)
    except FileNotFoundError:
        return {}
    if not isinstance(pins, dict):
        raise ValueError(f"{PINS} is not a JSON object")
    return pins


def kinds():
    """Which kids have a PIN, and of which kind; never the hashes."""
    return {user: entry["kind"] for user, entry in load().items()}


def valid(kind, pin):
    return kind in FORMATS and bool(FORMATS[kind].fullmatch(str(pin)))


_held = False


@contextlib.contextmanager
def changing():
    """Holds the PINs for one change. The admin service and the kids' own
    service both change them, and each writes the whole file: without the
    lock, one could write back a PIN the other just changed or removed."""
    global _held
    if _held:
        yield
        return
    with open(os.path.join(os.path.dirname(PINS), ".kid-pins.lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _held = True
        try:
            yield
        finally:
            _held = False


def save(user, kind, pin):
    if not valid(kind, pin):
        raise ValueError(f"not a {kind} PIN")
    with changing():
        pins = load()
        pins[user] = {"hash": hashing.new(pin), "kind": kind}
        state.write_json(PINS, pins, mode=0o600)


def remove(user):
    with changing():
        pins = load()
        if pins.pop(user, None) is not None:
            state.write_json(PINS, pins, mode=0o600)


def matches(user, pin):
    entry = load().get(user)
    return entry is not None and hashing.matches(pin, entry["hash"])


def is_kid(user):
    """Kids are the accounts whose primary group is a kids' group; that is
    what lets them in without a password at all."""
    try:
        gid = pwd.getpwnam(user).pw_gid
    except KeyError:
        return False
    return any(_gid(group) == gid for group in KID_GROUPS)


def _gid(group):
    try:
        return grp.getgrnam(group).gr_gid
    except KeyError:
        return None


def pamtester(service, user, secret):
    """Whether PAM's service lets the user in with the secret; the service
    counts wrong tries against the user's lock."""
    result = subprocess.run(
        [os.environ.get("ZOOMIES_PAMTESTER", "pamtester"), service, user, "authenticate"],
        input=f"{secret}\n",
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def grown_up(pin):
    parent = state.load_config().get("parent")
    # The grown-ups PIN is all digits; anything else must not reach PAM.
    if not parent or not re.fullmatch(r"[0-9]{4,12}", pin):
        return False
    return pamtester("zoomies-grown-up-pin", parent["user"], pin)


def read_secret():
    # pam_exec writes the typed secret, then a NUL.
    return sys.stdin.read().split("\0", 1)[0].rstrip("\n")


# The PAM helpers below run from pam_exec as root, with the user in PAM_USER.
# Whatever goes wrong, they answer no.


def pam_open(user):
    """Lets in a kid who has no PIN, without asking for one."""
    return is_kid(user) and user not in load()


def pam_check(user, secret):
    """The kid's own PIN, or the grown-ups PIN, opens the kid's account."""
    if not is_kid(user):
        return False
    if secret.startswith(GROWN_UP):
        return grown_up(secret[len(GROWN_UP) :])
    return matches(user, secret)


def main():
    parser = argparse.ArgumentParser(prog="zoomies-kid-pin")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("open", "check"):
        commands.add_parser(name, help=argparse.SUPPRESS)
    args = parser.parse_args()
    user = os.environ.get("PAM_USER", "")
    try:
        if args.command == "open":
            ok = pam_open(user)
        else:
            ok = pam_check(user, read_secret())
    except Exception as error:  # noqa: BLE001 - whatever breaks, keep kids out
        print(f"{user}: {error!r}", file=sys.stderr)
        ok = False
    sys.exit(0 if ok else 1)
