from typing import Any

from tests.test_chat import ChatHarness, harness, new_thread, send_chat

__all__ = ["harness"]


def patch_thread(harness: ChatHarness, thread_id: str, body: dict[str, Any], headers: dict[str, str]) -> Any:
    return harness.client.patch(f"/threads/{thread_id}", json=body, headers=headers)


def listed_thread(harness: ChatHarness, thread_id: str) -> dict[str, Any]:
    threads = harness.client.get("/threads", headers=harness.alice).json()["threads"]
    return next(thread for thread in threads if thread["id"] == thread_id)


def test_new_threads_are_not_pinned(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)

    assert listed_thread(harness, thread_id)["pinned_at"] is None


def test_rename_collapses_whitespace_and_persists(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)

    response = patch_thread(harness, thread_id, {"title": "  Quarterly   sales \n review "}, harness.alice)

    assert response.status_code == 200
    assert response.json()["title"] == "Quarterly sales review"
    assert listed_thread(harness, thread_id)["title"] == "Quarterly sales review"


def test_rename_survives_later_messages(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)
    list(send_chat(harness, thread_id, "First question", harness.alice))
    patch_thread(harness, thread_id, {"title": "Renamed"}, harness.alice)

    list(send_chat(harness, thread_id, "Second question", harness.alice))

    assert listed_thread(harness, thread_id)["title"] == "Renamed"


def test_pin_sets_a_timestamp_that_repinning_keeps(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)

    first = patch_thread(harness, thread_id, {"pinned": True}, harness.alice).json()
    second = patch_thread(harness, thread_id, {"pinned": True}, harness.alice).json()

    assert first["pinned_at"] is not None
    assert second["pinned_at"] == first["pinned_at"]


def test_unpin_clears_the_timestamp(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)
    patch_thread(harness, thread_id, {"pinned": True}, harness.alice)

    response = patch_thread(harness, thread_id, {"pinned": False}, harness.alice)

    assert response.status_code == 200
    assert response.json()["pinned_at"] is None
    assert listed_thread(harness, thread_id)["pinned_at"] is None


def test_rename_and_pin_in_one_request(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)

    body = patch_thread(harness, thread_id, {"title": "Both", "pinned": True}, harness.alice).json()

    assert body["title"] == "Both"
    assert body["pinned_at"] is not None


def test_invalid_updates_are_rejected(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)

    blank = patch_thread(harness, thread_id, {"title": "   "}, harness.alice)
    empty = patch_thread(harness, thread_id, {}, harness.alice)
    too_long = patch_thread(harness, thread_id, {"title": "x" * 201}, harness.alice)
    unknown = patch_thread(harness, thread_id, {"title": "Ok", "color": "red"}, harness.alice)

    assert [blank.status_code, empty.status_code, too_long.status_code, unknown.status_code] == [422] * 4
    assert listed_thread(harness, thread_id)["title"] == "New chat"


def test_user_cannot_update_another_users_thread(harness: ChatHarness) -> None:
    thread_id = new_thread(harness, harness.alice)

    response = patch_thread(harness, thread_id, {"title": "Hijacked", "pinned": True}, harness.bob)

    assert response.status_code == 404
    thread = listed_thread(harness, thread_id)
    assert (thread["title"], thread["pinned_at"]) == ("New chat", None)
