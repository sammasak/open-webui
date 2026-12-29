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
  models = cfg.declarative.models;
  python = pkgs.python3.withPackages (ps: [ (ps.toPythonModule cfg.package) ]);
  planning = pkgs.callPackage ../planning {
    open-webui = pkgs.callPackage ../package.nix { src = import ../source.nix { inherit lib; }; };
  };
  option =
    type: default: description:
    lib.mkOption { inherit type default description; };
  preset = lib.types.submodule {
    options = {
      name = lib.mkOption {
        type = lib.types.str;
        description = "display name; changing it renames the record in place";
      };
      base_model_id = option (lib.types.nullOr lib.types.str) null "model the preset wraps";
      params =
        option (pkgs.formats.json { }).type { }
          "inference parameters, as the workspace editor stores them";
      meta = option (pkgs.formats.json { }).type { } "non-secret metadata such as description and tags";
      access_grants = option (lib.types.listOf (lib.types.attrsOf lib.types.str)) [
      ] "grants with principal_type, principal_id and permission";
      is_active = option lib.types.bool true "whether users can select the preset";
      adopt =
        option lib.types.bool false
          "take over an existing record with this ID that this configuration did not create";
    };
  };
in
{
  options.services.open-webui.declarative = {
    enable = lib.mkEnableOption "settings managed by this configuration; a managed key ignores its stored value, and unmanaged keys keep the database";
    inherit (settings.options) settings secretFiles;
    models = option (lib.types.nullOr (lib.types.attrsOf preset)) null ''
      workspace model presets keyed by model ID, applied through the app's model layer before each start; null leaves
      presets alone, and a preset removed from a non-null set is deactivated, not deleted
    '';
    planning.enable = lib.mkEnableOption "the planning engine: the native planner_python module in the service's Python environment and the planner worker assets served at /planning/, checked against one build identity before each start; remote calls stay off";
  };
  config = lib.mkIf (cfg.enable && cfg.declarative.enable) {
    services.open-webui.package = lib.mkIf cfg.declarative.planning.enable (
      lib.mkDefault planning.package
    );
    assertions = [
      {
        assertion = cfg.declarative.planning.enable -> cfg.package ? planning;
        message = "services.open-webui.declarative.planning needs a package built with the planning engine; leave services.open-webui.package unset or use the open-webui-planning package";
      }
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
      environment =
        out.environment
        // {
          OPEN_WEBUI_MANAGED_CONFIG = "${pkgs.writeText "open-webui-managed.json" (
            builtins.toJSON out.managed
          )}";
        }
        // lib.optionalAttrs (models != null) {
          OPEN_WEBUI_MANAGED_MODELS = "${pkgs.writeText "open-webui-models.json" (builtins.toJSON models)}";
        };
      serviceConfig = lib.mkMerge [
        (lib.mkIf (out.credentials != [ ]) {
          LoadCredential = out.credentials;
          ExecStart = lib.mkForce "${credentials} ${lib.getExe cfg.package} serve --host \"${cfg.host}\" --port ${toString cfg.port}";
        })
        (lib.mkIf cfg.declarative.planning.enable {
          ExecStartPre = [
            "${python.interpreter} -m planner_python ${cfg.package.frontend}/share/open-webui/planning/build.json"
          ];
        })
        (lib.mkIf (models != null) {
          ExecStartPre = [
            "${
              lib.optionalString (out.credentials != [ ]) "${credentials} "
            }${pkgs.coreutils}/bin/env FRONTEND_BUILD_DIR=${cfg.package.frontend}/share/open-webui ${python.interpreter} -m open_webui.utils.managed_models apply"
          ];
        })
      ];
    };
  };
}
