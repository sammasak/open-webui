{
  lib,
  formats,
  registry,
}:
let
  inherit (lib) types;
  entries = registry.settings // registry.nested;
  owner =
    key:
    if registry.nested ? ${key} then
      lib.findFirst (p: lib.hasPrefix "${p}." key) key (lib.attrNames registry.settings)
    else
      key;
  kinds = {
    bool = {
      type = types.bool;
      render = _: v: if v then "True" else "False";
    };
    int = {
      type = types.int;
      render = _: toString;
    };
    float = {
      type = types.number;
      render = _: toString;
    };
    str = {
      type = types.str;
      render = _: lib.id;
    };
    json = {
      inherit ((formats.json { })) type;
      render = _: builtins.toJSON;
    };
    list = {
      type = types.listOf types.str;
      render = e: lib.concatStringsSep e.separator;
    };
  };
  mapped =
    e:
    lib.length e.env == 1
    && !(e.ambiguous or false)
    && kinds ? ${e.type}
    && (e.type != "list" || e ? separator);
  eligible = lib.filterAttrs (_: mapped) entries;
  secret = lib.filterAttrs (_: e: e.secret or false) eligible;
  fileable = lib.filterAttrs (_: e: e.secret or false || e.type == "json") eligible;
  normal =
    n: lib.toLower (lib.concatStrings (lib.filter lib.isString (builtins.split "[^A-Za-z0-9]" n)));
  credentialName =
    n:
    builtins.match ".*(key|keys|token|tokens|secret|password|passwd|auth|authorization|authentication|bearer|credentials?|cookie|session)" (
      normal n
    ) != null;
  empty = v: v == "" || v == null || v == [ ] || v == { };
  carries =
    s:
    builtins.match ".*://[^/?#]*@.*" s != null
    || builtins.match "[[:space:]]*(bearer|basic|token)[[:space:]].*" (lib.toLower s) != null
    ||
      builtins.match ".*[?&][^=&]*(key|token|secret|password|passwd|auth|sig|signature|credential)[^=&]*=[^&]+.*" (
        lib.toLower s
      ) != null;
  parsed =
    s:
    if builtins.match "[[:space:]]*[[{].*" s != null then
      let
        v = builtins.fromJSON s;
      in
      if lib.isAttrs v || lib.isList v then v else null
    else
      null;
  leaks =
    prefix: v:
    if lib.isAttrs v then
      lib.concatLists (
        lib.mapAttrsToList (
          n: x:
          if (credentialName n || normal n == "headers") && !(empty x) then
            [ "${prefix}.${n}" ]
          else
            leaks "${prefix}.${n}" x
        ) v
      )
    else if lib.isList v then
      lib.concatLists (lib.imap0 (i: leaks "${prefix}[${toString i}]") v)
    else if lib.isString v && carries v then
      [ prefix ]
    else
      [ ];
  scan =
    k: v:
    if entries.${k}.type == "json" then
      leaks k (if lib.isString v && parsed v != null then parsed v else v)
    else if
      lib.elem entries.${k}.type [
        "str"
        "list"
      ]
    then
      leaks k v
    else
      [ ];
  plain = lib.filterAttrs (_: e: !(e.secret or false)) eligible;
  envOf = key: lib.head entries.${key}.env;
  path = lib.splitString ".";
  prefixes = lib.filter (k: lib.any (o: lib.hasPrefix "${k}." o) (lib.attrNames eligible)) (
    lib.attrNames eligible
  );
  tree =
    f: set:
    assert lib.assertMsg (prefixes == [ ]) "settings keys nest inside other keys: ${toString prefixes}";
    lib.foldl' lib.recursiveUpdate { } (
      lib.mapAttrsToList (key: e: lib.setAttrByPath (path key) (f key e)) set
    );
  upstream =
    e:
    lib.optionalString (e ? default)
      " Upstream default: `${if lib.isString e.default then e.default else builtins.toJSON e.default}`.";
  pins =
    key:
    lib.optionalString (owner key != key)
      " Setting it manages the whole `${owner key}` object, so its other leaves follow their own environment variables or upstream defaults.";
  pick =
    set: values:
    lib.filterAttrs (_: v: v != null) (
      lib.mapAttrs (key: _: lib.attrByPath (path key) null values) set
    );
in
{
  inherit registry;
  secretEnv = lib.mapAttrsToList (_: e: lib.head e.env) (
    lib.filterAttrs (_: e: e.secret or false) entries
  );
  options = {
    settings = tree (
      key: e:
      lib.mkOption {
        type = types.nullOr (if e.secret or false then types.anything else kinds.${e.type}.type);
        default = null;
        description =
          if e.secret or false then
            "Secret: set `secretFiles.${key}` instead; an inline value is rejected."
          else
            "Sets `${envOf key}` and manages `${owner key}`.${upstream e}${pins key}";
      }
    ) eligible;
    secretFiles = tree (
      key: _:
      lib.mkOption {
        type = types.nullOr (types.strMatching "/.+");
        default = null;
        description = "Runtime path of the file holding `${envOf key}`, loaded as a systemd credential; the value never enters the Nix store. A JSON setting whose value carries a credential is given whole this way.";
      }
    ) fileable;
  };
  render =
    { settings, secretFiles }:
    let
      set = pick plain settings;
      files = pick fileable secretFiles;
      enabled = lib.filterAttrs (k: _: lib.hasSuffix ".enable" k) set;
      off = lib.filterAttrs (_: v: !v) enabled;
      on = lib.filterAttrs (_: v: v) enabled;
    in
    {
      environment = lib.mapAttrs' (
        key: v: lib.nameValuePair (envOf key) (kinds.${entries.${key}.type}.render entries.${key} v)
      ) set;
      credentials = lib.mapAttrsToList (key: p: "${envOf key}:${p}") files;
      managed = lib.unique (map owner (lib.attrNames set ++ lib.attrNames files));
      inline = lib.attrNames (pick secret settings) ++ lib.concatLists (lib.mapAttrsToList scan set);
      twice = lib.attrNames (lib.intersectAttrs set files);
      stored = lib.attrNames (lib.filterAttrs (_: p: lib.hasPrefix builtins.storeDir p) files);
      incompatible = lib.concatLists (
        lib.mapAttrsToList (
          k: _:
          map (o: "${o} is on while ${k} is off") (
            lib.filter (o: lib.hasPrefix "${lib.removeSuffix "enable" k}" o) (lib.attrNames on)
          )
        ) off
      );
    };
}
