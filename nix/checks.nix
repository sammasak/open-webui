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
        python3 -I ${./tests/delta.py} delta.patch files.txt ${../PATCHES.md} 50 ${upstream} ${pkg.src}
        cp delta.patch $out
      '';
}
