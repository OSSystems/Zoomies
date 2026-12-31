"""Which island each game lives on, and where the islands float.

Free of GTK, so it is tested without a screen; island_map draws it.
"""

import math

from .i18n import N_

# In the order they float: the name on the sign, and what Zip says there.
ISLANDS = {
    "race": (N_("Race"), N_("Ready, set… zoom!")),
    "arcade": (N_("Arcade"), N_("Jump, bounce, boing!")),
    "puzzles": (N_("Puzzles"), N_("Let's think together!")),
    "create": (N_("Create"), N_("What shall we make?")),
    "learn": (N_("Learn"), N_("I wonder why…")),
    "more": (N_("More games"), N_("What is in here?")),
}

# Games whose desktop entries do not say what they are.
KNOWN = {
    "net.sourceforge.extremetuxracer": "race",
    "neverball": "puzzles",
    "neverputt": "puzzles",
    "pinball": "arcade",
    "supertuxkart": "race",
}

# Desktop entry categories, most telling first: a drawing program is often
# filed under Education too.
CATEGORIES = (
    ("create", {"2DGraphics", "Art", "Development", "Graphics", "Music"}),
    ("learn", {"Education", "Math", "Science"}),
    ("puzzles", {"BlocksGame", "BoardGame", "CardGame", "LogicGame", "StrategyGame"}),
    ("race", {"Simulation", "SportsGame"}),
    ("arcade", {"ActionGame", "AdventureGame", "ArcadeGame", "RolePlaying"}),
)

# With fewer, a map would only put one more step before a game.
FEWEST = 3


def island_of(game, categories):
    """The island for a desktop entry, given its file name without the
    extension and its Categories line."""
    if game in KNOWN:
        return KNOWN[game]
    named = set((categories or "").split(";"))
    for island, telling in CATEGORIES:
        if named & telling:
            return island
    return "more"


def group(games):
    """Splits (name, categories, game) rows into {island: [game]}, both in
    the order they show; empty when the games are better off as plain tiles."""
    found = {}
    for name, categories, game in games:
        found.setdefault(island_of(name, categories), []).append(game)
    if len(found) < FEWEST:
        return {}
    return {island: found[island] for island in ISLANDS if island in found}


class Mouse:
    """Tells when the mouse may pick an island.

    A mouse nobody holds still moves a little: someone bumps the table, or a
    remote control box shakes it to keep the PC awake. Once the keys or a
    gamepad pick, the mouse rests until it gets far from where they left it.
    """

    WAKE = 40

    def __init__(self):
        self.at = None
        self.resting = True
        self.left = None

    def rest(self):
        self.resting = True
        self.left = self.at

    def wake(self):
        self.resting = False

    def away(self):
        """It left the map, and where it goes there is not reported."""
        self.at = None

    def moved(self, x, y):
        """Whether the mouse that is now there picks what is under it. GTK
        also reports one that stands still when the islands appear under it."""
        before, self.at = self.at, (x, y)
        if self.left is None:
            self.left = self.at
        if self.resting and math.dist(self.left, self.at) >= self.WAKE:
            self.wake()
        return not self.resting and before not in (None, self.at)


# An island's drawing is this many units on each side, its grass in the middle.
SIDE = 250


def layout(count, width, height):
    """The pixels of one unit, and the middle of each island's grass.

    Up to three islands float in one row, more in two rows, the lower one
    set between the islands of the upper one.
    """
    top = count if count <= 3 else math.ceil(count / 2)
    rows = [top] if count == top else [top, count - top]
    pitch = width / (top + 0.5 if rows[-1] == top and len(rows) > 1 else top)
    unit = min(height / len(rows), pitch) / SIDE
    places = []
    for row, islands in enumerate(rows):
        for column in range(islands):
            places.append((pitch * (column + (row + 1) / 2), height * (row + 0.5) / len(rows)))
    return unit, places


def smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def flight(start, end, unit, t):
    """Where Zip is, and how many degrees he leans, at t from 0 to 1 of a
    flight between two places: an arc, higher for a longer way."""
    along = smooth(t)
    far = math.dist(start, end) / unit
    lift = min(150, 40 + far * 0.22) * unit
    x = start[0] + (end[0] - start[0]) * along
    y = start[1] + (end[1] - start[1]) * along - math.sin(math.pi * along) * lift
    return x, y, -28 * math.cos(math.pi * along) * math.sin(math.pi * min(1.0, max(0.0, t)))


def flight_seconds(start, end, unit):
    return min(1.4, 0.55 + math.dist(start, end) / unit / 900)
