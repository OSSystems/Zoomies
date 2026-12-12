# Every session is a single fullscreen app inside cage: no panel, no window
# switching, and cage refuses VT switching, so there is nothing to escape to.
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.zoomies;
  kidGroups = [
    "zoomies-kids"
    "zoomies-older"
  ];
  kidCondition = lib.concatMapStringsSep " || " (group: "subject.isInGroup(\"${group}\")") kidGroups;
  pam = "${config.security.pam.package}/lib/security";
  greetdIncludesLogin =
    lib.versionAtLeast lib.trivial.release "26.11" && config.security.shadow.enable;

  # Cage clears to black until its window draws, a flash between the boot
  # splash and the greeter and whenever a game starts; it paints the sky.
  # It also lights the screen up black and draws one frame later, which on a
  # busy machine without a GPU leaves a second of black after the splash; it
  # lights the screen up with the sky already drawn.
  # At power off and restart it hands the screen to the splash in place;
  # see handover.
  cage = pkgs.cage.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [
      ./cage-sky.patch
      ./cage-first-frame.patch
      ./cage-handover.patch
    ];
  });

  # Run by cage once it stops, with cage's handle on the screen. When the
  # shell asked for the power off, cage keeps showing the bare sky it faded
  # to until the platform's splash has loaded behind it, says it is holding
  # the screen, and stays until the splash has taken it. Otherwise a holder
  # keeps the handle, and so cage's last frame, until the next screen has
  # drawn; logging out is not held up.
  handover = pkgs.writeShellScript "zoomies-handover" ''
    PATH=${lib.makeBinPath [ pkgs.coreutils ]}
    dir=/run/zoomies-splash
    wait_for() {
      for _ in $(seq 300); do
        [ -e "$dir/$1" ] && return 0
        sleep 0.01
      done
      return 1
    }
    # cage starts this ignoring the session's stop signals.
    [ -d "$dir" ] || exit 0
    if [ -e "$dir/requested" ]; then
      echo "zoomies-handover: keeping the sky up until the splash loads" >&2
      if ! wait_for ready; then
        echo "zoomies-handover: the splash did not load in time" >&2
        exit 0
      fi
      # Which compositor to take the screen from: cage, which runs this.
      echo "$PPID" > "$dir/holding"
      wait_for shown || echo "zoomies-handover: the splash did not take the screen" >&2
    elif [ -n "''${ZOOMIES_SCREEN_FD:-}" ]; then
      echo "zoomies-handover: keeping the last frame up until the next screen draws" >&2
      left=$(mktemp "$dir/left.XXXXXX")
      # Each screen marks its own file; others' may not be touched here.
      drawn() {
        for mark in "$dir"/drawn-*; do
          [ "$mark" -nt "$left" ] && return 0
        done
        return 1
      }
      (
        for _ in $(seq 1000); do
          drawn && break
          sleep 0.01
        done
        rm -f "$left"
      ) </dev/null >/dev/null 2>&1 &
    fi
  '';

  kiosk =
    name: program:
    pkgs.writeShellScript "zoomies-${name}-session" ''
      ${cfg.loadLocale}
      # Old GPUs without usable GL still get a desktop through llvmpipe.
      export WLR_RENDERER_ALLOW_SOFTWARE=1
      # There, GTK's GL renderer redraws the whole window on the CPU for
      # every moving cloud; its cairo renderer redraws only what moved.
      if [ -e /run/zoomies-gpu/software ]; then
        export GSK_RENDERER=cairo
      fi
      export ZOOMIES_HANDOVER=${handover}
      # Into the journal: any text on the screen wakes the text console,
      # which then flashes between the boot splash and the greeter.
      exec ${lib.getExe' config.systemd.package "systemd-cat"} -t zoomies-${name} \
        ${lib.getExe cage} -d -- ${program}
    '';
  # Palette entry 0 is the sky; the colour pair 0 on 0 becomes the default,
  # so later kernel messages draw invisibly too. No cursor, and no
  # blanking, which would turn it black again.
  paintSky = pkgs.writeShellScript "zoomies-paint-sky" ''
    printf '\033]P0B8ECFF\033[30;40m\033[8]\033[9;0]\033[?25l\033[H\033[2J' \
      > /dev/tty${toString config.services.greetd.settings.terminal.vt}
  '';
in
{
  config = lib.mkIf cfg.enable {
    environment.etc."polkit-1/rules.d/00-zoomies.rules".text = ''
      // Before NixOS's own rules, which would accept the grown-up's PIN
      // (a wheel password) from a kid's session and so let kids guess it.
      polkit.addAdminRule(function(action, subject) {
        if (${kidCondition}) {
          return ["unix-user:root"];
        }
      });
      // Lingering would keep a kid's programs running after their session
      // ends, outside screen time.
      polkit.addRule(function(action, subject) {
        if (action.id == "org.freedesktop.login1.set-self-linger" &&
            (${kidCondition})) {
          return polkit.Result.NO;
        }
      });
    '';
    # The CLIs let parents manage kids and time from a terminal or over SSH.
    environment.systemPackages = [
      cfg.package
      pkgs.foot
    ];
    fonts.packages = [
      pkgs.andika
      pkgs.noto-fonts-color-emoji
    ];
    security = {
      pam.services =
        let
          # PINs are short, so wrong guesses lock the account, the
          # grown-up's or a kid's, for a while, and the count survives
          # reboots and greeter restarts.
          faillock = "${pam}/pam_faillock.so";
          kidPin = "${cfg.package}/bin/zoomies-kid-pin";
          options = [
            "deny=5"
            "unlock_time=600"
            "dir=/var/lib/zoomies/faillock"
          ];
          lockout = {
            account.zoomies-faillock = {
              args = options;
              control = "required";
              modulePath = faillock;
              order = 10040;
            };
            auth = {
              zoomies-faillock-authfail = {
                args = [ "authfail" ] ++ options;
                control = "[default=die]";
                modulePath = faillock;
                order = config.security.pam.services.login.rules.auth.unix.order + 50;
              };
              zoomies-faillock-preauth = {
                args = [ "preauth" ] ++ options;
                control = "required";
                modulePath = faillock;
                order = 10010;
              };
            };
          };
        in
        {
          greetd = lib.mkMerge [
            (lib.mkIf greetdIncludesLogin {
              allowNullPassword = true;
              enableGnomeKeyring = lib.mkDefault config.services.gnome.gnome-keyring.enable;
              startSession = true;
              useDefaultRules = lib.mkForce true;
            })
            {
              rules = lib.mkMerge [
                (lib.mkIf greetdIncludesLogin (
                  lib.genAttrs [ "account" "auth" "password" "session" ] (_: {
                    login.enable = lib.mkForce false;
                  })
                ))
                lockout
                {
                  # Kids have no password: picking the avatar is the login,
                  # unless a grown-up gave the kid a PIN. Then the kid's PIN or
                  # the grown-ups PIN opens the account, and wrong ones count
                  # towards the kid's own lock. The rules run in this order,
                  # after faillock's preauth and ahead of every module that
                  # would prompt for a password, such as the early pam_unix
                  # that GNOME Keyring adds; the jumps count rules.
                  # greetd sets up the greeter's credentials without signing
                  # it in first, so these rules then run with every module
                  # answering PAM_IGNORE, or success for faillock. A jump on
                  # PAM_IGNORE would make that the stack's answer and keep the
                  # greeter from starting, so none jumps on it.
                  auth = {
                    zoomies-kid = {
                      args = [
                        "quiet"
                        "user"
                        "ingroup"
                        "zoomies-kids"
                      ];
                      control = "[success=1 ignore=ignore default=ignore]";
                      modulePath = "${pam}/pam_succeed_if.so";
                      order = 10020;
                    };
                    zoomies-kid-pin = {
                      args = [
                        "quiet"
                        "expose_authtok"
                        kidPin
                        "check"
                      ];
                      control = "[success=done ignore=ignore default=ignore]";
                      modulePath = "${pam}/pam_exec.so";
                      order = 10023;
                    };
                    zoomies-kid-pin-authfail = {
                      args = [ "authfail" ] ++ options;
                      control = "[success=ok default=die]";
                      modulePath = faillock;
                      order = 10024;
                    };
                    zoomies-kid-without-pin = {
                      args = [
                        "quiet"
                        kidPin
                        "open"
                      ];
                      control = "sufficient";
                      modulePath = "${pam}/pam_exec.so";
                      order = 10022;
                    };
                    # Not a kid: on to the grown-ups' rules.
                    zoomies-older-kid = {
                      args = [
                        "quiet"
                        "user"
                        "ingroup"
                        "zoomies-older"
                      ];
                      control = "[success=ok ignore=ignore default=3]";
                      modulePath = "${pam}/pam_succeed_if.so";
                      order = 10021;
                    };
                  };
                }
              ];
            }
          ];
          # Older kids can reach a text console from their desktop.
          login.rules = lockout;
          # Over SSH the password is the PIN too.
          sshd.rules = lib.mkIf cfg.remoteAccess.enable lockout;
          # Kids could otherwise guess the PIN with su; grown-ups use sudo.
          su.requireWheel = true;
          zoomies-grown-up-pin.text = ''
            auth requisite ${pam}/pam_rootok.so
            auth required ${faillock} preauth ${lib.concatStringsSep " " options}
            auth [success=1 default=bad] ${pam}/pam_unix.so
            auth [default=die] ${faillock} authfail ${lib.concatStringsSep " " options}
            auth sufficient ${faillock} authsucc ${lib.concatStringsSep " " options}
            auth required ${pam}/pam_deny.so
          '';
          # The grown-ups PIN typed on a kid's PIN pad: the check there asks
          # this, so wrong tries count towards the grown-ups lock too. Only
          # root may ask.
          # A kid's PIN, asked before the kid changes it, so wrong ones
          # count towards the kid's lock. Only root may ask.
          zoomies-kid-pin.text = ''
            auth requisite ${pam}/pam_rootok.so
            auth required ${faillock} preauth ${lib.concatStringsSep " " options}
            auth [success=1 default=bad] ${pam}/pam_exec.so quiet expose_authtok ${kidPin} own
            auth [default=die] ${faillock} authfail ${lib.concatStringsSep " " options}
            auth sufficient ${faillock} authsucc ${lib.concatStringsSep " " options}
            auth required ${pam}/pam_deny.so
          '';
          # greetd fails a locked account just like a wrong PIN, apart from
          # a note in the system's language, so the admin service asks this
          # for the greeter. It reads the count without adding to it, and
          # only root may ask: it ends in pam_permit.
          zoomies-pin-lock.text = ''
            auth requisite ${pam}/pam_rootok.so
            auth required ${faillock} preauth nodelay ${lib.concatStringsSep " " options}
            auth required ${pam}/pam_permit.so
          '';
        };
      polkit.enable = true;
    };
    services.greetd = {
      enable = true;
      # The boot splash hands the screen to cage without quitting, and leaves
      # once the greeter has drawn: quitting earlier gives the screen back to
      # the kernel's black console for a moment.
      greeterManagesPlymouth = config.boot.plymouth.enable;
      settings.default_session = {
        command = kiosk "greeter" "${cfg.package}/bin/zoomies-greeter";
        user = "greeter";
      };
    };
    systemd = {
      services = {
        # "idle" holds the greeter back up to 5 s for boot messages to settle on
        # a text console; the kiosk draws its own screen, so that is only a
        # black screen at the end of the boot.
        greetd.serviceConfig.Type = lib.mkForce "simple";
        plymouth-quit = lib.mkIf config.boot.plymouth.enable {
          after = [ "display-manager.service" ];
          serviceConfig = {
            # Leaving, the splash puts back the black it found on the
            # greeter's console.
            ExecStartPost = "-${pkgs.writeShellScript "zoomies-repaint-sky" ''
              ${lib.getExe' pkgs.coreutils "timeout"} 10 ${pkgs.runtimeShell} -c \
                'while ${lib.getExe' config.boot.plymouth.package "plymouth"} --ping; do sleep 0.05; done'
              ${paintSky}
            ''}";
            ExecStartPre = "-${lib.getExe' pkgs.coreutils "timeout"} 60 ${pkgs.runtimeShell} -c 'until ls /run/user/*/zoomies-greeter-ready; do sleep 0.1; done'";
            # Plymouth's own unit gives up after 20 s, before this wait does
            # on a slow first start; the splash then never quits nor gives
            # the console its sky back.
            TimeoutStartSec = 90;
          };
        };
        # Whenever nobody holds the screen, between the boot splash and the
        # greeter or between two sessions, any text on the greeter's console
        # wakes the kernel's, which shows it: black, with any kernel message
        # on it. greetd writes there as it starts each session, so this
        # happens. The console's black is made the sky's colour, and so is
        # its text, so that moment looks like the sky on either side of it.
        # Painting it before the display manager starts happens behind the
        # boot splash; setting the consoles up resets them, so it waits for
        # that.
        zoomies-console-sky = {
          after = [ "systemd-vconsole-setup.service" ];
          before = [
            "display-manager.service"
            "zoomies-splash-takeoff.service"
          ];
          description = "Paint the greeter's console as the sky";
          path = [
            config.systemd.package
            pkgs.gnugrep
          ];
          script = ''
            udevadm settle --timeout=10 || true
            settled=0
            for _ in $(seq 200); do
              if systemctl list-jobs --no-legend | grep -q systemd-vconsole-setup; then
                settled=0
              elif [ "$((settled += 1))" -ge 3 ]; then
                break
              fi
              sleep 0.05
            done
            ${paintSky}
          '';
          serviceConfig = {
            RemainAfterExit = true;
            TimeoutStartSec = 60;
            Type = "oneshot";
          };
          wantedBy = [ "display-manager.service" ];
        };
        # Asking Mesa takes half a second, too long for every login, so it is
        # asked once, early in the boot, while the rest of the system starts.
        zoomies-gpu = {
          before = [ "display-manager.service" ];
          description = "Check whether Zoomies draws without a GPU";
          script = ''
            if ${lib.getExe' pkgs.mesa-demos "eglinfo"} -B -p surfaceless 2>/dev/null |
              ${lib.getExe pkgs.gnugrep} -qE 'renderer: (llvmpipe|softpipe)'; then
              touch /run/zoomies-gpu/software
            fi
          '';
          serviceConfig = {
            RemainAfterExit = true;
            RuntimeDirectory = "zoomies-gpu";
            RuntimeDirectoryPreserve = true;
            Type = "oneshot";
          };
          wantedBy = [ "display-manager.service" ];
        };
      };
      tmpfiles.rules = [ "d /var/lib/zoomies/faillock 0700 root root -" ];
    };
    users = lib.mkIf (cfg.parent.user != null) {
      groups.zoomies-parents = { };
      users.${cfg.parent.user} = {
        description = "Grown-up";
        extraGroups = [
          "wheel"
          "zoomies-parents"
        ]
        ++ lib.optional config.networking.networkmanager.enable "networkmanager";
        isNormalUser = true;
      };
    };
    zoomies.sessions = {
      kid = kiosk "kid" "${cfg.package}/bin/zoomies-launcher";
      parent = kiosk "parent" "${cfg.package}/bin/zoomies-parent";
    };
  };
}
