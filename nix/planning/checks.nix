{
  pkgs,
  nixpkgs,
  module,
}:
let
  inherit (pkgs) lib;
  base = pkgs.open-webui;
  enabled = pkgs.open-webui-planning;
  inherit (enabled.planning) build web;
  fixture = ../../extensions/planning/planner-core/tests/fixtures/move-visit.json;
  env = p: pkgs.python3.withPackages (ps: [ (ps.toPythonModule p) ]);
  eval =
    extra:
    (nixpkgs.lib.nixosSystem {
      modules = [
        module
        {
          nixpkgs.pkgs = pkgs;
          boot.isContainer = true;
          system.stateVersion = lib.trivial.release;
          services.open-webui = {
            enable = true;
            declarative = {
              enable = true;
              planning.enable = true;
            };
          };
        }
        extra
      ];
    }).config;
  planned = eval { };
  explicit = eval { services.open-webui.package = base; };
  failed = c: map (a: a.message) (lib.filter (a: !a.assertion) c.assertions);
  unit = planned.systemd.units."open-webui.service".text;
in
assert lib.assertMsg (
  base.drvPath != enabled.drvPath
) "the planning package equals the base package";
assert lib.assertMsg (
  planned.services.open-webui.package.drvPath == enabled.drvPath
) "the module composes a different planning package than the overlay";
assert lib.assertMsg (failed planned == [ ]) "planning.enable fails: ${toString (failed planned)}";
assert lib.assertMsg (lib.hasInfix "-m planner_python" unit)
  "the unit runs no planner_python check";
assert lib.assertMsg
  (lib.any (lib.hasInfix "declarative.planning needs a package built with the planning engine") (
    failed explicit
  ))
  "an explicit base package with planning.enable is not refused";
{
  planning-packages =
    pkgs.runCommand "open-webui-planning-packages"
      {
        closure = pkgs.closureInfo { rootPaths = [ base ]; };
      }
      ''
        test ! -e ${base.frontend}/share/open-webui/planning
        if grep -q planner $closure/store-paths; then
          echo "the base package closure holds a planner path"
          exit 1
        fi
        if ${env base}/bin/python3 -c "import planner_python" 2>/dev/null; then
          echo "the base package imports planner_python"
          exit 1
        fi
        for f in build.json planner.js worker.js planner_web.js planner_web_bg.wasm; do
          test -s ${enabled.frontend}/share/open-webui/planning/$f
        done
        ${env enabled}/bin/python3 -m planner_python ${enabled.frontend}/share/open-webui/planning/build.json
        printf '{"build":"other","protocol":1}' > wrong.json
        if ${env enabled}/bin/python3 -m planner_python wrong.json 2>/dev/null; then
          echo "a wrong build identity passed the start check"
          exit 1
        fi
        touch $out
      '';
  planning-parity =
    pkgs.runCommand "open-webui-planning-parity"
      {
        nativeBuildInputs = [
          (pkgs.python3.withPackages (ps: [
            enabled.planning.python
            ps.playwright
            ps.brotli
          ]))
        ];
        PLAYWRIGHT_BROWSERS_PATH = pkgs.playwright-driver.browsers;
        PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS = "true";
      }
      ''
        export HOME="$TMPDIR/home"
        mkdir -p "$HOME" $out
        python3 -I ${./parity.py} ${web} ${fixture} ${build} $out
      '';
  plans =
    let
      py =
        p:
        pkgs.python3.withPackages (ps: [
          (ps.toPythonModule p)
          ps.pytest
        ]);
      test = "${../plans}/test_plans.py";
      code = map (f: "${enabled.src}/backend/open_webui/${f}") [
        "utils/plans.py"
        "routers/plans.py"
        "utils/fork.py"
      ];
      site = "${enabled}/${pkgs.python3.sitePackages}/open_webui";
    in
    pkgs.runCommand "open-webui-plans"
      {
        nativeBuildInputs = [ pkgs.ruff ];
        PLANS_FIXTURE = fixture;
        PLANS_BASE_PYTHON = "${py base}/bin/python3";
      }
      ''
        ruff check --isolated --no-cache --select E4,E7,E9,F,B ${../plans} ${toString code}
        ruff format --check --no-cache --config ${enabled.src}/pyproject.toml ${toString code}
        export HOME="$TMPDIR/home" PYTHONDONTWRITEBYTECODE=1
        mkdir -p "$HOME" $out
        PLANS_WORK="$TMPDIR/run" ${py enabled}/bin/python3 -m pytest -p no:cacheprovider -q ${test} \
          > $out/pytest.log 2>&1 || { cat $out/pytest.log; tail -c 4000 "$TMPDIR"/run/*/serve.log; exit 1; }
        tail -n 3 $out/pytest.log
        seed() {
          rm -rf "$TMPDIR/seed" "$TMPDIR/seed-run"
          mkdir "$TMPDIR/seed"
          cp -r ${site} "$TMPDIR/seed/"
          chmod -R u+w "$TMPDIR/seed"
          substituteInPlace "$TMPDIR/seed/open_webui/utils/plans.py" --replace-fail "$1" "$2"
          if PYTHONPATH="$TMPDIR/seed" PLANS_WORK="$TMPDIR/seed-run" ${py enabled}/bin/python3 -m pytest \
            -p no:cacheprovider -q -k "$3" ${test} > $out/seed-$4.log 2>&1; then
            cat $out/seed-$4.log; echo "the tests pass with $4 removed"; exit 1
          fi
          grep -q "$5" $out/seed-$4.log || { cat $out/seed-$4.log; exit 1; }
          grep -E "^FAILED" $out/seed-$4.log | sort -u
        }
        seed "if permission == 'write' and not await" "if False and not await" \
          "access_matrix and (rename or command)" write-check "2 failed"
        seed "Note.id == id, Note.updated_at == seen" "Note.id == id" \
          "concurrent" compare-and-set "1 failed"
      '';
  planning-canvas =
    let
      py =
        p: extra:
        pkgs.python3.withPackages (ps: [ (ps.toPythonModule p) ps.pytest ] ++ extra ps);
    in
    pkgs.runCommand "open-webui-planning-canvas"
      {
        PLANS_FIXTURE = fixture;
        PLANS_TESTS = ../plans;
        FONTCONFIG_FILE = pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts ]; };
        PLAYWRIGHT_BROWSERS_PATH = pkgs.playwright-driver.browsers;
        PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS = "true";
      }
      ''
        export HOME="$TMPDIR/home" PYTHONDONTWRITEBYTECODE=1 PLANS_WORK="$TMPDIR/run"
        mkdir -p "$HOME" $out
        ${py enabled (ps: [ ps.playwright ])}/bin/python3 -I ${./canvas.py} \
          ${enabled.frontend}/share/open-webui ${py base (_: [ ])}/bin/python3 \
          ${base.frontend}/share/open-webui $out \
          || { tail -c 4000 "$TMPDIR"/run/*/serve.log; exit 1; }
      '';
  planning-vm = pkgs.testers.runNixOSTest {
    name = "open-webui-planning";
    nodes.machine = {
      imports = [ module ];
      virtualisation = {
        memorySize = 3072;
        cores = 2;
        diskSize = 4096;
      };
      environment.systemPackages = [ pkgs.curl ];
      services.open-webui = {
        enable = true;
        environment = {
          WEBUI_SECRET_KEY = "synthetic-planning-vm";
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
          planning.enable = true;
        };
      };
    };
    testScript = ''
      import json
      machine.wait_for_unit("open-webui.service")
      machine.wait_for_open_port(8080)
      url = "http://127.0.0.1:8080"
      served = json.loads(machine.succeed(f"curl -sf {url}/planning/build.json"))
      assert served["build"] == "${build}", served
      kind = machine.succeed(f"curl -sf -o /dev/null -w '%{{content_type}}' {url}/planning/planner_web_bg.wasm")
      assert kind.startswith("application/wasm"), kind
      machine.succeed(f"curl -sf {url}/planning/planner.js | grep -q 'export async function connect'")
      machine.succeed(f"curl -sf {url}/planning/worker.js | grep -q planner_web.js")
      machine.succeed(f"curl -sf {url}/ | grep -qi '<html'")
      pre = machine.succeed("systemctl show -P ExecStartPre open-webui.service")
      assert "-m planner_python" in pre and "status=0" in pre, pre
      units = machine.succeed("systemctl list-units --all --plain --no-legend 'open-webui*' | wc -l").strip()
      assert units == "1", units
      listeners = machine.succeed("ss -Htlnp | grep -c ':8080 '").strip()
      assert listeners == "1", listeners
      machine.succeed("printf '{\"build\":\"other\",\"protocol\":1}' > /tmp/wrong.json")
      check = next(
          part.split(" ;")[0].rsplit(" ", 1)[0]
          for part in pre.split("argv[]=")[1:]
          if "-m planner_python" in part.split(" ;")[0]
      )
      machine.fail(f"{check} /tmp/wrong.json")
    '';
  };
}
