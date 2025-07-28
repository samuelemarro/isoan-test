from torusflow.isoan_agent import ISOANAgent


def test_query_returns_legacy_message():
    agent = ISOANAgent()

    response = agent.query("Status report")

    assert response.conversation_id
    assert "legacy" in response.answer.lower()
    assert "Status report" in response.answer
