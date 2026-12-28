"""Reaching into the session of a kid from the system's services."""

import pwd
import subprocess


def command(user, *argv):
    """The command line that runs argv inside the user's session."""
    uid = pwd.getpwnam(user).pw_uid
    return [
        "runuser",
        "-u",
        user,
        "--",
        "env",
        f"XDG_RUNTIME_DIR=/run/user/{uid}",
        f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus",
        *argv,
    ]
