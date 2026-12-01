"""Chat history persistence."""
from __future__ import annotations

from app.repositories import chat_repository as store
from app.schemas import ChatScope, SourceRef

def _ref(chunk_id: str = "chunk-1", page: int = 42) -> SourceRef:
    return SourceRef(
        chunk_id=chunk_id,
        document_id="doc-1",
        company="ABN AMRO Bank",
        fiscal_year=2025,
        page=page,
        quote="The Group employed 21,000 FTE at year-end.",
    )

async def test_a_session_round_trips():
    created = await store.create_session()
    fetched = await store.get_session(created.id)
    assert fetched is not None
    assert fetched.id == created.id


async def test_an_unknown_session_is_none():
    assert await store.get_session("sess_missing") is None


async def test_messages_keep_their_order():
    session = await store.create_session()
    for i in range(5):
        await store.append_message(session.id, "user" if i % 2 == 0 else "assistant", f"m{i}")

    messages = await store.get_messages(session.id)
    assert [m.content for m in messages] == ["m0", "m1", "m2", "m3", "m4"]


async def test_citations_survive_the_round_trip():
    session = await store.create_session()
    await store.append_message(
        session.id, "assistant", "They employed 21,000 [^c1].", citations=[_ref(page=7)]
    )

    message = (await store.get_messages(session.id))[0]
    assert len(message.citations) == 1
    assert message.citations[0].page == 7
    assert message.citations[0].quote.startswith("The Group employed")


async def test_citation_order_is_preserved():
    session = await store.create_session()
    await store.append_message(
        session.id, "assistant", "a [^c1] b [^c2]", citations=[_ref("first"), _ref("second")]
    )

    message = (await store.get_messages(session.id))[0]
    assert [c.chunk_id for c in message.citations] == ["first", "second"]


async def test_the_scope_a_turn_was_answered_under_is_kept():
    session = await store.create_session()
    await store.append_message(
        session.id, "user", "how many staff?", scope=ChatScope(fiscal_years=[2025])
    )

    message = (await store.get_messages(session.id))[0]
    assert message.scope is not None
    assert message.scope.fiscal_years == [2025]


async def test_the_first_user_turn_names_the_conversation():
    session = await store.create_session()
    await store.append_message(session.id, "user", "How many employees did ABN AMRO have?")

    refreshed = await store.get_session(session.id)
    assert refreshed is not None
    assert refreshed.title.startswith("How many employees")


async def test_a_long_first_turn_is_truncated_for_the_title():
    session = await store.create_session()
    await store.append_message(session.id, "user", "x" * 200)

    refreshed = await store.get_session(session.id)
    assert refreshed is not None
    assert len(refreshed.title) <= 61
    assert refreshed.title.endswith("…")


async def test_an_explicit_title_is_not_overwritten():
    session = await store.create_session(title="FTE research")
    await store.append_message(session.id, "user", "how many staff?")

    refreshed = await store.get_session(session.id)
    assert refreshed is not None
    assert refreshed.title == "FTE research"


async def test_sessions_list_most_recently_used_first():
    older = await store.create_session()
    newer = await store.create_session()
    await store.append_message(older.id, "user", "bump the older one")

    listed = await store.list_sessions()
    assert listed[0].id == older.id
    assert {s.id for s in listed} == {older.id, newer.id}


async def test_message_count_is_reported():
    session = await store.create_session()
    await store.append_message(session.id, "user", "one")
    await store.append_message(session.id, "assistant", "two")

    listed = await store.list_sessions()
    assert listed[0].message_count == 2
