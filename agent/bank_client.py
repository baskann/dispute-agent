"""Connection to the bank's MCP server."""
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import Client, StdioServerParameters

from bank import db

ROOT = Path(__file__).resolve().parent.parent


class BankError(Exception):
    pass


class Bank:
    def __init__(self, client):
        self.client = client

    async def call(self, name, **args):
        result = await self.client.call_tool(name, args)
        if result.is_error:
            raise BankError(" ".join(getattr(c, "text", "") for c in result.content))
        return result.structured_content


@asynccontextmanager
async def connect(customer_id, path=db.DB_PATH):
    """Starts a server for this customer. It gets the database path and nothing
    else from our environment, so it never sees the model's API key."""
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "bank.server", str(customer_id)],
        env={"BANK_DB": str(path)}, cwd=ROOT)
    async with Client(server) as client:
        yield Bank(client)
