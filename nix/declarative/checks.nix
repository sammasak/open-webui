{
  pkgs,
  nixpkgs,
  module,
}:
let
  inherit (pkgs) lib;
  fixtures = import ./fixtures.nix // {
    example = {
      modules = [ ./example.nix ];
      expect = "ok";
    };
  };
  base = {
    imports = [ module ];
    nixpkgs.pkgs = pkgs;
    boot.isContainer = true;
    system.stateVersion = lib.trivial.release;
    services.open-webui = {
      enable = true;
      package = pkgs.open-webui;
    };
  };
  eval = modules: (nixpkgs.lib.nixosSystem { modules = [ base ] ++ modules; }).config;
  probe =
    f:
    let
      c = eval f.modules;
      failed = map (a: a.message) (lib.filter (a: !a.assertion) c.assertions);
      r = builtins.tryEval (builtins.deepSeq c.systemd.units."open-webui.service".text failed);
    in
    if !r.success then
      "error"
    else if r.value == [ ] then
      "ok"
    else
      lib.concatStringsSep "\n" r.value;
  results = lib.mapAttrs (_: probe) fixtures;
  wrong = lib.filterAttrs (
    n: f:
    if
      lib.elem f.expect [
        "ok"
        "error"
      ]
    then
      results.${n} != f.expect
    else
      !(lib.hasInfix f.expect results.${n})
  ) fixtures;
  valid = eval fixtures.valid.modules;
  unit = valid.systemd.services.open-webui;
  managed = lib.importJSON unit.environment.OPEN_WEBUI_MANAGED_CONFIG;
  presets =
    (eval [
      {
        services.open-webui.declarative = {
          enable = true;
          models.synthetic-planner = {
            name = "Synthetic Planner";
            base_model_id = "synthetic-base";
            params.temperature = 0.2;
          };
        };
      }
    ]).systemd.services.open-webui;
  rendered = {
    ENABLE_LDAP = "True";
    ENABLE_CALENDAR_PUBLISHING = "False";
    USER_PERMISSIONS_CHAT_FILE_UPLOAD = "False";
    WEB_SEARCH_ENGINE = "searxng";
    AUTOMATION_CODE_TIMEOUT = "45";
    ENABLE_TOOL_SANDBOX = "True";
    TOOL_SANDBOX_ENGINE = "monty";
    TOOL_SERVER_CONNECTIONS = ''[{"type":"mcp","url":"http://127.0.0.1:8099/mcp"}]'';
  };
in
assert lib.assertMsg (wrong == { })
  "declarative fixtures: ${builtins.toJSON (lib.mapAttrs (n: _: results.${n}) wrong)}";
assert lib.assertMsg (
  lib.intersectAttrs rendered unit.environment == rendered
) "rendered environment: ${builtins.toJSON (lib.intersectAttrs rendered unit.environment)}";
assert lib.assertMsg (
  lib.sort lib.lessThan managed == [
    "audio.stt.deepgram.api_key"
    "automations.code_timeout"
    "calendar.enable"
    "calendar.publishing.enable"
    "ldap.enable"
    "tool_server.connections"
    "tools.sandbox.enable"
    "tools.sandbox.engine"
    "user.permissions"
    "web.search.engine"
  ]
) "managed keys: ${builtins.toJSON managed}";
assert lib.assertMsg (
  unit.serviceConfig.LoadCredential == [ "DEEPGRAM_API_KEY:/run/keys/deepgram" ]
  && !(unit.environment ? DEEPGRAM_API_KEY)
) "the Deepgram credential is not a runtime credential";
assert lib.assertMsg (
  lib.importJSON presets.environment.OPEN_WEBUI_MANAGED_MODELS == {
    synthetic-planner = {
      name = "Synthetic Planner";
      base_model_id = "synthetic-base";
      params.temperature = 0.2;
      meta = { };
      access_grants = [ ];
      is_active = true;
      adopt = false;
    };
  }
  && lib.hasSuffix " -m open_webui.utils.managed_models apply" (
    toString presets.serviceConfig.ExecStartPre
  )
  && !(unit.environment ? OPEN_WEBUI_MANAGED_MODELS)
  && !(lib.hasInfix "managed_models" (toString (unit.serviceConfig.ExecStartPre or "")))
) "model presets: ${builtins.toJSON presets.environment.OPEN_WEBUI_MANAGED_MODELS or null}";
{
  declarative-eval = pkgs.writeText "open-webui-declarative-eval.json" (builtins.toJSON results);
  declarative-options =
    (pkgs.nixosOptionsDoc {
      options = (nixpkgs.lib.nixosSystem { modules = [ base ]; }).options.services.open-webui.declarative;
    }).optionsCommonMark;
  declarative-vm = pkgs.testers.runNixOSTest {
    name = "open-webui-declarative";
    nodes.machine =
      { lib, ... }:
      {
        imports = [ module ];
        virtualisation = {
          memorySize = 3072;
          cores = 2;
          diskSize = 4096;
        };
        environment.systemPackages = [
          pkgs.curl
          pkgs.sqlite
        ];
        systemd.services.open-webui.wantedBy = lib.mkForce [ ];
        services.open-webui = {
          enable = true;
          package = pkgs.open-webui;
          environment = {
            WEBUI_SECRET_KEY = "synthetic-declarative-vm";
            OFFLINE_MODE = "True";
            HF_HUB_OFFLINE = "1";
            TRANSFORMERS_OFFLINE = "1";
            BYPASS_EMBEDDING_AND_RETRIEVAL = "True";
            ENABLE_OLLAMA_API = "False";
            ENABLE_OPENAI_API = "False";
            ENABLE_VERSION_UPDATE_CHECK = "False";
          };
          declarative = {
            enable = true;
            settings.ldap.enable = true;
            secretFiles.audio.stt.deepgram.api_key = "/run/keys/deepgram";
            models.synthetic-vm-preset = {
              name = "Synthetic VM Preset";
              base_model_id = "synthetic-base";
            };
          };
        };
        specialisation.plain.configuration.services.open-webui.declarative.enable = lib.mkForce false;
      };
    testScript = builtins.readFile ./vm.py;
  };
}
