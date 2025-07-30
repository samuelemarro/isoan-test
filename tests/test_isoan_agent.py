from torusflow.isoan_agent import ISOANAgent


def test_query_returns_combined_answer():
    agent = ISOANAgent(accessible_agents=["Weather Agent"])

    response = agent.query("Will it rain tomorrow?")

    assert response.conversation_id
    assert "Weather Agent" in response.answer
    assert response.agents_consulted == ["Weather Agent"]

    record = agent.conversation_record(response.conversation_id)
    assert record is not None
    assert record["queries"] == ["Will it rain tomorrow?"]


def test_feedback_records_message():
    agent = ISOANAgent(accessible_agents=["News Agent"])
    response = agent.query("Give me headlines")

    feedback = agent.feedback(response.conversation_id, "tester", "thanks")

    assert feedback.reply == "Feedback recorded."

    record = agent.conversation_record(response.conversation_id)
    assert record is not None
    assert record["feedback"] == ["tester: thanks"]
