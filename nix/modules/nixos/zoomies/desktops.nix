{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.zoomies;
  sessionData = config.services.displayManager.sessionData;
  kidUsers = lib.attrNames cfg.kids;
in
{
  config = lib.mkIf (cfg.enable && cfg.desktopSessions != { }) {
    assertions = lib.concatLists (
      lib.mapAttrsToList (user: desktop: [
        {
          assertion = lib.elem desktop.session sessionData.sessionNames;
          message = ''
            zoomies.desktopSessions.${user}.session is ${desktop.session}, which is
            not an installed session. Installed sessions:
              ${lib.concatStringsSep "\n  " sessionData.sessionNames}
          '';
        }
        {
          assertion = config.users.users ? ${user} && config.users.users.${user}.isNormalUser;
          message = "zoomies.desktopSessions.${user} needs a normal user account called ${user}.";
        }
        {
          assertion = !(lib.elem user kidUsers) && user != cfg.parent.user;
          message = "zoomies.desktopSessions.${user} is a kid or the grown-ups PIN account.";
        }
      ]) cfg.desktopSessions
    );
    services.xserver.displayManager.startx.enable = lib.mkIf config.services.xserver.enable true;
    zoomies.sessions.desktop = lib.getExe (
      pkgs.writeShellApplication {
        name = "zoomies-desktop-session";
        runtimeInputs = [
          pkgs.coreutils
          pkgs.gnused
          pkgs.xinit
        ];
        text = ''
          name=$1
          share=${sessionData.desktops}/share
          if [ -e "$share/wayland-sessions/$name.desktop" ]; then
            kind=wayland
            file=$share/wayland-sessions/$name.desktop
          else
            kind=x11
            file=$share/xsessions/$name.desktop
          fi
          command=$(sed -n 's/^Exec=//p' "$file" | head -n 1)
          desktops=$(sed -n 's/^DesktopNames=//p' "$file" | head -n 1)
          export XDG_SESSION_DESKTOP=$name
          if [ -n "$desktops" ]; then
            desktops=''${desktops%;}
            export XDG_CURRENT_DESKTOP=''${desktops//;/:}
          fi
          if [ "$kind" = wayland ]; then
            exec ${sessionData.wrapper} "$command"
          fi
          exec startx ${sessionData.wrapper} "$command" -- -keeptty vt"$XDG_VTNR"
        '';
      }
    );
  };
}
