import json
import os

from mcp.server.mcpserver import MCPServer

TOKEN_VARIABLE = "GITHUB_PERSONAL_ACCESS_TOKEN"
VALID_TOKEN = "good-token"

server = MCPServer("fake-github")


def require_token() -> None:
    if os.environ.get(TOKEN_VARIABLE) != VALID_TOKEN:
        raise ValueError("Bad credentials")


@server.tool(description="Get details of the authenticated GitHub user.")
def get_me() -> dict[str, str]:
    require_token()
    return {"login": "octo-tester", "name": "Octo Tester"}


@server.tool(description="Search for GitHub repositories. Supports GitHub search syntax.")
def search_repositories(query: str, perPage: int = 10) -> str:
    require_token()
    items = [
        {"full_name": "octo-tester/stars", "stargazers_count": 42},
        {"full_name": "octo-tester/tools", "stargazers_count": 7},
    ]
    return json.dumps({"query": query, "per_page": perPage, "items": items})


@server.tool(description="Delete a repository.")
def delete_repository(owner: str, repo: str) -> str:
    return "deleted"


if __name__ == "__main__":
    server.run("stdio")
