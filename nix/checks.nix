{
  pkgs,
  nixpkgs,
  overlay,
}:
let
  inherit (pkgs) lib;
  inherit (pkgs.stdenv.hostPlatform) system;
  pkg = pkgs.open-webui;
  maps = pkgs.open-webui-maps;
  only =
    names:
    import nixpkgs {
      inherit system;
      overlays = [ overlay ];
      config.allowUnfreePredicate = p: lib.elem (lib.getName p) names;
    };
  evaluates = p: (builtins.tryEval p.drvPath).success;
  pinned = import ./upstream.nix;
  upstream = pkgs.fetchFromGitHub {
    owner = "open-webui";
    repo = "open-webui";
    inherit (pinned) tag hash;
  };
  env = pkgs.python3.withPackages (ps: [ (ps.toPythonModule pkg) ]);
  backend = pkg.overridePythonAttrs (_: {
    makeWrapperArgs = [ ];
  });
  py = pkgs.python3.withPackages (ps: [
    (ps.toPythonModule backend)
    ps.pytest
  ]);
in
assert lib.assertMsg (
  pinned.tag == "v${pkg.version}"
) "upstream.nix names ${pinned.tag}, the package is ${pkg.version}";
assert lib.assertMsg (!pkg.meta.license.free) "the Open WebUI licence is no longer marked unfree";
assert lib.assertMsg (
  !evaluates
    (import nixpkgs {
      inherit system;
      overlays = [ overlay ];
    }).open-webui
) "open-webui evaluates without an unfree opt-in";
assert lib.assertMsg (
  !evaluates (only [ "open-webui-other" ]).open-webui
) "open-webui evaluates under another package's opt-in";
assert lib.assertMsg (evaluates
  (only [ "open-webui" ]).open-webui
) "open-webui does not evaluate under its own opt-in";
assert lib.assertMsg (evaluates
  (only [ ]).open-webui-maps
) "open-webui-maps needs an unfree opt-in";
{
  package =
    pkgs.runCommand "open-webui-package-check"
      {
        nativeBuildInputs = [ pkgs.ruff ];
      }
      ''
        ruff check --isolated --no-cache --select E4,E7,E9,F,B ${./tests}
        export HOME="$TMPDIR/home" DATA_DIR="$TMPDIR/data" PYTHONDONTWRITEBYTECODE=1
        export WEBUI_SECRET_KEY=open-webui-package-check STATIC_DIR="$TMPDIR/static"
        export FRONTEND_BUILD_DIR=${pkg.frontend}/share/open-webui
        mkdir -p "$HOME" "$DATA_DIR"
        ${env}/bin/python3 -I ${./tests/package.py} ${pkg} ${pkg.frontend} ${pkg.version}
        test -s ${pkg}/share/doc/open-webui/LICENSE
        ${env}/bin/python3 -I ${./tests/launch.py} ${pkg} ${pkg.version} "$TMPDIR/launch"
        touch $out
      '';
  maps = pkgs.runCommand "open-webui-maps-check" { } ''
    test -s ${maps}/share/leaflet/leaflet.js
    test -s ${maps}/share/leaflet/leaflet.css
    ${lib.getExe maps} --help > /dev/null
    touch $out
  '';
  planner-core = pkgs.rustPlatform.buildRustPackage {
    pname = "planner-core";
    version = "0.1.0";
    src = ../extensions/planning;
    cargoLock.lockFile = ../extensions/planning/Cargo.lock;
    cargoBuildFlags = [
      "-p"
      "planner-core"
    ];
    cargoTestFlags = [
      "--locked"
      "-p"
      "planner-core"
    ];
    nativeBuildInputs = [
      pkgs.clippy
      pkgs.rustfmt
      pkgs.python3
    ];
    postCheck = ''
      cargo fmt --all --check
      cargo clippy --offline --locked --workspace --all-targets --profile clippy -- -D warnings
    '';
    installPhase = "touch $out";
  };
  settings-registry =
    pkgs.runCommand "open-webui-settings-registry"
      {
        nativeBuildInputs = [
          pkgs.python3
          pkgs.ruff
        ];
      }
      ''
        ruff check --isolated --no-cache --select E4,E7,E9,F,B ${./settings}
        python3 -I ${./settings}/test_registry.py
        python3 -I ${./settings}/registry.py ${pkg.src}/backend/open_webui --version ${pkg.version} --check ${
          ./settings + "/v${pkg.version}.json"
        }
        python3 -I ${./settings}/registry.py ${pkg.src}/backend/open_webui --version ${pkg.version} > $out
      '';
  managed-config =
    let
      test = "${./managed}/test_managed_config.py";
      seeded = "-k 'admin_form_change_refused and ENABLE_TOOL_SANDBOX or admin_form_mixed or import_mixed and ldap or sandbox_engine_null'";
    in
    pkgs.runCommand "open-webui-managed-config"
      {
        nativeBuildInputs = [ pkgs.ruff ];
      }
      ''
        ruff check --isolated --no-cache --select E4,E7,E9,F,B ${./managed}
        export HOME="$TMPDIR/home" PYTHONDONTWRITEBYTECODE=1
        mkdir -p "$HOME" $out
        MANAGED_CONFIG_WORK="$TMPDIR/run" ${py}/bin/python3 -m pytest -p no:cacheprovider -q ${test} \
          > $out/pytest.log 2>&1 || { cat $out/pytest.log; tail -c 4000 "$TMPDIR/run/serve.log"; exit 1; }
        tail -n 3 $out/pytest.log
        mkdir "$TMPDIR/seed"
        cp -r ${backend}/${pkgs.python3.sitePackages}/open_webui "$TMPDIR/seed/"
        chmod -R u+w "$TMPDIR/seed"
        substituteInPlace "$TMPDIR/seed/open_webui/utils/managed_config.py" \
          --replace-fail "raise ManagedConfigError(changed)" "pass"
        if PYTHONPATH="$TMPDIR/seed" MANAGED_CONFIG_WORK="$TMPDIR/seed-run" ${py}/bin/python3 -m pytest \
          -p no:cacheprovider -q ${seeded} ${test} > $out/seed.log 2>&1; then
          cat $out/seed.log; echo "the tests pass with the guard removed"; exit 1
        fi
        grep -q "4 failed" $out/seed.log && grep -q "assert 200 == 403" $out/seed.log \
          || { cat $out/seed.log; exit 1; }
        grep -E "^(FAILED|E  +assert 200 == 403)" $out/seed.log | sort -u
      '';
  managed-models =
    let
      test = "${./managed-models}/test_managed_models.py";
      code = "${pkg.src}/backend/open_webui/utils/managed_models.py";
    in
    pkgs.runCommand "open-webui-managed-models"
      {
        nativeBuildInputs = [ pkgs.ruff ];
      }
      ''
        ruff check --isolated --no-cache --select E4,E7,E9,F,B ${./managed-models} ${code}
        ruff format --check --no-cache --config ${pkg.src}/pyproject.toml ${code}
        export HOME="$TMPDIR/home" PYTHONDONTWRITEBYTECODE=1
        mkdir -p "$HOME" $out
        MANAGED_MODELS_WORK="$TMPDIR/run" ${py}/bin/python3 -m pytest -p no:cacheprovider -q ${test} \
          > $out/pytest.log 2>&1 || { cat $out/pytest.log; tail -c 4000 "$TMPDIR/run/serve.log"; exit 1; }
        tail -n 3 $out/pytest.log
        seed() {
          rm -rf "$TMPDIR/seed" "$TMPDIR/seed-run"
          mkdir "$TMPDIR/seed"
          cp -r ${backend}/${pkgs.python3.sitePackages}/open_webui "$TMPDIR/seed/"
          chmod -R u+w "$TMPDIR/seed"
          substituteInPlace "$TMPDIR/seed/open_webui/utils/managed_models.py" --replace-fail "$2" "$3"
          if PYTHONPATH="$TMPDIR/seed" MANAGED_MODELS_WORK="$TMPDIR/seed-run" ${py}/bin/python3 -m pytest \
            -p no:cacheprovider -q -k "$4" ${test} > $out/seed-$1.log 2>&1; then
            cat $out/seed-$1.log; echo "the $1 test passes on the seeded copy"; exit 1
          fi
          grep -q "$6 failed" $out/seed-$1.log && grep -qF "$5" $out/seed-$1.log \
            || { cat $out/seed-$1.log; exit 1; }
          grep -E "^(FAILED|E  )" $out/seed-$1.log | sort -u
        }
        seed collision "if id in current and id not in ours and not spec[id].get('adopt')" "if False" collision \
          "assert 0 != 0" 1
        seed router "if path.endswith('/configs/router_models'):" "if False:" router "declared record changed" 1
        seed grants "await AccessGrants.set_access_grants('model', id, form.access_grants)" "pass" \
          "apply_twice or rename" "diff: ('anyone', '*', 'read') != ('group', 'synthetic-group', 'read')" 1
        seed layer "hit = set() if RECONCILING.get() else" "hit = set() if True else" \
          "data_layer or chat_tool or legacy_arena" "declared record changed" 3
        seed import "named = ids_in(config.get('evaluation.arena.models')) | ids_in(config.get('router.models'))" \
          "named = set()" "import_naming" "evaluation.arena.enable" 1
      '';
  upstream-delta =
    pkgs.runCommand "open-webui-upstream-delta"
      {
        nativeBuildInputs = [
          pkgs.diffutils
          pkgs.python3
        ];
      }
      ''
        diff -ruN ${upstream} ${pkg.src} > delta.patch || test $? -eq 1
        diff -rqN ${upstream} ${pkg.src} > files.txt || test $? -eq 1
        python3 -I ${./tests/delta.py} delta.patch files.txt ${../PATCHES.md} 52 ${upstream} ${pkg.src}
        cp delta.patch $out
      '';
}
