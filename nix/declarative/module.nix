{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.services.open-webui;
  version = (lib.importJSON ../../package.json).version;
  settings = import ../settings/render.nix {
    inherit lib;
    inherit (pkgs) formats;
    registry = lib.importJSON (../settings + "/v${version}.json");
  };
  out = settings.render { inherit (cfg.declarative) settings secretFiles; };
  credentials = pkgs.writeShellScript "open-webui-credentials" ''
    for f in "$CREDENTIALS_DIRECTORY"/*; do
      export "''${f##*/}=$(< "$f")"
    done
    exec "$@"
  '';
in
{
  options.services.open-webui.declarative = {
    enable = lib.mkEnableOption "settings managed by this configuration; a managed key ignores its stored value, and unmanaged keys keep the database";
    inherit (settings.options) settings secretFiles;
  };
  config = lib.mkIf (cfg.enable && cfg.declarative.enable) {
    assertions = [
      {
        assertion = cfg.package.version == version;
        message = "services.open-webui.declarative describes Open WebUI ${version}, the package is ${cfg.package.version}";
      }
      {
        assertion = out.inline == [ ];
        message = "services.open-webui.declarative.settings holds secrets inline: ${toString out.inline}; use secretFiles";
      }
      {
        assertion = out.twice == [ ];
        message = "services.open-webui.declarative sets both settings and secretFiles for: ${toString out.twice}";
      }
      {
        assertion = out.stored == [ ];
        message = "services.open-webui.declarative.secretFiles point into the Nix store: ${toString out.stored}";
      }
      {
        assertion = out.incompatible == [ ];
        message = "services.open-webui.declarative.settings: ${lib.concatStringsSep "; " out.incompatible}";
      }
      {
        assertion = lib.intersectLists (lib.attrNames cfg.environment) settings.secretEnv == [ ];
        message = "services.open-webui.environment holds secret variables: ${toString (lib.intersectLists (lib.attrNames cfg.environment) settings.secretEnv)}; use declarative.secretFiles or environmentFile";
      }
    ];
    systemd.services.open-webui = {
      environment = out.environment // {
        OPEN_WEBUI_MANAGED_CONFIG = "${pkgs.writeText "open-webui-managed.json" (
          builtins.toJSON out.managed
        )}";
      };
      serviceConfig = lib.mkIf (out.credentials != [ ]) {
        LoadCredential = out.credentials;
        ExecStart = lib.mkForce "${credentials} ${lib.getExe cfg.package} serve --host \"${cfg.host}\" --port ${toString cfg.port}";
      };
    };
  };
}
