# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for HTTP 429 retry handling in AioHttpClient."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest import param

from aiperf.common.models import RequestRecord
from aiperf.common.models.error_models import ErrorDetails
from aiperf.transports.aiohttp_client import (
    HTTP_TOO_MANY_REQUESTS,
    AioHttpClient,
    _parse_retry_after,
)


@pytest.fixture
async def retry_client():
    """AioHttpClient configured with retries enabled and a small backoff."""
    client = AioHttpClient(
        timeout=600.0, max_retries=3, retry_delay=1.0, retry_max_delay=10.0
    )
    yield client
    await client.close()


def _record(status: int | None = None, **kwargs) -> RequestRecord:
    return RequestRecord(status=status, **kwargs)


class TestRetryAfterParsing:
    @pytest.mark.parametrize(
        "value,expected",
        [
            param("5", 5.0, id="integer-seconds"),
            param("2.5", 2.5, id="float-seconds"),
            param("  3 ", 3.0, id="whitespace"),
            param("0", 0.0, id="zero"),
            param("-1", None, id="negative"),
            param("not-a-number", None, id="http-date-or-garbage"),
            param("", None, id="empty"),
            param(None, None, id="missing"),
        ],
    )  # fmt: skip
    def test_parse_retry_after(self, value: str | None, expected: float | None) -> None:
        assert _parse_retry_after(value) == expected


class TestShouldRetry:
    async def test_retries_on_429_until_limit(
        self, retry_client: AioHttpClient
    ) -> None:
        assert retry_client._should_retry(_record(HTTP_TOO_MANY_REQUESTS), 0) is True
        assert retry_client._should_retry(_record(HTTP_TOO_MANY_REQUESTS), 2) is True
        # At the limit, no more retries.
        assert retry_client._should_retry(_record(HTTP_TOO_MANY_REQUESTS), 3) is False

    async def test_does_not_retry_success(self, retry_client: AioHttpClient) -> None:
        assert retry_client._should_retry(_record(200), 0) is False

    async def test_does_not_retry_other_errors(
        self, retry_client: AioHttpClient
    ) -> None:
        assert retry_client._should_retry(_record(500), 0) is False

    async def test_does_not_retry_cancelled(self, retry_client: AioHttpClient) -> None:
        cancelled = _record(HTTP_TOO_MANY_REQUESTS, cancellation_perf_ns=123)
        assert retry_client._should_retry(cancelled, 0) is False

    async def test_retries_disabled_by_default(self) -> None:
        client = AioHttpClient(timeout=600.0)  # max_retries defaults to 0
        try:
            assert client._should_retry(_record(HTTP_TOO_MANY_REQUESTS), 0) is False
        finally:
            await client.close()


class TestRetryDelay:
    async def test_exponential_backoff(self, retry_client: AioHttpClient) -> None:
        rec = _record(HTTP_TOO_MANY_REQUESTS)
        assert retry_client._retry_delay_seconds(rec, 1) == 1.0
        assert retry_client._retry_delay_seconds(rec, 2) == 2.0
        assert retry_client._retry_delay_seconds(rec, 3) == 4.0
        # Capped at retry_max_delay=10.0
        assert retry_client._retry_delay_seconds(rec, 10) == 10.0

    async def test_honors_retry_after_header(self, retry_client: AioHttpClient) -> None:
        rec = _record(
            HTTP_TOO_MANY_REQUESTS,
            error=ErrorDetails(code=429, message="x", details={"retry_after_s": 2.5}),
        )
        assert retry_client._retry_delay_seconds(rec, 1) == 2.5

    async def test_retry_after_capped(self, retry_client: AioHttpClient) -> None:
        rec = _record(
            HTTP_TOO_MANY_REQUESTS,
            error=ErrorDetails(code=429, message="x", details={"retry_after_s": 999}),
        )
        assert retry_client._retry_delay_seconds(rec, 1) == 10.0


class TestPostRequestRetryLoop:
    async def test_succeeds_after_retries(self, retry_client: AioHttpClient) -> None:
        """Throttled-then-successful request returns the successful attempt and
        records the number of retries performed."""
        attempts = [
            _record(HTTP_TOO_MANY_REQUESTS),
            _record(HTTP_TOO_MANY_REQUESTS),
            _record(200),
        ]
        with patch.object(
            retry_client,
            "_post_request_once",
            AsyncMock(side_effect=attempts),
        ) as mock_once:
            record = await retry_client.post_request("http://x", b"{}", {})

        assert record.status == 200
        assert record.error is None
        assert record.retry_count == 2
        assert mock_once.call_count == 3

    async def test_exhausts_retries(self, retry_client: AioHttpClient) -> None:
        """A request that is always throttled exhausts retries and stays an error."""
        always_429 = _record(
            HTTP_TOO_MANY_REQUESTS, error=ErrorDetails(code=429, message="busy")
        )
        with patch.object(
            retry_client,
            "_post_request_once",
            AsyncMock(return_value=always_429),
        ) as mock_once:
            record = await retry_client.post_request("http://x", b"{}", {})

        assert record.status == HTTP_TOO_MANY_REQUESTS
        assert record.error is not None
        assert record.retry_count == 3  # max_retries
        assert mock_once.call_count == 4  # initial + 3 retries

    async def test_no_retry_on_first_success(self, retry_client: AioHttpClient) -> None:
        with patch.object(
            retry_client,
            "_post_request_once",
            AsyncMock(return_value=_record(200)),
        ) as mock_once:
            record = await retry_client.post_request("http://x", b"{}", {})

        assert record.retry_count == 0
        assert mock_once.call_count == 1

    async def test_disabled_does_not_retry_429(self) -> None:
        client = AioHttpClient(timeout=600.0)  # max_retries=0
        try:
            with patch.object(
                client,
                "_post_request_once",
                AsyncMock(return_value=_record(HTTP_TOO_MANY_REQUESTS)),
            ) as mock_once:
                record = await client.post_request("http://x", b"{}", {})
            assert record.status == HTTP_TOO_MANY_REQUESTS
            assert record.retry_count == 0
            assert mock_once.call_count == 1
        finally:
            await client.close()


class TestRetryAfterCapturedFromResponse:
    async def test_429_response_captures_retry_after(
        self, retry_client: AioHttpClient
    ) -> None:
        """A 429 response surfaces its Retry-After header on the error details so
        the retry loop can honor it."""
        mock_response = Mock()
        mock_response.status = HTTP_TOO_MANY_REQUESTS
        mock_response.reason = "Too Many Requests"
        mock_response.headers = {"Retry-After": "7"}
        mock_response.text = AsyncMock(return_value="rate limited")

        request_ctx = AsyncMock()
        request_ctx.__aenter__ = AsyncMock(return_value=mock_response)
        request_ctx.__aexit__ = AsyncMock(return_value=None)

        session = AsyncMock()
        session.request = Mock(return_value=request_ctx)

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=session)
        session_ctx.__aexit__ = AsyncMock(return_value=None)

        with patch("aiohttp.ClientSession", return_value=session_ctx):
            record = await retry_client._request("POST", "http://x", {}, data=b"{}")

        assert record.status == HTTP_TOO_MANY_REQUESTS
        assert record.error is not None
        assert record.error.details == {"retry_after_s": 7.0}
