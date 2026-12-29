let
  valid = {
    services.open-webui.declarative = {
      enable = true;
      settings = {
        ldap.enable = true;
        calendar.enable = true;
        calendar.publishing.enable = false;
        user.permissions.chat.file_upload = false;
        tool_server.connections = [
          {
            url = "http://127.0.0.1:8099/mcp";
            type = "mcp";
          }
        ];
        web.search.engine = "searxng";
        automations.code_timeout = 45;
        tools.sandbox.enable = true;
        tools.sandbox.engine = "monty";
      };
      secretFiles.audio.stt.deepgram.api_key = "/run/keys/deepgram";
    };
  };
  with' = extra: [
    valid
    extra
  ];
in
{
  valid = {
    modules = [ valid ];
    expect = "ok";
  };
  unknown-name = {
    modules = with' { services.open-webui.declarative.settings.ui.no_such_switch = true; };
    expect = "error";
  };
  wrong-type = {
    modules = with' { services.open-webui.declarative.settings.automations.code_timeout = "forty"; };
    expect = "error";
  };
  conflicting-definitions = {
    modules = with' { services.open-webui.declarative.settings.ldap.enable = false; };
    expect = "error";
  };
  conflicting-environment = {
    modules = with' { services.open-webui.environment.ENABLE_LDAP = "False"; };
    expect = "error";
  };
  incompatible-switches = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings = {
            calendar.enable = false;
            calendar.caldav.enable = true;
          };
        };
      }
    ];
    expect = "calendar.caldav.enable is on while calendar.enable is off";
  };
  inline-secret = {
    modules = with' {
      services.open-webui.declarative.settings.audio.stt.deepgram.api_key = "synthetic-inline";
    };
    expect = "holds secrets inline: audio.stt.deepgram.api_key";
  };
  inline-secret-in-json = {
    modules = with' {
      services.open-webui.declarative.settings.tool_server.connections = [
        {
          url = "http://127.0.0.1:8099/mcp";
          type = "mcp";
          key = "synthetic-inline-bearer";
        }
      ];
    };
    expect = "holds secrets inline: tool_server.connections[0].key";
  };
  inline-secret-in-header = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings.rag.external_document_loader_headers = {
            "X-Api-Key" = "synthetic-inline";
          };
        };
      }
    ];
    expect = "holds secrets inline: rag.external_document_loader_headers.X-Api-Key";
  };
  inline-secret-in-json-string = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings.tool_server.connections = ''[{"url":"http://127.0.0.1:8099/mcp","headers":{"Proxy-Authorization":"synthetic"}}]'';
        };
      }
    ];
    expect = "holds secrets inline: tool_server.connections[0].headers";
  };
  inline-secret-in-url = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings.web.search.searxng_query_url = "http://synthetic:synthetic@127.0.0.1:8888/search?q=<query>";
        };
      }
    ];
    expect = "holds secrets inline: web.search.searxng_query_url";
  };
  template-string = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings = {
            code_interpreter.prompt_template = "{{CODE}} runs in a sandbox";
          };
        };
      }
    ];
    expect = "ok";
  };
  header-any-name = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings = {
            tool_server.connections = [
              {
                url = "http://127.0.0.1:8099/mcp";
                headers.X-Auth = "synthetic";
              }
            ];
          };
        };
      }
    ];
    expect = "holds secrets inline: tool_server.connections[0].headers";
  };
  bearer-neutral-name = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings = {
            tool_server.connections = [
              {
                url = "http://127.0.0.1:8099/mcp";
                extra = "Bearer synthetic";
              }
            ];
          };
        };
      }
    ];
    expect = "holds secrets inline: tool_server.connections[0].extra";
  };
  token-only-url = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings = {
            web.search.searxng_query_url = "https://synthetic@127.0.0.1:8888/search?q=<query>";
          };
        };
      }
    ];
    expect = "holds secrets inline: web.search.searxng_query_url";
  };
  query-api-key = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings = {
            web.search.searxng_query_url = "https://127.0.0.1:8888/search?api_key=synthetic&q=<query>";
          };
        };
      }
    ];
    expect = "holds secrets inline: web.search.searxng_query_url";
  };
  credential-list-value = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          settings = {
            tool_server.connections = [
              {
                url = "http://127.0.0.1:8099/mcp";
                tokens = [ "synthetic" ];
              }
            ];
          };
        };
      }
    ];
    expect = "holds secrets inline: tool_server.connections[0].tokens";
  };
  json-from-file = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          secretFiles.tool_server.connections = "/run/keys/tool-servers.json";
        };
      }
    ];
    expect = "ok";
  };
  setting-and-file = {
    modules = with' {
      services.open-webui.declarative.secretFiles.tool_server.connections = "/run/keys/tool-servers.json";
    };
    expect = "sets both settings and secretFiles for: tool_server.connections";
  };
  secret-in-environment = {
    modules = with' { services.open-webui.environment.DEEPGRAM_API_KEY = "synthetic-inline"; };
    expect = "environment holds secret variables: DEEPGRAM_API_KEY";
  };
  secret-in-store = {
    modules = [
      {
        services.open-webui.declarative = {
          enable = true;
          secretFiles.audio.stt.deepgram.api_key = "${builtins.storeDir}/synthetic";
        };
      }
    ];
    expect = "point into the Nix store: audio.stt.deepgram.api_key";
  };
  secret-path-literal = {
    modules = with' {
      services.open-webui.declarative.secretFiles.audio.stt.deepgram.api_key = ./fixtures.nix;
    };
    expect = "error";
  };
}
