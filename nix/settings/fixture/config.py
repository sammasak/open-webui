import json
import os

from open_webui.env import WEBUI_NAME

ENABLE_SIGNUP = os.environ.get('ENABLE_SIGNUP', 'True').lower() == 'true'
TIMEOUT = int(os.getenv('AIOHTTP_CLIENT_TIMEOUT', '300'))
MAX_SIZE = int(os.getenv('MAX_SIZE_MB', '10')) * 1024 * 1024
try:
    CONNECTIONS = json.loads(os.getenv('TOOL_SERVER_CONNECTIONS', '[]'))
except Exception:
    CONNECTIONS = []
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY', os.getenv('OPENAI_KEY_ALIAS', ''))
PROMPTS = []
url = os.getenv('LEAKED_TEMP', '')
KEYS = os.getenv('KEYS', '')
KEYS = [url.strip() for url in KEYS.split(';')]
USER_PERMISSIONS = {'chat': {'delete': os.getenv('USER_PERMISSIONS_CHAT_DELETE', 'True') == 'True'}}
UI = 'ui.name'
MAXC = os.getenv('MAXC', '4')
MAXC = int(MAXC) if MAXC else None
if ENABLE_SIGNUP:
    parsed = os.getenv('LEAKED_PARSED', '')
ENGINE = os.getenv('SANDBOX_ENGINE', 'Alpha').lower()
CONF = {}
if TIMEOUT:
    parsed = os.getenv('CONF_JSON', '')
    CONF = parsed

DEFAULT_CONFIG = {
    UI: WEBUI_NAME,
    'auth.signup': ENABLE_SIGNUP,
    'net.timeout': TIMEOUT,
    'file.max_size': MAX_SIZE,
    'tool_server.connections': CONNECTIONS,
    'openai.api_key': OPENAI_API_KEY,
    'ui.prompt_suggestions': PROMPTS,
    'openai.keys': KEYS,
    'x.max': MAXC,
    'x.conf': CONF,
    'x.engine': ENGINE,
    'user.permissions': USER_PERMISSIONS,
}
