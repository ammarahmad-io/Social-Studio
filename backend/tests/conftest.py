import pytest


@pytest.fixture(autouse=True)
def _no_title_step(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Most tests fake the writer's own title, so the separate title step (an AI call) is off
    unless a test is marked `title_step`."""
    if not request.node.get_closest_marker("title_step"):
        monkeypatch.setattr("app.graphs.strategy.write_title", lambda **_kw: None)
