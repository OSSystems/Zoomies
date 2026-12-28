"""The kid's home screen: big game tiles, remaining time, and nothing else.

It runs as the only client of cage, so a started game covers it and quitting
the game brings the kid straight back here.
"""

import os
import re
import shlex
import signal
import subprocess
import sys

from . import apps, art, islands, kid_pin, pin_change, state, ui, volume
from .i18n import _
from .island_map import IslandMap
from .ui import GLib, Gtk
from gi.repository import Gio, Pango

# Desktop entry field codes; games start without files or URLs.
FIELD_CODE = re.compile(r"%[fFuUdDnNickvm]")


def games_for(kid):
    """The games on the kid's home screen, their icons made findable."""
    theme = Gtk.IconTheme.get_for_display(ui.Gdk.Display.get_default())
    for path in apps.icon_dirs(kid["games"]):
        theme.add_search_path(path)
    return apps.entries(kid["games"])


def entry_name(info):
    return os.path.basename(info.get_filename()).removesuffix(".desktop")


def tiles(buttons, columns):
    """The tiles in a grid that scrolls when it is too tall, and the first."""
    grid = Gtk.Grid(
        row_spacing=28,
        column_spacing=28,
        # Room for the focus ring, which the scroller would clip.
        margin_top=14,
        margin_bottom=14,
        margin_start=14,
        margin_end=14,
        valign=Gtk.Align.CENTER,
        row_homogeneous=True,
        column_homogeneous=True,
    )
    for index, button in enumerate(buttons):
        grid.attach(button, index % columns, index // columns, 1, 1)
    # Centred between two spacers: aligned to the centre, the grid's height
    # is worked out for the whole window's width, where a long name takes
    # one line, and its second line is then cut off.
    row = Gtk.Box()
    for widget in (Gtk.Box(hexpand=True), grid, Gtk.Box(hexpand=True)):
        row.append(widget)
    return ui.scroller(row, vexpand=True), buttons[0]


class Launcher(Gtk.ApplicationWindow):
    def __init__(self, app, config, kid):
        super().__init__(application=app, title="Zoomies")
        self.config = config
        self.kid = kid
        self.game = None
        self.warned = False

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        page.add_css_class("page")
        self.overlay = ui.Overlay(page, ui.sky(60, strength=0.6))
        self.set_child(self.overlay)

        top = Gtk.Box(spacing=20)
        top.append(ui.avatar(kid, "small"))
        hello = Gtk.Label(
            label=_("Hi, {name}!").format(name=kid["name"]),
            xalign=0,
            hexpand=True,
            ellipsize=Pango.EllipsizeMode.END,
            css_classes=["title"],
        )
        top.append(hello)
        self.time_left = Gtk.Label(valign=Gtk.Align.CENTER, css_classes=["time-pill"])
        top.append(self.time_left)
        top.append(ui.clock())
        page.append(top)

        games = games_for(kid)
        groups = islands.group([(entry_name(info), info.get_categories(), info) for info in games])
        self.map = IslandMap(config, groups, self._cards, self.say) if groups else None
        if self.map is not None:
            home = first = self.map
        elif games:
            columns = 4 if len(games) > 6 else 3 if len(games) > 4 else len(games)
            home, first = tiles([self._tile(info) for info in games], columns)
        else:
            home = first = Gtk.Label(
                label=_("No games here yet.\nAsk a grown-up to add some!"),
                justify=Gtk.Justification.CENTER,
                vexpand=True,
                css_classes=["dialog-title"],
            )
        page.append(home)

        bottom = Gtk.Box(spacing=16)
        # On the map Zip flies between the islands instead.
        self.zip = self.map
        if self.zip is None:
            self.zip = ui.Mascot(config, 88)
            bottom.append(self.zip)
        self.bubble = Gtk.Label(
            label=_("Pick a game!") if self.map is None else _("Pick an island!"),
            xalign=0,
            hexpand=True,
            valign=Gtk.Align.CENTER,
            wrap=True,
            css_classes=["bubble"],
        )
        bottom.append(self.bubble)
        # Only a kid a grown-up gave a PIN can change it.
        self.pin_kind = kid_pin.own_kind()
        if self.pin_kind is not None:
            pin = ui.big_button(None, "subtle", "🔑")
            pin.set_tooltip_text(_("My PIN"))
            pin.connect("clicked", lambda *_args: self.change_pin())
            bottom.append(pin)
        # Shows once the sound server says there is something to hear with.
        self.volume = None
        self.volume_button = ui.big_button(None, "subtle", volume.emoji(volume.STEPS))
        self.volume_button.set_tooltip_text(_("Volume"))
        self.volume_button.set_visible(False)
        self.volume_button.connect("clicked", lambda *_args: self.change_volume())
        bottom.append(self.volume_button)
        switch = ui.big_button(_("Switch player"), "subtle", "👋")
        switch.connect(
            "clicked",
            lambda *_args: self.overlay.confirm(_("Stop playing and switch player?"), "👋", self.leave),
        )
        bottom.append(switch)
        bottom.append(ui.system_button(self.overlay, "poweroff"))
        page.append(bottom)

        self.gamepad = ui.Gamepad(
            self,
            on_back=self.back,
            on_home=self.stop_game,
            enabled=lambda: not self.running(),
        )

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)

        volume.wait(self.show_volume)
        self.refresh()
        GLib.timeout_add_seconds(5, self.refresh)
        ui.when_ready(self, "zoomies-launcher")
        first.grab_focus()

    def say(self, text):
        self.bubble.set_label(text)

    def back(self):
        """Closes the dialog, or else the island, that is open."""
        if self.overlay.open:
            self.overlay.close()
            return True
        return self.map is not None and self.map.close()

    def _key(self, _controller, keyval, _code, _modifiers):
        return keyval == ui.Gdk.KEY_Escape and self.back()

    def _cards(self, games, columns, width, height):
        """An island's games as tiles with covers, sized so that one row of
        them fits in that room."""
        columns = min(columns, len(games))
        # Less the grid's margins and the scrollbar, and less what a tile puts
        # around its cover, with a name that takes two lines.
        cover = min((width - 64 - 28 * (columns - 1)) / columns - 28, (height - 150) * 4 / 3, 280)
        return tiles([self._tile(info, max(120, round(cover))) for info in games], columns)

    def _picture(self, info, cover):
        """The game's cover at that width, or without one its icon."""
        path = os.path.join(self.config.get("assets", ""), "covers", f"{entry_name(info)}.svg")
        if cover is not None and os.path.exists(path):
            with open(path, "rb") as f:
                texture = ui.Gdk.Texture.new_for_pixbuf(art.pixbuf(f.read(), cover))
            return Gtk.Picture(paintable=texture, can_shrink=False, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        image = Gtk.Image(pixel_size=128 if cover is None else round(cover * 3 / 4))
        icon = info.get_icon()
        theme = Gtk.IconTheme.get_for_display(ui.Gdk.Display.get_default())
        # A themed name nobody ships would show the broken-image icon.
        if icon is None or (isinstance(icon, Gio.ThemedIcon) and not theme.has_gicon(icon)):
            image.set_from_icon_name("applications-games")
        else:
            image.set_from_gicon(icon)
        return image

    def _tile(self, info, cover=None):
        button = Gtk.Button()
        button.add_css_class("game-tile")
        if cover is not None:
            button.add_css_class("covered")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.append(self._picture(info, cover))
        name = Gtk.Label(
            label=info.get_name(),
            wrap=True,
            justify=Gtk.Justification.CENTER,
            max_width_chars=14,
            css_classes=["game-name"],
        )
        box.append(name)
        button.set_child(box)
        button.connect("clicked", lambda *_args: self.start_game(info))
        return button

    def start_game(self, info):
        if self.running():
            return
        try:
            command = shlex.split(FIELD_CODE.sub("", info.get_commandline() or ""))
            command = [part.replace("%%", "%") for part in command]
            if not command:
                raise ValueError("empty command")
            # Its own process group, so the gamepad home button can stop
            # the game together with any helpers it spawned.
            self.game = subprocess.Popen(
                command, cwd=os.path.expanduser("~"), start_new_session=True
            )
        except (OSError, ValueError) as error:
            print(f"cannot start {info.get_name()}: {error}", file=sys.stderr)
            self.bubble.set_label(_("{game} would not start. Pick another one!").format(game=info.get_name()))
            return
        ui.play("complete")
        self.bubble.set_label(_("Starting {game}…").format(game=info.get_name()))
        self.zip.set_pose("fly")
        # The game soon covers the launcher; no point animating behind it.
        GLib.timeout_add_seconds(6, lambda: self.zip.set_pose("rest") or GLib.SOURCE_REMOVE)
        GLib.timeout_add(500, self._watch_game)

    def running(self):
        """The game counts as running while anything in its process group
        lives: some games start through a script that exits right away."""
        if self.game is None:
            return False
        self.game.poll()
        try:
            os.killpg(self.game.pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def _watch_game(self):
        if self.running():
            return GLib.SOURCE_CONTINUE
        self.game = None
        self.zip.set_pose("rest")
        self.bubble.set_label(_("Pick a game!"))
        return GLib.SOURCE_REMOVE

    def stop_game(self):
        if not self.running():
            return
        pgid = self.game.pid
        try:
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            return

        # A hung game may ignore the polite request.
        def kill():
            try:
                os.killpg(pgid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            return GLib.SOURCE_REMOVE

        GLib.timeout_add_seconds(3, kill)

    def change_pin(self):
        def done(changed):
            self.overlay.close()
            if changed:
                self.bubble.set_label(_("Your new PIN is saved!"))

        change = pin_change.ChangePin(self.kid, self.pin_kind, done)
        self.overlay.show(change)
        change.grab_focus()

    def change_volume(self):
        card = ui.VolumeCard(self.volume, self.show_volume, self.overlay.close)
        self.overlay.show(card)
        card.louder.grab_focus()

    def show_volume(self, level):
        self.volume = level
        self.volume_button.set_visible(level is not None)
        if level is not None:
            self.volume_button.get_child().get_first_child().set_label(volume.emoji(level))

    def leave(self):
        self.stop_game()
        self.overlay.fade_to_sky(self.get_application().quit)

    def refresh(self):
        volume.read(self.show_volume)
        left = state.time_left(state.read_status().get(self.kid["user"]))
        self.time_left.set_visible(left is not None)
        if left is not None:
            text, low = left
            self.time_left.set_label(text)
            if low:
                self.time_left.add_css_class("low")
            else:
                self.time_left.remove_css_class("low")
            if low and not self.warned and self.game is None:
                self.warned = True
                self.bubble.set_label(_("Almost time to stop. Pick something quick!"))
        return GLib.SOURCE_CONTINUE


def main():
    config = state.load_config()
    kid = state.current_kid(config)
    ui.run("org.zoomies.Launcher", lambda app: Launcher(app, config, kid))
