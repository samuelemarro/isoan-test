from main import format_response


def test_format_response_includes_input():
    result = format_response("Status report")

    assert "TorusFlow placeholder response" in result
    assert "Status report" in result


def test_format_response_handles_empty_input():
    result = format_response("")

    assert result == "TorusFlow placeholder response: <no input>"
