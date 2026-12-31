"""The kid's games as a map of floating islands that Zip flies between.

Old PCs draw without a GPU, where every redraw is expensive. The islands
stay still, so a frame only repaints Zip and what moves on his island, and
that stops a few seconds after he lands.
"""

import math
import os

import gi

from . import art, islands, state, ui
from .i18n import _
from .ui import Gdk, GLib, Graphene, Gtk

gi.require_version("Gsk", "4.0")
from gi.repository import Gsk  # noqa: E402

# How long an island takes to open, and the share of the map's height its
# games get. Zip, who is this tall, stands under them on the grass, which
# reaches this low; the rock goes on behind the buttons at the bottom.
OPEN_SECONDS = 0.35
CARDS_SHARE = 0.6
ZIP_TALL = 108
GRASS_LOW = 34
CARDS_A_ROW = 4
LAND_SECONDS = 0.3

# Zip's feet, from the middle of the grass, in the islands' units.
PERCH = (-62, -2)
# Both of his drawings show him at one scale: the islands' units in one of
# their pixels, and for each the height and the point that marks his place.
ZIP_UNITS = 138 / 640
ZIP = {"rest": (640, 300, 580), "fly": (440, 320, 250)}
GROUND_SHADOW = "#d0dce1"


def _turn(x, y, degrees):
    return 0, 0, x, y, degrees, 1, 1


def _race(t):
    lap = t * 2.2
    return 78 * (math.cos(lap) - 1), 12 * math.sin(lap), 84, -8, 0, -1 if math.sin(lap) > 0 else 1, 1


# What moves on each island while Zip is new there: the seconds it lasts, a
# whole number of rounds so that it ends where it began, and at each second
# (move x, move y, pivot x, pivot y, degrees, scale x, scale y).
MOTIONS = {
    "race": (4 * math.pi / 2.2, _race),
    "arcade": (math.pi, lambda t: (0, 0, -16, -4, 0, 1, 1 + 0.7 * abs(math.sin(t * 4)))),
    "puzzles": (4, lambda t: _turn(46, -4, 4 * math.sin(t * math.pi))),
    "create": (4, lambda t: _turn(74, -4, 9 * math.sin(t * 2 * math.pi))),
    "learn": (math.pi, lambda t: (0, -9 * abs(math.sin(t * 4)), 0, 0, 0, 1, 1)),
    "more": (math.pi, lambda t: (0, -7 * abs(math.sin(t * 4)), 0, 0, 0, 1, 1)),
}


def _box(x, y, width, height):
    return Graphene.Rect().init(x, y, width, height)


def _point(x, y):
    return Graphene.Point().init(x, y)


class Island(Gtk.Widget):
    """One island's drawing, and the part of it that moves."""

    def __init__(self, path, motion):
        super().__init__(can_target=False, hexpand=True, vexpand=True)
        self.layers = art.layers(path, "mover")
        self.seconds, self.motion = motion
        self.textures = {}
        self.since = None
        # How much larger it is drawn when it opens, if it does.
        self.zoom = None

    def _textures(self, side):
        if side not in self.textures:
            # A map size and an open one; a resized window drops the old pair.
            if len(self.textures) > 1:
                self.textures.clear()
            self.textures[side] = [
                Gdk.Texture.new_for_pixbuf(art.pixbuf(layer, side, side)) for layer in self.layers
            ]
        return self.textures[side]

    def move(self):
        self.since = GLib.get_monotonic_time()

    def rest(self):
        self.since = None
        self.queue_draw()

    def step(self):
        """Shows the next bit of the motion, if it is still going."""
        if self.since is None:
            return
        if (GLib.get_monotonic_time() - self.since) / 1e6 >= self.seconds:
            self.since = None
        self.queue_draw()

    def do_snapshot(self, snapshot):
        side = self.get_width()
        if side < 1:
            return
        still, mover = self._textures(side if self.zoom is None else round(side * self.zoom))
        box = _box(0, 0, side, side)
        snapshot.append_texture(still, box)
        snapshot.save()
        if self.since is not None:
            t = (GLib.get_monotonic_time() - self.since) / 1e6
            x, y, pivot_x, pivot_y, degrees, scale_x, scale_y = self.motion(min(t, self.seconds))
            unit = side / islands.SIDE
            pivot_x, pivot_y = side / 2 + pivot_x * unit, side / 2 + pivot_y * unit
            snapshot.translate(_point(pivot_x + x * unit, pivot_y + y * unit))
            snapshot.rotate(degrees)
            snapshot.scale(scale_x, scale_y)
            snapshot.translate(_point(-pivot_x, -pivot_y))
        snapshot.append_texture(mover, box)
        snapshot.restore()


class IslandMap(Gtk.Widget):
    """Islands to pick with the pointer, the arrow keys or a gamepad. One
    that opens comes closer and shows its games.

    ``groups`` is what islands.group returns, ``make_cards(games,
    columns, width, height)`` returns the widget with an island's games, one
    row of them in that room, and its first card, and ``say`` shows what Zip says.
    """

    STEP_MS = 50
    # The mascot's loops are drawn for ten frames a second.
    STEPS_PER_FRAME = 2

    def __init__(self, config, groups, make_cards, say):
        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.VISIBLE)
        self.assets = config.get("assets", "")
        self.groups = list(groups.items())
        self.make_cards = make_cards
        self.say = say
        self.calm = state.calm_screen()
        self.unit, self.places = 1.0, []
        self.zoom = 1.0
        self.current = 0
        self.opened = False
        self.openness = 0.0
        self.away = False
        self.zip = None
        self.flying = None
        self.landed = None
        self.frame = 0
        self.frames = {}
        self.ticking = None
        self.last_tick = None
        self.timer = None
        self.connect("map", self._start)
        self.connect("unmap", self._stop)

        self.arts, self.buttons = [], []
        for index, (name, _games) in enumerate(self.groups):
            drawing = Island(os.path.join(self.assets, "islands", f"{name}.svg"), MOTIONS[name])
            sign = Gtk.Label(
                label=_(islands.ISLANDS[name][0]),
                halign=Gtk.Align.CENTER,
                valign=Gtk.Align.END,
                margin_bottom=10,
                css_classes=["island-name"],
            )
            layers = Gtk.Overlay(child=drawing)
            layers.add_overlay(sign)
            button = Gtk.Button(child=layers, css_classes=["island"])
            button.connect("clicked", lambda _button, i=index: self.open(i))
            focus = Gtk.EventControllerFocus()
            focus.connect("enter", lambda _controller, i=index: self._focused(i))
            focus.connect("leave", lambda _controller: self.mouse.rest())
            button.add_controller(focus)
            button.set_parent(self)
            self.arts.append(drawing)
            self.buttons.append(button)
        self.mouse = islands.Mouse()
        pointer = Gtk.EventControllerMotion()
        pointer.connect("motion", self._point)
        pointer.connect("leave", lambda _controller: self.mouse.away())
        self.add_controller(pointer)
        self.back = ui.big_button(_("Islands"), "subtle", "⬅️")
        self.back.connect("clicked", lambda *_args: self.close())
        self.back.set_visible(False)
        self.back.set_parent(self)
        self.cards = None

    def grab_focus(self):
        return self.buttons[self.current].grab_focus()

    def set_pose(self, pose):
        """Like ui.Mascot: "fly" sends Zip ahead into the game that starts,
        and "rest" brings him back."""
        away = pose == "fly"
        if away != self.away:
            self.away = away
            self._fly()

    # ---------- picking ----------

    def _point(self, _controller, x, y):
        """Zip comes to the island a mouse moves to."""
        if not self.mouse.moved(x, y) or self.opened:
            return
        for index, button in enumerate(self.buttons):
            found, box = button.compute_bounds(self)
            if index != self.current and found and box.contains_point(_point(x, y)):
                button.grab_focus()
                # The focus that moved for the mouse put it to rest.
                self.mouse.wake()

    def _focused(self, index):
        self.mouse.rest()
        self._visit(index)

    def _visit(self, index):
        if self.opened or (index == self.current and self.zip is not None):
            return
        self.arts[self.current].rest()
        self.current = index
        self.say(_(islands.ISLANDS[self.groups[index][0]][1]))
        self._fly()

    def open(self, index):
        if self.opened:
            return
        self._visit(index)
        self.opened = True
        for button in self.buttons:
            button.set_can_focus(False)
            button.set_can_target(False)
        self.cards, first = self.make_cards(self.groups[index][1], CARDS_A_ROW, self.get_width(), self._cards_height(1))
        self.cards.insert_before(self, None)
        self.back.set_visible(True)
        self.arts[index].zoom = self.zoom
        self.say(_("Pick a game!"))
        first.grab_focus()
        self._animate()

    def close(self):
        """Back to all the islands; False when they already show."""
        if not self.opened:
            return False
        self.opened = False
        for button in self.buttons:
            button.set_can_focus(True)
            button.set_can_target(True)
        self.buttons[self.current].grab_focus()
        self.cards.unparent()
        self.cards = None
        self.back.set_visible(False)
        self.say(_("Pick an island!"))
        self._animate()
        return True

    # ---------- where things are ----------

    def _place(self, index):
        """The middle of an island's grass, and its scale."""
        x, y = self.places[index]
        if index != self.current:
            return x, y, 1.0
        near = islands.smooth(self.openness)
        zoom = 1 + (self.zoom - 1) * near
        low = self.get_height() - GRASS_LOW * self.unit * self.zoom
        return x + (self.get_width() / 2 - x) * near, y + (low - y) * near, zoom

    def _cards_height(self, rows):
        # More than a row needs the room in front of the island too, down to
        # the button back.
        if rows == 1:
            return round(self.get_height() * CARDS_SHARE)
        return self.get_height() - self.back.measure(Gtk.Orientation.VERTICAL, -1)[1] - 14

    def _perch(self):
        if self.away:
            return self.get_width() * 1.1, -self.get_height() * 0.4
        x, y, zoom = self._place(self.current)
        return x + PERCH[0] * self.unit * zoom, y + PERCH[1] * self.unit * zoom

    def do_measure(self, _orientation, _for_size):
        return 0, 0, -1, -1

    def do_size_allocate(self, width, height, _baseline):
        unit, self.places = islands.layout(len(self.groups), width, height)
        zoom = height * (1 - CARDS_SHARE) / (ZIP_TALL + GRASS_LOW) / unit
        if (unit, zoom) != (self.unit, self.zoom):
            self.unit, self.zoom = unit, zoom
            self.frames = {}
            if self.arts[self.current].zoom is not None:
                self.arts[self.current].zoom = zoom
        side = max(1, int(islands.SIDE * unit))
        for index, button in enumerate(self.buttons):
            x, y, zoom = self._place(index)
            button.measure(Gtk.Orientation.HORIZONTAL, -1)
            place = Gsk.Transform.new().translate(_point(round(x - side / 2 * zoom), round(y - side / 2 * zoom)))
            button.allocate(side, side, -1, place.scale(zoom, zoom))
        if self.cards is not None:
            rows = math.ceil(len(self.groups[self.current][1]) / CARDS_A_ROW)
            self.cards.measure(Gtk.Orientation.HORIZONTAL, -1)
            self.cards.allocate(width, self._cards_height(rows), -1, None)
        if self.back.get_visible():
            natural = [self.back.measure(way, -1)[1] for way in (Gtk.Orientation.HORIZONTAL, Gtk.Orientation.VERTICAL)]
            place = Gsk.Transform.new().translate(_point(0, height - natural[1]))
            self.back.allocate(*natural, -1, place)
        if self.zip is None:
            self.zip = (width * 0.6, -height * 0.3)
            self._fly()

    # ---------- motion ----------

    def _fly(self):
        # Before the first layout there is nowhere to fly from.
        if self.zip is None:
            return
        if self.calm:
            self.queue_draw()
            return
        seconds = islands.flight_seconds(self.zip, self._perch(), self.unit)
        self.flying = [self.zip, None, seconds, 0.0]
        self._animate()

    def _animate(self):
        if self.calm:
            self.openness = float(self.opened)
            self._settle()
            self.queue_allocate()
        elif self.ticking is None:
            self.last_tick = None
            self.ticking = self.add_tick_callback(self._tick)

    def _tick(self, _widget, clock):
        # By the clock, not by frames: a slow machine shows fewer steps of a
        # flight, not a longer one.
        now = clock.get_frame_time() / 1e6
        passed = now - self.last_tick if self.last_tick is not None else 0.0
        self.last_tick = now
        goal = float(self.opened)
        if self.openness != goal:
            step = passed / OPEN_SECONDS
            self.openness = min(1.0, self.openness + step) if self.opened else max(0.0, self.openness - step)
            self._settle()
            self.queue_allocate()
        if self.flying is not None:
            start, began, seconds, _t = self.flying
            began = now if began is None else began
            t = min(1.0, (now - began) / seconds)
            self.flying = [start, began, seconds, t]
            if t >= 1:
                self.flying = None
                self.landed = now
                if not self.away:
                    self.arts[self.current].move()
        if self.landed is not None and now - self.landed > LAND_SECONDS:
            self.landed = None
        self.queue_draw()
        if self.flying is None and self.landed is None and self.openness == goal:
            self.ticking = None
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _settle(self):
        for index, button in enumerate(self.buttons):
            if index == self.current:
                button.get_child().get_last_child().set_opacity(max(0.0, 1 - 2 * self.openness))
            else:
                button.set_opacity(max(0.0, 1 - 1.6 * self.openness))
        if not self.opened and self.openness == 0:
            self.arts[self.current].zoom = None

    def _start(self, *_args):
        if self.timer is None and not self.calm:
            self.timer = GLib.timeout_add(self.STEP_MS, self._step)

    def _stop(self, *_args):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def _step(self):
        self.frame += 1
        self.arts[self.current].step()
        if self.frame % self.STEPS_PER_FRAME == 0:
            self.queue_draw()
        return GLib.SOURCE_CONTINUE

    # ---------- drawing ----------

    def _zip_pixel(self):
        """One pixel of Zip's drawings on the screen, at his largest."""
        return ZIP_UNITS * self.unit * max(1.0, self.zoom)

    def _zip_frames(self, pose):
        if pose not in self.frames:
            height = max(1, round(ZIP[pose][0] * self._zip_pixel()))
            try:
                tree = art.ET.parse(os.path.join(self.assets, ui.POSES[pose]))
                if pose == "fly":
                    # High over the islands he throws no shadow at his feet.
                    art.without(tree, GROUND_SHADOW)
                self.frames[pose] = [
                    Gdk.Texture.new_for_pixbuf(art.pixbuf(data, height=height)) for data in art.tree_frames(tree)
                ]
            except (GLib.Error, OSError, art.ET.ParseError):
                self.frames[pose] = []
        return self.frames[pose]

    def _draw_zip(self, snapshot):
        perch = self._perch()
        zoom = self._place(self.current)[2]
        scale = zoom / max(1.0, self.zoom)
        pose, lean = "rest", 0.0
        if self.flying is not None:
            start, _began, _seconds, t = self.flying
            x, y, lean = islands.flight(start, perch, self.unit, t)
            self.zip = (x, y)
            pose = "fly"
            # The flying drawing hangs from its middle, the other one stands.
            y -= 50 * self.unit * zoom
            left = perch[0] < start[0]
        else:
            self.zip = x, y = perch
            left = False
        frames = self._zip_frames(pose)
        if not frames or (self.away and self.flying is None):
            return
        texture = frames[self.frame // self.STEPS_PER_FRAME % len(frames)]
        pixel = self._zip_pixel()
        squash = 1.0
        if self.landed is not None and self.last_tick is not None:
            t = min(1.0, (self.last_tick - self.landed) / LAND_SECONDS)
            squash = 1 - 0.2 * math.sin(math.pi * t)
        snapshot.save()
        snapshot.translate(_point(x, y))
        snapshot.scale(-scale if left else scale, scale)
        snapshot.rotate(lean)
        snapshot.scale(1 / math.sqrt(squash), squash)
        box = _box(-ZIP[pose][1] * pixel, -ZIP[pose][2] * pixel, texture.get_width(), texture.get_height())
        snapshot.append_texture(texture, box)
        snapshot.restore()

    def do_snapshot(self, snapshot):
        for button in self.buttons:
            self.snapshot_child(button, snapshot)
        if self.zip is not None:
            self._draw_zip(snapshot)
        if self.cards is not None:
            self.snapshot_child(self.cards, snapshot)
        if self.back.get_visible():
            self.snapshot_child(self.back, snapshot)
