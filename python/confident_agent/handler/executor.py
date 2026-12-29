import asyncio
import inspect
import json
import logging
from contextlib import nullcontext
from typing import Any, Callable, ContextManager

from ..schemas import RelayRequest, RelayResponse, RelayResponseType, Request, Response

logger = logging.getLogger("relay-agent")


async def execute_handler(fn: Callable, request: RelayRequest) -> RelayResponse:
    try:
        body = request.body if isinstance(request.body, dict) else {}
        handler_request = Request.model_validate(body)

        with _link_traces(handler_request):
            if inspect.iscoroutinefunction(fn):
                result = await asyncio.wait_for(
                    fn(handler_request), timeout=request.timeout
                )
            else:
                result = await asyncio.wait_for(
                    asyncio.to_thread(fn, handler_request), timeout=request.timeout
                )

        response = _normalize(result)
        return RelayResponse(
            id=request.id,
            type=RelayResponseType.RESPONSE,
            statusCode=200,
            headers={"Content-Type": "application/json"},
            body=response.model_dump_json(),
        )
    except asyncio.TimeoutError:
        logger.error(
            f"handler timed out after {request.timeout}s (request {request.id})"
        )
        return _error_response(
            request.id, f"handler timed out after {request.timeout}s"
        )
    except Exception as e:
        logger.error(f"handler raised for request {request.id}: {e}")
        return _error_response(request.id, str(e) or type(e).__name__)


def _link_traces(request: Request) -> ContextManager[Any]:
    """Puts the test case and turn IDs on the traces the handler starts, when it
    is traced with confident-trace. Never fails the request."""
    if not request.test_case_id:
        return nullcontext()
    ids = {"test_case_id": request.test_case_id}
    if request.turn_id:
        ids["turn_id"] = request.turn_id
    try:
        from confident_trace import trace_context

        return trace_context(**ids)
    except ImportError:
        return nullcontext()
    except Exception as e:
        logger.warning(f"could not link traces: {e}")
        return nullcontext()


def _normalize(result: Any) -> Response:
    if isinstance(result, Response):
        return result
    if isinstance(result, str):
        return Response(output=result)
    if result is None:
        raise ValueError("handler returned None — return a string or a Response")
    raise ValueError(
        f"handler returned {type(result).__name__} — return a string or a Response"
    )


def _error_response(request_id: str, message: str) -> RelayResponse:
    return RelayResponse(
        id=request_id,
        type=RelayResponseType.ERROR,
        statusCode=500,
        headers={"Content-Type": "application/json"},
        body=json.dumps({"error": message}),
    )
