from tests.fakes import FakeSandbox

from agent.tools.edit_file import EditFileTool
from agent.tools.read_file import ReadFileTool, DEFAULT_LIMIT


def test_edit_file_unique_match_succeeds():
    sandbox = FakeSandbox(files={"/testbed/a.py": b"def foo():\n    return 1\n"})
    tool = EditFileTool(sandbox)
    result = tool.run(path="/testbed/a.py", old_string="return 1", new_string="return 2")
    assert not result.is_error
    assert sandbox.files["/testbed/a.py"] == b"def foo():\n    return 2\n"


def test_edit_file_non_unique_without_replace_all_errors_and_does_not_write():
    original = b"x = 1\nx = 1\n"
    sandbox = FakeSandbox(files={"/testbed/a.py": original})
    tool = EditFileTool(sandbox)
    result = tool.run(path="/testbed/a.py", old_string="x = 1", new_string="x = 2")
    assert result.is_error
    assert "not unique" in result.content
    assert sandbox.files["/testbed/a.py"] == original  # unchanged


def test_edit_file_replace_all_replaces_every_occurrence():
    sandbox = FakeSandbox(files={"/testbed/a.py": b"x = 1\nx = 1\n"})
    tool = EditFileTool(sandbox)
    result = tool.run(path="/testbed/a.py", old_string="x = 1", new_string="x = 2", replace_all=True)
    assert not result.is_error
    assert sandbox.files["/testbed/a.py"] == b"x = 2\nx = 2\n"


def test_edit_file_missing_string_errors():
    sandbox = FakeSandbox(files={"/testbed/a.py": b"x = 1\n"})
    tool = EditFileTool(sandbox)
    result = tool.run(path="/testbed/a.py", old_string="y = 2", new_string="y = 3")
    assert result.is_error
    assert "not found" in result.content


def test_edit_file_missing_file_errors():
    sandbox = FakeSandbox(files={})
    tool = EditFileTool(sandbox)
    result = tool.run(path="/testbed/missing.py", old_string="a", new_string="b")
    assert result.is_error
    assert "does not exist" in result.content


def test_read_file_pagination_reports_remaining_lines():
    content = "\n".join(f"line{i}" for i in range(1, 21)).encode()  # 20 lines
    sandbox = FakeSandbox(files={"/testbed/a.py": content})
    tool = ReadFileTool(sandbox)
    result = tool.run(path="/testbed/a.py", offset=1, limit=5)
    assert not result.is_error
    assert "1\tline1" in result.content
    assert "5\tline5" in result.content
    assert "line6" not in result.content
    assert "15 more lines" in result.content
    assert "offset=6" in result.content


def test_read_file_offset_past_end_errors():
    content = b"line1\nline2\n"
    sandbox = FakeSandbox(files={"/testbed/a.py": content})
    tool = ReadFileTool(sandbox)
    result = tool.run(path="/testbed/a.py", offset=100)
    assert result.is_error
    assert "past end of file" in result.content


def test_read_file_char_budget_truncates_with_marker():
    # one very long line forces the token-budget truncation path even within DEFAULT_LIMIT lines
    content = ("x" * 50 + "\n") * 500
    sandbox = FakeSandbox(files={"/testbed/big.py": content.encode()})
    tool = ReadFileTool(sandbox, max_tokens=50)  # tiny budget to force truncation
    result = tool.run(path="/testbed/big.py")
    assert not result.is_error
    assert "truncated: output exceeded" in result.content
    assert "re-call read_file" in result.content


def test_read_file_default_limit_is_bounded():
    content = "\n".join(f"line{i}" for i in range(1, DEFAULT_LIMIT + 500)).encode()
    sandbox = FakeSandbox(files={"/testbed/a.py": content})
    tool = ReadFileTool(sandbox, max_tokens=1_000_000)  # large enough that only the line cap can be the limiting factor
    result = tool.run(path="/testbed/a.py", limit=DEFAULT_LIMIT + 500)  # request more than the hard cap
    assert "more lines in file" in result.content  # confirms cap was enforced, not the full request honored
    assert f"lines 1-{DEFAULT_LIMIT} of" in result.content
