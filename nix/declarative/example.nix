{
  services.open-webui = {
    enable = true;
    declarative = {
      enable = true;
      settings = {
        canvas.enable = true;
        notes.enable = true;
        calendar.enable = true;
        calendar.publishing.enable = false;
        calendar.caldav.enable = false;
        ldap.enable = false;
        web.search.engine = "searxng";
        web.search.searxng_query_url = "http://127.0.0.1:8888/search?q=<query>";
        user.permissions.chat.file_upload = true;
        tool_server.connections = [
          {
            url = "http://127.0.0.1:8099/mcp";
            type = "mcp";
            auth_type = "none";
          }
        ];
      };
      secretFiles.audio.stt.deepgram.api_key = "/run/secrets/deepgram";
    };
  };
}
