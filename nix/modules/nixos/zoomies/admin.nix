# The panel and the first-boot wizard run unprivileged; this root service
# does the few things they need root for: creating kid accounts, setting
# the PINs, the network and remote access. Only the grown-up and the greeter
# can reach its socket.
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
  config = lib.mkIf (cfg.enable && cfg.parent.user != null) {
    assertions = [
      {
        # Accounts and the PIN made at runtime would be undone by the next
        # system activation.
        assertion = config.users.mutableUsers;
        message = ''
          Zoomies creates kid accounts and sets the PIN at runtime, which
          needs users.mutableUsers; for kids set only in the configuration,
          set zoomies.parent.user = null.
        '';
      }
    ];
    systemd = {
      services.zoomies-admin = {
        description = "Zoomies profiles and PIN";
        path = [
          config.systemd.package
          pkgs.iproute2
          pkgs.pamtester
          pkgs.procps
          pkgs.shadow
        ];
        serviceConfig = {
          ExecStart = "${cfg.package}/bin/zoomies-profile serve";
          Restart = "on-failure";
        };
      };
      # Kids must stay out of every group but their own, so they change
      # their PIN through a socket of their own, which only does that.
      services.zoomies-kid-pin = {
        description = "Zoomies kids changing their PIN";
        serviceConfig = {
          ExecStart = "${cfg.package}/bin/zoomies-kid-pin serve";
          Restart = "on-failure";
        };
      };
      sockets.zoomies-admin = {
        socketConfig = {
          ListenStream = "/run/zoomies-admin.sock";
          SocketGroup = "zoomies-setup";
          SocketMode = "0660";
        };
        wantedBy = [ "sockets.target" ];
      };
      sockets.zoomies-kid-pin = {
        socketConfig = {
          ListenStream = "/run/zoomies-kid-pin.sock";
          SocketMode = "0666";
        };
        wantedBy = [ "sockets.target" ];
      };
    };
    users = {
      groups.zoomies-setup.members = [
        "greeter"
        cfg.parent.user
      ];
      users.${cfg.parent.user}.initialHashedPassword = lib.mkIf (
        cfg.parent.initialHashedPassword != null
      ) cfg.parent.initialHashedPassword;
    };
  };
}
