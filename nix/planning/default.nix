{
  stdenv,
  rustPlatform,
  cargo,
  rustc,
  wasm-bindgen-cli,
  lld,
  python3Packages,
  runCommand,
  open-webui,
}:
let
  src = ../../extensions/planning;
  cargoDeps = rustPlatform.importCargoLock { lockFile = ../../extensions/planning/Cargo.lock; };
  build = builtins.substring 0 32 (
    builtins.hashString "sha256" "${src} ${rustc.version} ${wasm-bindgen-cli.version}"
  );
  web = stdenv.mkDerivation {
    pname = "planner-web";
    version = "0.1.0";
    inherit src cargoDeps;
    nativeBuildInputs = [
      rustPlatform.cargoSetupHook
      cargo
      rustc
      wasm-bindgen-cli
      lld
    ];
    env.PLANNER_BUILD = build;
    buildPhase = ''
      runHook preBuild
      cargo build --offline --locked --release -p planner-web --target wasm32-unknown-unknown
      wasm-bindgen --target web --no-typescript --out-dir dist target/wasm32-unknown-unknown/release/planner_web.wasm
      runHook postBuild
    '';
    installPhase = ''
      runHook preInstall
      install -Dm644 -t $out dist/planner_web.js dist/planner_web_bg.wasm planner-web/js/worker.js planner-web/js/planner.js planner-web/js/panel.html planner-web/js/panel.js
      printf '{"build":"%s","protocol":1}\n' ${build} > $out/build.json
      runHook postInstall
    '';
  };
  python = python3Packages.buildPythonPackage {
    pname = "planner-python";
    version = "0.1.0";
    pyproject = true;
    inherit src cargoDeps;
    buildAndTestSubdir = "planner-python";
    nativeBuildInputs = [
      rustPlatform.cargoSetupHook
      rustPlatform.maturinBuildHook
    ];
    env.PLANNER_BUILD = build;
    pythonImportsCheck = [ "planner_python" ];
  };
  frontend = runCommand "open-webui-frontend-planning" { } ''
    mkdir -p $out/share
    cp -r ${open-webui.frontend}/share/open-webui $out/share/open-webui
    chmod -R u+w $out/share/open-webui
    cp -r ${web} $out/share/open-webui/planning
  '';
  package = open-webui.overridePythonAttrs (old: {
    dependencies = old.dependencies ++ [ python ];
    makeWrapperArgs = [
      "--set"
      "FRONTEND_BUILD_DIR"
      "${frontend}/share/open-webui"
    ];
    passthru = old.passthru // {
      inherit frontend;
      planning = {
        inherit build web python;
      };
    };
  });
in
{
  inherit
    build
    web
    python
    package
    ;
}
