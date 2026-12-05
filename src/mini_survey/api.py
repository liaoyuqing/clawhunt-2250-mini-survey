"""FastAPI application exposing the two mini-program survey endpoints."""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from collections.abc import Iterator

from fastapi import Depends, FastAPI, Header, Request, status
from sqlalchemy.orm import Session

from .clock import Clock, clock_from_override
from .config import Settings, load_settings
from .db import Base, Database, build_engine
from .errors import ApiError, ErrorCode, api_error_handler
from .events import EventBus, build_event_bus
from .limits import BodySizeLimitMiddleware
from .schemas import HealthOut, SubmitRequest, SubmitResponseOut, SurveyViewOut
from .service import resolve, submit_answers, survey_view

logger = logging.getLogger("mini_survey.api")

MEMBER_HEADER = "X-Mini-Member-Id"


def parse_uuid(raw: str, code: str, message: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw))
    except (ValueError, AttributeError, TypeError):
        raise ApiError(404, code, message) from None


def create_app(
    settings: Settings | None = None,
    *,
    database: Database | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    """Build the application.

    Tests inject their own Database and FrozenClock; production uses the
    environment (see config.load_settings).
    """
    resolved_settings = settings or load_settings()
    db = database or Database(
        build_engine(resolved_settings.database_url, echo=resolved_settings.sql_echo)
    )
    the_clock = clock or clock_from_override(resolved_settings.clock_override)
    bus: EventBus = build_event_bus(resolved_settings.event_sink)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if resolved_settings.auto_create_schema:
            Base.metadata.create_all(bind=db.engine)
        yield
        db.dispose()

    app = FastAPI(
        title="Mini program - post-event survey",
        version="1.0.0",
        description="签到资格校验 / 获取题目 / 一次性提交（会后问卷）",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.db = db
    app.state.clock = the_clock
    app.state.bus = bus

    app.add_middleware(
        BodySizeLimitMiddleware,
        limit=resolved_settings.max_body_bytes,
        code=ErrorCode.PAYLOAD_TOO_LARGE,
    )
    app.add_exception_handler(ApiError, api_error_handler)

    def get_session(request: Request) -> Iterator[Session]:
        session = request.app.state.db.session()
        try:
            yield session
        finally:
            session.close()

    def get_clock(request: Request) -> Clock:
        return request.app.state.clock

    def get_bus(request: Request) -> EventBus:
        return request.app.state.bus

    def get_member_id(
        request: Request,
        x_mini_member_id: str | None = Header(default=None, alias=MEMBER_HEADER),
    ) -> uuid.UUID:
        """Resolve the current member.

        Interface stub: in production the login gateway (WeChat session, another
        work package) authenticates the caller and injects the *verified* member
        id; this dependency is the single place that has to be replaced.

        Reading identity from a request header is unauthenticated (any client can
        claim any id), so it stays disabled unless the operator opts in with
        MINI_SURVEY_ALLOW_HEADER_AUTH=1 for local demos.
        """
        if not request.app.state.settings.allow_header_auth:
            raise ApiError(
                status.HTTP_401_UNAUTHORIZED,
                ErrorCode.IDENTITY_REQUIRES_GATEWAY,
                "生产必须由登录网关注入已验证身份；内置的请求头身份仅在"
                " MINI_SURVEY_ALLOW_HEADER_AUTH=1 的本地演示中启用",
                {"header_auth_enabled": False},
            )
        raw = (x_mini_member_id or "").strip()
        if not raw:
            raise ApiError(
                status.HTTP_401_UNAUTHORIZED,
                ErrorCode.UNAUTHENTICATED,
                "缺少会员身份（小程序会话）",
            )
        try:
            return uuid.UUID(raw)
        except (ValueError, TypeError, AttributeError):
            raise ApiError(
                status.HTTP_401_UNAUTHORIZED,
                ErrorCode.UNAUTHENTICATED,
                "会员身份无效",
            ) from None

    @app.get("/healthz", response_model=HealthOut)
    def healthz(request: Request) -> HealthOut:
        database_state = "ok" if request.app.state.db.check_connection() else "error"
        return HealthOut(
            status="ok",
            service=request.app.state.settings.service_name,
            database=database_state,
        )

    @app.get(
        "/api/mini/events/{event_id}/survey",
        response_model=SurveyViewOut,
        response_model_exclude_none=True,
    )
    def get_event_survey(
        event_id: str,
        session: Session = Depends(get_session),
        clock: Clock = Depends(get_clock),
        member_id: uuid.UUID = Depends(get_member_id),
    ) -> SurveyViewOut:
        parsed = parse_uuid(event_id, ErrorCode.EVENT_NOT_FOUND, "活动不存在或已下线")
        resolution = resolve(session, parsed, member_id, clock.now())
        return survey_view(resolution)

    @app.post(
        "/api/mini/events/{event_id}/survey/responses",
        response_model=SubmitResponseOut,
        status_code=status.HTTP_201_CREATED,
    )
    def create_survey_response(
        event_id: str,
        payload: SubmitRequest,
        session: Session = Depends(get_session),
        clock: Clock = Depends(get_clock),
        bus: EventBus = Depends(get_bus),
        member_id: uuid.UUID = Depends(get_member_id),
    ) -> SubmitResponseOut:
        parsed = parse_uuid(event_id, ErrorCode.EVENT_NOT_FOUND, "活动不存在或已下线")
        return submit_answers(
            session,
            event_id=parsed,
            member_id=member_id,
            answers=payload.answers,
            now=clock.now(),
            bus=bus,
        )

    return app


app = create_app()
