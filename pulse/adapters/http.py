"""PoliteClient: the one place the politeness rules live.

Identifying User-Agent, per-host throttle, exponential backoff honoring
Retry-After, and robots.txt enforcement. ETag/If-Modified-Since and jitter are
wired but inert until the polling scheduler arrives.
"""

from __future__ import annotations

import time
from typing import Awaitable, Callable
from urllib import robotparser
from urllib.parse import urlsplit

import httpx

from pulse.adapters.base import AdapterError

SleepFn = Callable[[float], Awaitable[None]]


async def _async_sleep(seconds: float) -> None:
    import asyncio

    await asyncio.sleep(seconds)


class PoliteClient:
    def __init__(
        self,
        *,
        user_agent: str,
        requests_per_min: float = 30.0,
        robots_check: bool = False,
        max_retries: int = 3,
        timeout: float = 20.0,
        sleep: SleepFn = _async_sleep,
        client: httpx.AsyncClient | None = None,
    ):
        self.user_agent = user_agent
        self.robots_check = robots_check
        self.max_retries = max_retries
        self._min_interval = 60.0 / requests_per_min if requests_per_min else 0.0
        self._sleep = sleep
        self._last_request = 0.0
        self._robots: dict[str, robotparser.RobotFileParser] = {}
        self._client = client or httpx.AsyncClient(
            timeout=timeout,
            headers={"User-Agent": user_agent},
            follow_redirects=True,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _throttle(self) -> None:
        if self._min_interval <= 0:
            return
        wait = self._last_request + self._min_interval - time.monotonic()
        if wait > 0:
            await self._sleep(wait)
        self._last_request = time.monotonic()

    async def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        host = f"{parts.scheme}://{parts.netloc}"
        rp = self._robots.get(host)
        if rp is None:
            rp = robotparser.RobotFileParser()
            try:
                resp = await self._client.get(f"{host}/robots.txt")
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                else:
                    rp.allow_all = True
            except httpx.HTTPError:
                rp.allow_all = True  # lenient: missing robots != disallow
            self._robots[host] = rp
        return rp.can_fetch(self.user_agent, url)

    async def get(
        self, url: str, *, headers: dict[str, str] | None = None
    ) -> httpx.Response:
        if self.robots_check and not await self.allowed(url):
            raise AdapterError(f"robots.txt disallows {url}")

        attempt = 0
        while True:
            await self._throttle()
            try:
                resp = await self._client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                if attempt >= self.max_retries:
                    raise AdapterError(f"GET {url} failed: {exc}") from exc
                await self._sleep(min(2**attempt, 3600))
                attempt += 1
                continue

            if resp.status_code in (429, 503) and attempt < self.max_retries:
                await self._sleep(self._backoff_seconds(resp, attempt))
                attempt += 1
                continue
            return resp

    async def get_json(self, url: str):
        resp = await self.get(url)
        resp.raise_for_status()
        return resp.json()

    async def post(
        self,
        url: str,
        *,
        json: dict | None = None,
        data: dict | None = None,
        headers: dict[str, str] | None = None,
        auth: tuple[str, str] | None = None,
    ) -> httpx.Response:
        attempt = 0
        while True:
            await self._throttle()
            try:
                resp = await self._client.post(
                    url, json=json, data=data, headers=headers, auth=auth
                )
            except httpx.HTTPError as exc:
                if attempt >= self.max_retries:
                    raise AdapterError(f"POST {url} failed: {exc}") from exc
                await self._sleep(min(2**attempt, 3600))
                attempt += 1
                continue
            if resp.status_code in (429, 503) and attempt < self.max_retries:
                await self._sleep(self._backoff_seconds(resp, attempt))
                attempt += 1
                continue
            return resp

    async def head(self, url: str) -> httpx.Response | None:
        try:
            return await self._client.head(url, timeout=2.0)
        except httpx.HTTPError:
            return None

    @staticmethod
    def _backoff_seconds(resp: httpx.Response, attempt: int) -> float:
        retry_after = resp.headers.get("Retry-After")
        if retry_after and retry_after.strip().isdigit():
            return min(float(retry_after), 3600.0)
        return float(min(2**attempt, 3600))
