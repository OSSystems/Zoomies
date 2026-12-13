{ lib, pkgs }:

let
  gameLauncher = import ./game-launcher.nix { inherit lib pkgs; };

  neverballEntry =
    pkg: name: desktopName:
    gameLauncher {
      inherit desktopName name;
      command = "${pkg}/bin/${name}";
      icon = "${pkg}/share/neverball/data/icon/${name}.png";
      prepare = ''
        if [[ -n ''${WAYLAND_DISPLAY:-} ]]; then
          export SDL_VIDEODRIVER=wayland
        fi
        dir="$HOME/.neverball"
        mkdir -p "$dir"
        settings="$dir/neverballrc"
        tmp=$(mktemp "$dir/neverballrc.XXXXXXXX")
        if [[ -f $settings ]]; then
          ${lib.getExe pkgs.gawk} '$1 !~ /^(fullscreen|highdpi)$/' "$settings" > "$tmp"
        fi
        printf 'fullscreen 1\nhighdpi 0\n' >> "$tmp"
        mv -T "$tmp" "$settings"
      '';
    };

  withEntries =
    pkg: entries:
    pkgs.symlinkJoin {
      inherit (pkg) meta name;
      paths = [ pkg ] ++ entries;
    };

  withIcon =
    pkg: desktop: icon:
    pkgs.symlinkJoin {
      inherit (pkg) meta name;
      paths = [ pkg ];
      postBuild = ''
        rm $out/share/applications/${desktop}
        sed 's|^Icon=.*|Icon=${pkg}/${icon}|' ${pkg}/share/applications/${desktop} \
          > $out/share/applications/${desktop}
      '';
    };

  fixups = {
    neverball =
      pkg:
      withEntries pkg [
        (neverballEntry pkg "neverball" "Neverball")
        (neverballEntry pkg "neverputt" "Neverputt")
      ];
    tuxpaint = pkg: withIcon pkg "tuxpaint.desktop" "share/tuxpaint/images/tuxpaint-icon.svg";
  };
in
pkg: (fixups.${lib.getName pkg} or lib.id) pkg
