{ lib, pkgs }:
{
  command,
  desktopName,
  icon,
  name,
  prepare ? "",
}:
let
  play = pkgs.writeShellApplication {
    name = "play-${name}";
    runtimeInputs = [ pkgs.coreutils ];
    text = ''
      ${prepare}
      exec ${command} "$@"
    '';
  };
in
pkgs.makeDesktopItem {
  inherit desktopName name;
  categories = [ "Game" ];
  exec = lib.getExe play;
  icon = "${icon}";
}
