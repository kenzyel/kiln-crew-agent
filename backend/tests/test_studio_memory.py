from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.message import Message
from app.services.chat_service import build_prompt_history


def test_local_search_and_window_are_scoped():
    engine = create_engine("sqlite://")
    Message.__table__.create(engine)
    now = datetime.now(UTC)
    with Session(engine) as session:
        def add(text, days, group="a", status="completed"):
            session.add(Message(conversation_id=group, content=text, sender_type="user",
                                status=status, created_at=(now-timedelta(days=days)).isoformat()))

        add("violet", 20)
        add("violet", 3, group="b")
        add("failed violet", 4, status="failed")
        add("one", 5)
        add("two", 3)
        add("three", 2)
        add("four", 1)
        add('find violet " OR *', 0)
        session.commit()

        def query(**args):
            return [m["content"] for m in build_prompt_history(session,"a","other",max_messages=3,**args)]

        assert query()[0] == "three"
        assert query(context_source="fts5") == ["violet", "four", 'find violet " OR *']
        assert query(context_source="fts5",history_days=7) == query()
        assert query(context_source="fts5",history_days=30)[0] == "violet"
        assert query(context_source="fts5",before_created_at=(now-timedelta(hours=6)).isoformat())[-1] == "four"


def test_repeated_prose_guard():
    from app.services.chat_service import repeated_prose
    phrase = "Anda juga harus memahami dan memanfaatkan data waktu yang ada untuk memastikan bahwa pengguna dapat mengakses data waktu yang mereka butuhkan dengan efisien. "
    assert repeated_prose(phrase * 3)
    assert not repeated_prose(phrase * 2)
    assert not repeated_prose("```text\n" + phrase * 4)
    assert not repeated_prose("Ya. " * 100)


def test_context_meter_counts_only_latest_request(client, auth_headers):
    from app.models.usage import ModelUsage
    group = client.post("/api/v1/conversations",headers=auth_headers,json={"title":"Meter"}).json()
    with client.app.state.db.session() as session:
        for index, tokens in enumerate((3500, 3500, 2031)):
            session.add(ModelUsage(conversation_id=group["id"],provider="ollama",model_name="test",
                                   input_tokens=tokens-100,output_tokens=100,
                                   created_at=f"2026-12-20T10:0{index}:00+00:00"))
        session.commit()
    for i in (0, 3, 13, 18, 19, 20):
        data = client.get(f"/api/v1/studio/{i}",headers=auth_headers,params={"group":group["id"]}).json()
        assert data["tokens"] == 2031

