import os

from refunddesk.agents.cli import run
from refunddesk.settings import load_environment


def main() -> None:
    load_environment()
    run(os.getenv('API_BASE_URL', 'http://127.0.0.1:8000'),
        os.getenv('MCP_BASE_URL', 'http://127.0.0.1:8001/mcp'),
        float(os.getenv('MCP_CONNECT_TIMEOUT_SECONDS', '3')),
        float(os.getenv('MCP_CALL_TIMEOUT_SECONDS', '10')))


if __name__ == '__main__':
    main()
