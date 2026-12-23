import json
import sys
import zipfile
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

import mcp_server

ROOT = Path(__file__).parent.parent
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def use_the_test_store(monkeypatch, db_path):
    monkeypatch.setattr(mcp_server, "DB_PATH", db_path)


async def run_sql(sql):
    async with Client(mcp_server.server) as app:
        return await app.call_tool("run_sql", {"sql": sql})


async def test_the_app_can_read_the_company_definitions():
    async with Client(mcp_server.server) as app:
        text = (await app.call_tool("describe_store", {})).content[0].text
    assert "CREATE TABLE payments" in text and "**Revenue**" in text


async def test_a_good_query_returns_rows():
    answer = await run_sql("SELECT COUNT(*) AS customers FROM customers")
    assert answer.structured_content == {"columns": ["customers"], "rows": [[2000]], "more_rows": False, "problems": []}


async def test_a_wrong_word_comes_back_as_a_problem():
    answer = await run_sql("SELECT COUNT(*) FROM payments WHERE method = 'cash on delivery'")
    problem, = answer.structured_content["problems"]
    assert "payments.method is never 'cash on delivery'" in problem


async def test_long_results_are_cut():
    answer = (await run_sql("SELECT * FROM orders")).structured_content
    assert len(answer["rows"]) == mcp_server.MOST_ROWS and answer["more_rows"]


@pytest.mark.parametrize("sql", ["DELETE FROM orders", "SELECT * FROM sqlite_master", "SELECT nothing"])
async def test_refused_and_broken_queries_are_errors(sql):
    answer = await run_sql(sql)
    assert answer.is_error and "It failed" in answer.content[0].text


async def test_every_tool_says_it_only_reads():
    async with Client(mcp_server.server) as app:
        tools = (await app.list_tools()).tools
    assert all(tool.annotations.read_only_hint and not tool.annotations.destructive_hint for tool in tools)


async def test_it_starts_as_a_real_program_from_any_folder(tmp_path):
    program = StdioServerParameters(command=sys.executable, args=[str(ROOT / "src" / "mcp_server.py")], cwd=tmp_path)
    async with Client(program, read_timeout_seconds=60) as app:
        answer = await app.call_tool("run_sql", {"sql": "SELECT COUNT(*) FROM products"})
    assert answer.structured_content["rows"] == [[40]]


async def test_the_claude_desktop_file_matches_the_server():
    manifest = json.loads((ROOT / "claude_desktop" / "manifest.json").read_text("utf-8"))
    async with Client(mcp_server.server) as app:
        tools = (await app.list_tools()).tools
        assert (manifest["name"], manifest["version"]) == (app.server_info.name, app.server_info.version)
    assert [tool["name"] for tool in manifest["tools"]] == [tool.name for tool in tools]
    with zipfile.ZipFile(ROOT / "sql-analyst.mcpb") as packed:
        assert json.loads(packed.read("manifest.json")) == manifest, "pack claude_desktop again"
