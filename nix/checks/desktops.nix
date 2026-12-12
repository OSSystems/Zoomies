{
  flake,
  lib,
  pkgs,
  ...
}:

let
  waylandSession =
    (pkgs.writeTextDir "share/wayland-sessions/test-wayland.desktop" ''
      [Desktop Entry]
      Name=Test Wayland
      Exec=${lib.getExe pkgs.cage} -- ${lib.getExe pkgs.foot} --title zoomies-test-wayland
      DesktopNames=TestWayland;
    '').overrideAttrs
      (old: {
        passthru = (old.passthru or { }) // {
          providedSessions = [ "test-wayland" ];
        };
      });
in
pkgs.testers.runNixOSTest {
  globalTimeout = 900;
  meta.platforms = [ "x86_64-linux" ];
  name = "zoomies-desktops";
  nodes.machine = {
    environment.systemPackages = [ pkgs.pam ];
    imports = [ flake.nixosModules.zoomies ];
    services = {
      displayManager.sessionPackages = [ waylandSession ];
      xserver = {
        desktopManager.xterm.enable = true;
        enable = true;
      };
    };
    users.users = {
      bruna = {
        isNormalUser = true;
        password = "sunflower";
      };
      rui = {
        isNormalUser = true;
        password = "owl";
      };
    };
    virtualisation = {
      memorySize = 2048;
      qemu.options = [
        "-vga none"
        "-device virtio-vga"
      ];
    };
    zoomies = {
      desktopSessions = {
        bruna = {
          avatar = "🌻";
          name = "Bruna";
          session = "xterm";
        };
        rui = {
          avatar = "🦉";
          name = "Rui";
          session = "test-wayland";
        };
      };
      enable = true;
      games = lib.mkForce [ ];
      kids.ana.name = "Ana";
      older.apps = lib.mkForce [ ];
      parent.initialHashedPassword = "$y$j9T$3WW/k1HS/Ed6c6kwRa2ZP/$rNZyoGDfB9pcnRP3J/BeYYy2AjCMPPQ4CVQgZnLVdz3";
    };
  };
  testScript = ''
    def wait_for_greeter():
        machine.wait_until_succeeds(
            'kill -0 "$(cat /run/user/$(id -u greeter)/zoomies-greeter-ready)"', timeout=120
        )


    def session(user, prop):
        return machine.succeed(
            f"loginctl show-session -p {prop} --value $(loginctl show-user -p Display --value {user})"
        ).strip()


    def log_out(user):
        machine.succeed(f"loginctl terminate-user {user}")
        machine.wait_until_fails(f"pgrep -u {user}")
        wait_for_greeter()


    def open_desktop(tabs, password):
        machine.succeed("systemctl restart greetd")
        wait_for_greeter()
        for _ in range(tabs):
            machine.send_key("tab")
        machine.send_key("ret")
        machine.sleep(2)
        machine.send_chars(f"{password}\n")


    machine.start()
    wait_for_greeter()

    with subtest("a wrong password keeps the desktop closed and counts as a try"):
        open_desktop(1, "daisy")
        machine.sleep(5)
        machine.fail("pgrep -u bruna")
        machine.succeed("faillock --dir /var/lib/zoomies/faillock --user bruna | grep -q '[0-9]-[0-9]'")

    with subtest("a grown-up opens an X11 desktop"):
        open_desktop(1, "sunflower")
        machine.wait_until_succeeds("pgrep -u bruna -f bin/xterm", timeout=60)
        t.assertEqual(session("bruna", "Type"), "x11")
        t.assertEqual(session("bruna", "Desktop"), "xterm")
        log_out("bruna")

    with subtest("a grown-up opens a Wayland desktop"):
        open_desktop(2, "owl")
        machine.wait_until_succeeds("pgrep -u rui -f bin/foot", timeout=60)
        t.assertEqual(session("rui", "Type"), "wayland")
        machine.succeed(
            "grep -qz XDG_CURRENT_DESKTOP=TestWayland /proc/$(pgrep -u rui -n -f bin/foot)/environ"
        )
        log_out("rui")

    with subtest("a kid still goes straight in"):
        machine.succeed("systemctl restart greetd")
        wait_for_greeter()
        machine.send_key("ret")
        machine.wait_until_succeeds("pgrep -u ana -f zoomies-launcher", timeout=60)
  '';
}
