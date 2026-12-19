import asyncio
import math
from typing import Any
from urllib.parse import urlencode

import httpx
from unifi_mcp.config import UnifiConfig
from unifi_mcp.cache import TTLCache
from unifi_mcp.auth.discovery import DiscoveryRegistry
from unifi_mcp.errors import UnifiError, ErrorCategory, status_to_category

# Integration API list endpoints accept offset/limit. The official spec
# (Network 10.6.106) caps `limit` at 200 on every list endpoint except one
# that allows 1000, so 200 is the safe default and 1000 the hard ceiling.
INTEGRATION_PAGE_SIZE = 200
INTEGRATION_PAGE_SIZE_MAX = 1000

# Protect's Integration API allows 10 requests per second and answers bursts
# with HTTP 429 plus `Retry-After: 1` (verified on Protect 7.2.105). Retry a
# bounded number of times, honoring Retry-After but never waiting longer than
# the cap, then surface RATE_LIMITED to the caller.
RATE_LIMIT_RETRIES = 3
RATE_LIMIT_MAX_WAIT_SECONDS = 5.0
# POST endpoints that are pure queries: the body is a filter or window and the
# request cannot change console state, so replaying one after a 429 is safe.
# Matched as a suffix of the resolved request path. Every other POST, and all
# PUT, PATCH and DELETE requests, count as mutations and are not replayed.
READ_ONLY_POST_PATHS = (
    "/system-log/all",    # paged event query
    "/system-log/count",  # aggregate count query
)
# Client-wide request timeout; slow commands pass a longer per-request timeout.
DEFAULT_TIMEOUT_SECONDS = 30.0


def _safe_to_replay(method: str, path: str) -> bool:
    """Whether a 429 on this request may be answered with another request.

    GET is always safe. POST is safe only for the query endpoints in
    READ_ONLY_POST_PATHS. PUT, PATCH and DELETE are never replayed: the console
    may have applied the change before answering 429, and repeating it could
    apply it a second time with an outcome the caller cannot see.
    """
    if method == "GET":
        return True
    if method == "POST":
        return any(path.endswith(suffix) for suffix in READ_ONLY_POST_PATHS)
    return False


def _retry_wait_seconds(response: httpx.Response, attempt: int) -> float:
    """Seconds to wait before retry `attempt` (0-based) of a 429 response.

    Uses a numeric Retry-After header when it is finite and positive, otherwise
    exponential backoff (1, 2, 4 seconds). Never exceeds the cap.
    """
    backoff = float(2 ** attempt)
    try:
        wait = float(response.headers.get("retry-after", ""))
    except ValueError:
        wait = backoff
    if not math.isfinite(wait) or wait <= 0:
        wait = backoff
    return min(wait, RATE_LIMIT_MAX_WAIT_SECONDS)


def _status_error(
    category: ErrorCategory, method: str, path: str, status: int, *, replayed: bool = True
) -> UnifiError:
    """Build the UnifiError for a mapped HTTP error status.

    `replayed` says whether the request was retried after a 429. A mutating
    request that was not replayed gets a message telling the caller to check
    the console state before retrying, rather than one that assumes the write
    never happened.
    """
    message = f"{method} {path} returned {status}"
    if category == ErrorCategory.RATE_LIMITED:
        if replayed:
            message += (
                f" after {RATE_LIMIT_RETRIES} retries (the console is rate limiting "
                "requests; wait a few seconds and retry)"
            )
        else:
            message += (
                " and was not replayed automatically: this request changes console "
                "state and the console may have applied it before answering 429. "
                "Check the console state before retrying."
            )
    return UnifiError(category, message, endpoint=path)


def _clean_params(params: dict[str, Any] | None) -> dict[str, Any]:
    """Drop None values and render booleans the way UniFi expects (true/false)."""
    if not params:
        return {}
    return {
        key: (str(value).lower() if isinstance(value, bool) else value)
        for key, value in params.items()
        if value is not None
    }


def _cache_key(category: str, resolved: str, params: dict[str, Any]) -> str:
    if not params:
        return f"{category}:{resolved}"
    query = urlencode(sorted(params.items()), doseq=True)
    return f"{category}:{resolved}?{query}"


def _page_items(page: Any) -> tuple[list, int | None]:
    """Extract (items, totalCount) from an Integration API page response."""
    if isinstance(page, list):
        return page, None
    if isinstance(page, dict):
        data = page.get("data")
        total = page.get("totalCount")
        items = data if isinstance(data, list) else []
        return items, total if isinstance(total, int) else None
    return [], None


class UnifiClient:
    """Async HTTP client for the UniFi API with API key auth, caching, and discovery logging."""

    def __init__(self, config: UnifiConfig, cache: TTLCache, discovery: DiscoveryRegistry) -> None:
        self.config = config
        self.cache = cache
        self.discovery = discovery
        self._site_id: str | None = None
        self._http = httpx.AsyncClient(
            base_url=config.unifi_host,
            headers={"X-API-Key": config.unifi_api_key},
            verify=config.unifi_verify_ssl,
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )

    async def get(
        self,
        path: str,
        cache_category: str | None = None,
        cache_ttl: float | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict:
        """GET request with optional caching and URL-encoded query parameters.

        `params` values of None are dropped and booleans are sent as
        true/false. The cache key includes the encoded query so different
        pages or filters never share a cache entry.
        """
        resolved = await self._resolve_path(path)
        query = _clean_params(params)
        key = _cache_key(cache_category, resolved, query) if cache_category else None

        if key:
            cached = self.cache.get(key)
            if cached is not None:
                return cached

        if query:
            result = await self._request("GET", resolved, params=query)
        else:
            result = await self._request("GET", resolved)

        if key and cache_ttl:
            self.cache.set(key, result, cache_ttl)

        return result

    async def get_all_pages(
        self,
        path: str,
        *,
        filter: str | None = None,  # noqa: A002 (matches the API parameter name)
        page_size: int = INTEGRATION_PAGE_SIZE,
        max_items: int = 5000,
        cache_category: str | None = None,
        cache_ttl: float | None = None,
    ) -> list:
        """Collect every item from a paginated Integration API list endpoint.

        Requests `offset`/`limit` pages (plus the official `filter` expression
        when given) and stops at `totalCount`, on a short or empty page, or once
        `max_items` items are collected. A bare-list response is treated as a
        single unpaginated page.
        """
        if not 1 <= page_size <= INTEGRATION_PAGE_SIZE_MAX:
            raise ValueError(f"page_size must be between 1 and {INTEGRATION_PAGE_SIZE_MAX}")
        items: list = []
        while len(items) < max_items:
            limit = min(page_size, max_items - len(items))
            page = await self.get(
                path, cache_category=cache_category, cache_ttl=cache_ttl,
                params={"offset": len(items), "limit": limit, "filter": filter},
            )
            batch, total = _page_items(page)
            items = [*items, *batch]
            if isinstance(page, list) or not batch:
                break
            if total is not None:
                if len(items) >= total:
                    break
            elif len(batch) < limit:
                break
        return items[:max_items]

    async def get_binary(self, path: str) -> tuple[bytes, str]:
        """GET request that returns raw bytes plus content-type.

        Used for endpoints that return non-JSON payloads such as camera snapshots
        (image/jpeg) or backup files (application/octet-stream).
        """
        resolved = await self._resolve_path(path)
        try:
            response = await self._send("GET", resolved)

            if response.status_code >= 400:
                category = status_to_category(response.status_code)
                if category:
                    raise _status_error(category, "GET", resolved, response.status_code)
                response.raise_for_status()

            return response.content, response.headers.get("content-type", "")
        except httpx.ConnectError:
            self.discovery.log(resolved, "GET", 0)
            raise UnifiError(
                ErrorCategory.CONNECTION_ERROR,
                f"Cannot reach UniFi console at {self.config.unifi_host}",
                endpoint=resolved,
            )
        except UnifiError:
            raise
        except httpx.HTTPError as e:
            raise UnifiError(
                ErrorCategory.CONNECTION_ERROR,
                f"HTTP error: {e}",
                endpoint=resolved,
            )

    async def post(
        self, path: str, json: dict | None = None, timeout: float | None = None
    ) -> dict:
        """POST request. `timeout` (seconds) overrides the client default for slow commands."""
        return await self._request(
            "POST", await self._resolve_path(path), json=json, timeout=timeout
        )

    async def put(self, path: str, json: dict | None = None) -> dict:
        """PUT request."""
        return await self._request("PUT", await self._resolve_path(path), json=json)

    async def patch(self, path: str, json: dict | None = None) -> dict:
        """PATCH request."""
        return await self._request("PATCH", await self._resolve_path(path), json=json)

    async def delete(self, path: str) -> dict:
        """DELETE request."""
        return await self._request("DELETE", await self._resolve_path(path))

    def invalidate_cache(self, category: str) -> None:
        """Invalidate all cache entries for a category. Called after mutations."""
        self.cache.invalidate(category)

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._http.aclose()

    async def _resolve_path(self, path: str) -> str:
        """Replace {site} and {site_id} placeholders.

        {site} is the legacy/V2 string identifier (e.g., 'default').
        {site_id} is the Integration API UUID, fetched lazily on first use.
        """
        resolved = path.replace("{site}", self.config.unifi_site)
        if "{site_id}" in resolved:
            site_id = await self._ensure_site_id()
            resolved = resolved.replace("{site_id}", site_id)
        return resolved

    async def _ensure_site_id(self) -> str:
        """Fetch and cache the Integration API site UUID for the configured site.

        The Integration API addresses sites by UUID rather than the legacy short
        name. We look up the site whose `internalReference` matches the configured
        `unifi_site` and cache its `id` for the lifetime of the client.
        """
        if self._site_id is not None:
            return self._site_id

        response = await self._request("GET", "/proxy/network/integration/v1/sites")
        if isinstance(response, dict):
            site_list = response.get("data", [])
        elif isinstance(response, list):
            site_list = response
        else:
            site_list = []

        for site in site_list:
            if site.get("internalReference") == self.config.unifi_site:
                site_id = site.get("id")
                if site_id:
                    self._site_id = site_id
                    return site_id

        raise UnifiError(
            ErrorCategory.NOT_FOUND,
            f"No Integration API site found with internalReference='{self.config.unifi_site}'",
            endpoint="/proxy/network/integration/v1/sites",
        )

    async def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """Send one request, retrying HTTP 429 with bounded Retry-After waits.

        GET and the read-only POST query endpoints are retried. A mutating
        request that meets a 429 is returned after a single attempt, so the
        caller can report the write was not repeated. Every attempt is logged
        to the discovery registry. The final response is returned as-is; a
        persistent 429 maps to RATE_LIMITED in the callers.
        """
        replayable = _safe_to_replay(method, path)
        for attempt in range(RATE_LIMIT_RETRIES + 1):
            response = await self._http.request(method, path, **kwargs)
            self.discovery.log(path, method, response.status_code)
            if (
                response.status_code != 429
                or not replayable
                or attempt == RATE_LIMIT_RETRIES
            ):
                return response
            await asyncio.sleep(_retry_wait_seconds(response, attempt))
        return response

    async def _request(
        self,
        method: str,
        path: str,
        json: dict | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict:
        """Execute an HTTP request with error handling and discovery logging.

        `timeout` None keeps the client default (httpx treats None as "no limit").
        """
        request_timeout = (
            httpx.USE_CLIENT_DEFAULT if timeout is None
            # A longer wait for the reply, but an unreachable console still fails fast.
            else httpx.Timeout(timeout, connect=DEFAULT_TIMEOUT_SECONDS)
        )
        try:
            response = await self._send(
                method, path, json=json, params=params, timeout=request_timeout
            )

            if response.status_code >= 400:
                category = status_to_category(response.status_code)
                if category:
                    raise _status_error(
                        category, method, path, response.status_code,
                        replayed=_safe_to_replay(method, path),
                    )
                response.raise_for_status()

            content_type = response.headers.get("content-type", "")
            if "application/json" not in content_type:
                # UniFi v2 DELETE endpoints return 200 with an empty body and no
                # JSON content-type. Treat any empty 2xx response as success
                # rather than failing the caller.
                if not response.content:
                    return {}
                raise UnifiError(
                    ErrorCategory.UNEXPECTED_RESPONSE,
                    f"{method} {path} returned non-JSON content-type '{content_type}' "
                    f"(status {response.status_code})",
                    endpoint=path,
                )
            return response.json()

        except httpx.ConnectError:
            self.discovery.log(path, method, 0)
            raise UnifiError(
                ErrorCategory.CONNECTION_ERROR,
                f"Cannot reach UniFi console at {self.config.unifi_host}",
                endpoint=path,
            )
        except UnifiError:
            raise
        except httpx.TimeoutException as e:
            raise UnifiError(
                ErrorCategory.CONNECTION_ERROR,
                f"{method} {path} timed out ({type(e).__name__}); "
                "the request may still have completed on the console",
                endpoint=path,
            )
        except httpx.HTTPError as e:
            raise UnifiError(
                ErrorCategory.CONNECTION_ERROR,
                f"HTTP error: {e}",
                endpoint=path,
            )
