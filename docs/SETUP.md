# Setup and evidence boundaries

## Alexa (Termux or desktop)
Install git, Python 3 and Node 20+. Clone https://github.com/snordquist/alexa-mcp to ~/alexa-mcp, review it, then run npm ci and npm run build. Reference inspected upstream tree: a369d5f86858d8d43d4a982bedc5bffdaacccf0c (upstream MIT). Set ALEXA_MCP_AMAZON_PAGE=amazon.com, ALEXA_MCP_ACCEPT_LANGUAGE=en-US, ALEXA_MCP_PROXY_BIND=127.0.0.1, ALEXA_MCP_PROXY_IP=127.0.0.1 and unset ALEXA_MCP_ALLOW_WRITE before npm run auth. Complete Amazon sign-in and MFA locally. Upstream says a device without the Alexa app may be needed to avoid deep links. Never send the session file to chat or GitHub. The interrogator also removes the write flag and hard-allowlists its two upstream routine tools. SAI_ALEXA_DIR overrides the checkout path. Unofficial API; an empty response is not proof of no routines.

## Google Home
Official endpoint: https://home.googleapis.com/mcp. Follow https://developers.home.google.com/mcp/home to request access, enable Home API in your project, register a permitted OAuth client and authorize your homes. Scope: https://www.googleapis.com/auth/home.platform.v2. Supply an authorized short-lived access token to the local process through SAI_GOOGLE_ACCESS_TOKEN via your own trusted OAuth client; never paste it in chat, shell history or repo. Token acquisition/refresh is not implemented here. The gateway sends requests only to the official fixed endpoint, refuses redirects, and allowlists list_homes and list_automations. API schemas: https://developers.home.google.com/reference/home/mcp/tools_list/list_homes and https://developers.home.google.com/reference/home/mcp/tools_list/list_automations. Legacy personal/Assistant routines may not be exposed by the Home API; preserve manual/Takeout sources separately.

## Run
Local stdio MCP command: python3 /absolute/path/to/smart-assistant-interrogator/server.py . Use the included portable plugin or configure a local MCP client. ChatGPT web/mobile cannot directly launch a phone's localhost process. A remote private authenticated transport/tunnel is a separate deployment step; none is configured. Do not expose an unauthenticated MCP service to the internet.

Tests: python3 -m unittest discover -s tests -v
Archives: ~/.local/share/smart-assistant-interrogator/exports (override SAI_EXPORT_DIR). New private timestamped folders, JSON, Markdown, SHA-256 receipt. Exact decoded strings preserved; not byte-identical provider HTTP traffic. Alexa list/get capped at 2000, Google pagination capped at 1000 pages with cycle detection. Google errors per home and Alexa failures per routine recorded; incomplete or empty exports never certified complete. No deletion or device execution. No historical account access established yet.

## Historical evidence and templates
The forty entries in routines/smart-mouth.json were copied verbatim from the provided Alexa routine builder. They are templates, not confirmed installed routines. Google Home 2017 videos remain private user-provided artifacts; do not publish them or infer exact speech without transcription. Historical JSON/recording import is documented as a manual evidence lane, not an automated extractor. Keep provider, original filename, SHA-256, capture timestamp, and transcript confidence; never mix with live data. 

## Direct CLI on Android/Termux
After provider setup, use `python3 server.py status`, `python3 server.py library`, `python3 server.py export alexa`, or `python3 server.py export google` (optionally `--structure-id ID`). This path does not require a ChatGPT mobile connection. Google OAuth is still an operator prerequisite.
