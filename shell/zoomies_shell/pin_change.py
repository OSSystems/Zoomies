"""A kid changing their own PIN: the one they have now, then the new one
twice, on the pad they use on the profile screen.

The launcher shows it over the games; on the older kids' desktop, the shelf
starts it as an app of its own.
"""

from . import admin, kid_pin, state, ui
from .i18n import _
from .ui import Gtk


class ChangePin(Gtk.Box):
    def __init__(self, kid, kind, on_done):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.kind = kind
        self.on_done = on_done
        self.old = self.new = None
        # Beside the title, as on the profile screen's pad, so the pad fits
        # on screens 800 pixels high.
        heading = Gtk.Box(spacing=16, halign=Gtk.Align.CENTER)
        heading.append(ui.avatar(kid, "small"))
        self.title = Gtk.Label(css_classes=["dialog-title"])
        heading.append(self.title)
        self.append(heading)
        self.pad = ui.PinPad(self.typed, kind=kind)
        self.append(self.pad)
        cancel = ui.big_button(_("Cancel"), "no", "✖")
        cancel.set_halign(Gtk.Align.CENTER)
        cancel.connect("clicked", lambda *_args: on_done(False))
        self.append(cancel)
        self.restart()

    def restart(self, message=""):
        self.old = self.new = None
        self.title.set_label(_("🔑 Your PIN now"))
        self.pad.say(message)

    def typed(self, pin):
        self.pad.say("")
        if self.old is None:
            self.old = pin
            self.title.set_label(_("🔑 Your new PIN"))
        elif self.new is None:
            self.new = pin
            self.title.set_label(_("🔑 The new PIN once more"))
        elif pin != self.new:
            self.new = None
            self.title.set_label(_("🔑 Your new PIN"))
            self.pad.say(_("The two PINs are different. Try again."))
        else:
            try:
                admin.request("change", socket_path=kid_pin.SOCKET, old=self.old, new=pin)
            except admin.Refused as error:
                self.restart(ui.reason(error))
                return
            self.on_done(True)

    def grab_focus(self):
        return self.pad.grab_focus()


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, config, kid):
        super().__init__(application=app, title=_("My PIN"))
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["page"])
        self.overlay = ui.Overlay(page, ui.sky(60, strength=0.6))
        self.set_child(self.overlay)
        current = kid_pin.own_kind()
        if current is None:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
            box.append(
                Gtk.Label(
                    label=_("🔑\nYou have no PIN. A grown-up can give you one."),
                    justify=Gtk.Justification.CENTER,
                    css_classes=["dialog-title"],
                )
            )
            ok = ui.big_button(_("OK"), "yes", "👍")
            ok.set_halign(Gtk.Align.CENTER)
            ok.connect("clicked", lambda *_args: app.quit())
            box.append(ok)
            self.overlay.show(box, modal=True)
            ok.grab_focus()
            return
        change = ChangePin(kid, current, lambda _changed: app.quit())
        self.overlay.show(change, modal=True)
        change.grab_focus()
        ui.when_ready(self, "zoomies-change-pin")


def main():
    config = state.load_config()
    kid = state.current_kid(config)
    ui.run("org.zoomies.ChangePin", lambda app: Window(app, config, kid))
