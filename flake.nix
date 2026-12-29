{
  description = "Open WebUI on the homelab branch: upstream at a release plus the commits in PATCHES.md, built with Nix";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6";

  outputs =
    { self, nixpkgs }:
    let
      system = "x86_64-linux";
      overlay = final: _: {
        open-webui = final.callPackage ./nix/package.nix {
          src = import ./nix/source.nix { inherit (final) lib; };
        };
        open-webui-maps = final.callPackage ./nix/maps.nix { };
        open-webui-planning = (final.callPackage ./nix/planning { }).package;
      };
      pkgs = import nixpkgs {
        inherit system;
        overlays = [ overlay ];
        config.allowUnfreePredicate = p: nixpkgs.lib.getName p == "open-webui";
      };
    in
    {
      overlays.default = overlay;
      packages.${system} = {
        default = pkgs.open-webui;
        inherit (pkgs) open-webui open-webui-maps open-webui-planning;
      };
      nixosModules = {
        default = ./nix/declarative/module.nix;
        declarative = ./nix/declarative/module.nix;
      };
      checks.${system} =
        import ./nix/checks.nix { inherit pkgs nixpkgs overlay; }
        // import ./nix/declarative/checks.nix {
          inherit pkgs nixpkgs;
          module = ./nix/declarative/module.nix;
        }
        // import ./nix/planning/checks.nix {
          inherit pkgs nixpkgs;
          module = ./nix/declarative/module.nix;
        };
      formatter.${system} = pkgs.nixfmt;
    };
}
