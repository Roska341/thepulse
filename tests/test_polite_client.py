"""PoliteClient: identifying UA, backoff on 429/503, robots.txt enforcement."""

import httpx
import pytest
import respx

from pulse.adapters.base import AdapterError
from pulse.adapters.http import PoliteClient


async def _no_sleep(_seconds):
    return None


def _client(**over):
    kwargs = dict(
        user_agent="ThePulseBot/test (+mailto:test@example.com)",
        requests_per_min=0,  # disable throttle for tests
        sleep=_no_sleep,
        max_retries=3,
    )
    kwargs.update(over)
    return PoliteClient(**kwargs)


@respx.mock
async def test_sets_identifying_user_agent():
    route = respx.get("https://x.com/").mock(return_value=httpx.Response(200, text="ok"))
    client = _client()
    await client.get("https://x.com/")
    await client.aclose()
    assert route.called
    assert (
        route.calls.last.request.headers["user-agent"]
        == "ThePulseBot/test (+mailto:test@example.com)"
    )


@respx.mock
async def test_retries_on_503_then_succeeds():
    route = respx.get("https://x.com/").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, text="ok")]
    )
    client = _client()
    resp = await client.get("https://x.com/")
    await client.aclose()
    assert resp.status_code == 200
    assert route.call_count == 2


@respx.mock
async def test_honors_retry_after_on_429():
    route = respx.get("https://x.com/").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(200, text="ok"),
        ]
    )
    client = _client()
    resp = await client.get("https://x.com/")
    await client.aclose()
    assert resp.status_code == 200
    assert route.call_count == 2


@respx.mock
async def test_robots_disallow_raises():
    respx.get("https://blocked.com/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nDisallow: /")
    )
    page = respx.get("https://blocked.com/list").mock(
        return_value=httpx.Response(200, text="should not fetch")
    )
    client = _client(robots_check=True)
    with pytest.raises(AdapterError):
        await client.get("https://blocked.com/list")
    await client.aclose()
    assert not page.called


@respx.mock
async def test_robots_allow_permits_fetch():
    respx.get("https://ok.com/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nAllow: /")
    )
    page = respx.get("https://ok.com/list").mock(
        return_value=httpx.Response(200, text="data")
    )
    client = _client(robots_check=True)
    resp = await client.get("https://ok.com/list")
    await client.aclose()
    assert resp.status_code == 200
    assert page.called
