from grok_slack_bridge.mirror_store import Mirror, MirrorStore


def test_mirror_roundtrip(tmp_path):
    store = MirrorStore(tmp_path)
    m = Mirror(
        session_id="sess-1",
        cwd="/tmp/proj",
        channel="C1",
        thread_ts="123.456",
        enabled=True,
    )
    store.upsert(m)
    assert store.get_enabled("sess-1") is not None
    assert store.find_by_thread("C1", "123.456") is not None

    store2 = MirrorStore(tmp_path)
    assert store2.get_enabled("sess-1").cwd == "/tmp/proj"

    store2.disable("sess-1")
    assert store2.get_enabled("sess-1") is None
