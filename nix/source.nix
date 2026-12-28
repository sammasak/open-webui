{ lib }:
let
  root = ../.;
in
lib.fileset.toSource {
  inherit root;
  fileset = lib.fileset.difference root (
    lib.fileset.unions [
      ../nix
      ../flake.nix
      ../flake.lock
      ../extensions
      ../PATCHES.md
    ]
  );
}
