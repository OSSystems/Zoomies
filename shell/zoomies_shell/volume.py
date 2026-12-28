"""How loud the computer is, for the screens and the volume keys.

Free of any GTK version, so GTK 3 and 4 screens share it. The sound server
runs in each kid's own session and remembers the level there.

It is asked through pactl. WirePlumber's own wpctl can answer with the level
before the last change, and works out "louder" from that.
"""

import re

# The bars the screens show; a press adds or takes one.
STEPS = 10
STEP = 100 // STEPS
SINK = "@DEFAULT_SINK@"
# pactl answers in the session's language.
PACTL = ("env", "LC_ALL=C", "pactl")
READ = ([*PACTL, "get-sink-volume", SINK], [*PACTL, "get-sink-mute", SINK])


def parse(output):
    """The level in percent and whether it is muted, from what READ prints,
    or None without any sound."""
    level = re.search(r"(\d+)%", output or "")
    mute = re.search(r"Mute: (yes|no)", output or "")
    if level is None or mute is None:
        return None
    return int(level[1]), mute[1] == "yes"


def bars(state):
    """How many bars to show, or None without any sound."""
    if state is None:
        return None
    level, muted = state
    if muted or level == 0:
        return 0
    # Very quiet is not silent.
    return min(STEPS, max(1, round(level / STEP)))


def change_commands(state, steps):
    """The commands that make it that many steps louder, or quieter."""
    level = min(100, max(0, state[0] + steps * STEP))
    commands = [[*PACTL, "set-sink-volume", SINK, f"{level}%"]]
    if steps > 0:
        # Asking for louder and hearing nothing would look broken.
        commands.append([*PACTL, "set-sink-mute", SINK, "0"])
    return commands


def mute_command(state):
    return [*PACTL, "set-sink-mute", SINK, "0" if state[1] else "1"]


def emoji(level):
    if level == 0:
        return "🔇"
    if level <= STEPS // 3:
        return "🔈"
    return "🔉" if level <= 2 * STEPS // 3 else "🔊"


def _run(commands, then, printed=""):
    """Runs the commands in turn without holding up the screen, then calls
    then with all they printed, or None once one fails."""
    # Only the screens run this; the volume keys' service stays small.
    from gi.repository import Gio, GLib

    if not commands:
        then(printed)
        return
    try:
        process = Gio.Subprocess.new(
            commands[0], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE
        )
    except GLib.Error:
        then(None)
        return

    def done(_process, result):
        try:
            _ok, output, _errors = process.communicate_utf8_finish(result)
        except GLib.Error:
            output = None
        if output is None or not process.get_successful():
            then(None)
        else:
            _run(commands[1:], then, printed + output)

    process.communicate_utf8_async(None, None, done)


def read(then):
    """Calls then with the bars to show, or None without any sound."""
    _run(READ, lambda output: then(bars(parse(output))))


def wait(then, tries=20):
    """Calls then with the bars to show once there is sound. A session's
    sound server starts along with its screen and takes a moment."""
    from gi.repository import GLib

    def known(level):
        if level is not None:
            then(level)
        elif tries > 1:
            GLib.timeout_add(500, lambda: wait(then, tries - 1) or GLib.SOURCE_REMOVE)

    read(known)


def change(steps, then):
    """Makes it louder or quieter, then calls then as read does."""

    def known(output):
        state = parse(output)
        if state is None:
            then(None)
        else:
            _run(change_commands(state, steps), lambda _output: read(then))

    _run(READ, known)
