{ lib, pkgs }:
{
  command,
  desktopName,
  fixedSize ? null,
  icon,
  name,
  prepare ? "",
}:
let
  play = pkgs.writeShellApplication {
    name = "play-${name}";
    runtimeInputs = [
      pkgs.coreutils
    ]
    ++ lib.optionals (fixedSize != null) (
      with pkgs;
      [
        util-linux
        wmctrl
        xauth
        xdotool
        xwayland
      ]
    );
    text =
      if fixedSize == null then
        ''
          ${prepare}
          exec ${command} "$@"
        ''
      else
        ''
          if [[ -z ''${WAYLAND_DISPLAY:-} ]]; then
            export WLR_BACKENDS=x11 WLR_RENDERER=pixman
            export ZOOMIES_DESKTOP_DISPLAY=$DISPLAY
            exec ${lib.getExe pkgs.cage} -d -- "$0" "$@"
          fi

          read -r screenWidth screenHeight < <(xdotool getdisplaygeometry)
          w=${toString fixedSize.width}
          h=${toString fixedSize.height}
          vw=$(( (h * screenWidth + screenHeight / 2) / screenHeight ))
          vh=$(( (w * screenHeight + screenWidth / 2) / screenWidth ))
          (( vw < w )) && vw=$w
          (( vh < h )) && vh=$h

          server=""
          game=""
          auth=$(mktemp "$XDG_RUNTIME_DIR/${name}.XXXXXXXX")
          cleanup() {
            if [[ -n $game ]]; then kill "$game" 2>/dev/null || true; fi
            if [[ -n $server ]]; then kill "$server" 2>/dev/null || true; fi
            rm -f "$auth"
          }
          trap cleanup EXIT
          trap 'exit 1' INT TERM HUP

          cookie=$(mcookie)
          xauth -f "$auth" <<<"add :0 . $cookie"
          exec {ready}< <(exec Xwayland -shm -fullscreen -geometry "''${vw}x$vh" \
            -auth "$auth" -nolisten tcp -displayfd 1)
          server=$!
          read -r -t 10 display <&"$ready"
          exec {ready}<&-
          xauth -f "$auth" <<<"add :$display . $cookie"

          if [[ -n ''${ZOOMIES_DESKTOP_DISPLAY:-} ]]; then
            for _ in {1..40}; do
              while read -r window _ _ title; do
                [[ $title == "Xwayland on :$display" ]] || continue
                DISPLAY=$ZOOMIES_DESKTOP_DISPLAY xdotool set_window --class ${lib.escapeShellArg name} \
                  --classname ${lib.escapeShellArg name} --name ${lib.escapeShellArg desktopName} "$window"
                break 2
              done < <(DISPLAY=$ZOOMIES_DESKTOP_DISPLAY wmctrl -l)
              sleep 0.05
            done
          fi

          export DISPLAY=:$display XAUTHORITY=$auth SDL_VIDEODRIVER=x11
          ${command} "$@" &
          game=$!
          timeout --foreground 15 xdotool search --sync --onlyvisible --limit 1 --class '.+' \
            windowmove "$(( (vw - w) / 2 ))" "$(( (vh - h) / 2 ))" windowfocus
          wait -n "$server" "$game"
        '';
  };
in
pkgs.makeDesktopItem {
  inherit desktopName name;
  categories = [ "Game" ];
  exec = lib.getExe play;
  icon = "${icon}";
}
