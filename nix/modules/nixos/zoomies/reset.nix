# A fresh home on every boot undoes whatever a kid changed by accident,
# while saves and drawings survive.
{ config, lib, ... }:

let
  cfg = config.zoomies;
in
{
  config = lib.mkIf (cfg.enable && cfg.resetHomes.enable) {
    systemd.services.zoomies-reset-homes = {
      after = [ "local-fs.target" ];
      before = [
        "greetd.service"
        "systemd-user-sessions.service"
      ];
      description = "Reset the kids' home directories";
      # Only at boot: rerunning it on a system switch would wipe the home
      # of a kid who is playing right now.
      restartIfChanged = false;
      serviceConfig = {
        # Kids added from the panel are not known at build time, so the
        # list comes from the merged profiles.
        ExecStart = "${cfg.package}/bin/zoomies-reset-home --all";
        RemainAfterExit = true;
        Type = "oneshot";
      };
      unitConfig.RequiresMountsFor = "/home";
      wantedBy = [ "multi-user.target" ];
    };
  };
  options.zoomies.resetHomes = {
    enable = lib.mkOption {
      default = true;
      description = "Wipe little kids' homes at boot, keeping only saves and projects.";
      type = lib.types.bool;
    };
    keep = lib.mkOption {
      default = [
        # Scratch projects: TurboWarp asks the kid where to save them.
        "*.sb3"
        ".config/emilia"
        ".config/gcompris-qt"
        ".config/kbreakoutrc"
        ".config/klicketyrc"
        ".config/supertuxkart"
        ".etr"
        ".local/share/GCompris"
        ".local/share/kbreakout"
        ".local/share/klickety"
        ".local/share/supertux2"
        ".local/share/supertuxkart"
        # How loud the kid left it.
        ".local/state/wireplumber"
        ".neverball"
        ".pingus"
        ".tuxpaint"
      ];
      description = ''
        Paths, relative to each kid's home, that survive the reset. An entry
        such as `*.sb3` keeps the files whose name ends that way, in any
        folder.
      '';
      type = lib.types.listOf lib.types.str;
    };
  };
}
