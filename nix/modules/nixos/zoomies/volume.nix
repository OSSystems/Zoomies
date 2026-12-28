# The keyboard's volume keys while a kid plays. Neither kind of session has a
# desktop that would handle them, and a game would keep them for itself.
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.zoomies;
in
{
  config = lib.mkIf cfg.enable {
    # The screens and the service change the volume with pactl.
    environment.systemPackages = [ pkgs.pulseaudio ];
    systemd.services.zoomies-volume-keys = {
      description = "Zoomies volume keys";
      path = [
        config.systemd.package
        pkgs.util-linux
        pkgs.pulseaudio
      ];
      serviceConfig = {
        ExecStart = "${cfg.package}/bin/zoomies-volume-keys";
        Restart = "always";
        RestartSec = 2;
      };
      wantedBy = [ "multi-user.target" ];
    };
  };
}
