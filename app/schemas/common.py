from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class MetaSchema(CamelModel):
    page: int
    size: int
    total: int
    total_pages: int


class MessageResponse(CamelModel):
    message: str


class ErrorResponse(CamelModel):
    """Uniform error body produced by app.core.exceptions handlers (documented on /docs)."""

    status_code: int
    error_code: str
    message: str
    timestamp: str
    path: str


def error_responses(spec: dict[int, list[tuple[str, str]]]) -> dict:
    """Build FastAPI `responses=` with ErrorResponse model and one example per errorCode."""
    responses: dict = {}
    for status_code, items in spec.items():
        examples = {
            code: {
                "summary": code,
                "value": {
                    "statusCode": status_code,
                    "errorCode": code,
                    "message": message,
                    "timestamp": "2026-12-09T10:00:00+07:00",
                    "path": "/api/v1/...",
                },
            }
            for code, message in items
        }
        responses[status_code] = {
            "model": ErrorResponse,
            "description": " | ".join(code for code, _ in items),
            "content": {"application/json": {"examples": examples}},
        }
    return responses
