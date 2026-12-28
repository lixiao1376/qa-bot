import re
import time
from pathlib import Path
from typing import Annotated, Literal, Optional

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.knowledge_qa import ask_question
from app.analytics import get_events, get_stats, record_usage


# 项目根目录
BASE_DIR = Path(__file__).resolve().parent.parent

# 静态资源目录
IMAGE_DIR = BASE_DIR / "knowledge_base" / "images"
FRONTEND_DIR = BASE_DIR / "frontend"

MAX_IMAGE_DATA_URL_LENGTH = 7_000_000
IMAGE_DATA_URL_RE = re.compile(
    r"^data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$"
)


app = FastAPI(
    title="AI Coding Knowledge QA",
    description="基于 AI Coding 使用手册的图文问答系统",
    version="1.0.0",
)


# 图片静态资源
app.mount(
    "/images",
    StaticFiles(directory=str(IMAGE_DIR)),
    name="images",
)


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class QuestionRequest(BaseModel):
    question: str = Field(..., min_length=1)
    images: list[str] = Field(
        default_factory=list
    )
    history: list[HistoryMessage] = Field(
        default_factory=list
    )


def validate_user_images(images):
    for image in images:
        if not IMAGE_DATA_URL_RE.fullmatch(image):
            raise HTTPException(
                status_code=400,
                detail="图片格式仅支持 PNG、JPG、WebP"
            )

        if len(image) > MAX_IMAGE_DATA_URL_LENGTH:
            raise HTTPException(
                status_code=400,
                detail="单张图片过大，请压缩后重试"
            )


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.post("/ask")
def ask(
    request: QuestionRequest,
    x_session_id: Annotated[
        Optional[str], Header(alias="X-Session-ID")
    ] = None,
):
    question = request.question.strip()
    session_id = (x_session_id or "").strip()[:128] or None
    started_at = time.perf_counter()

    if not question:
        record_usage(
            session_id=session_id,
            question=question,
            status="error",
            duration_ms=round((time.perf_counter() - started_at) * 1000),
            error="问题不能为空",
        )
        raise HTTPException(status_code=400, detail="问题不能为空")

    try:
        validate_user_images(request.images)
    except HTTPException as exc:
        record_usage(
            session_id=session_id,
            question=question,
            status="error",
            duration_ms=round((time.perf_counter() - started_at) * 1000),
            error=exc.detail,
        )
        raise

    try:
        result = ask_question(
            question,
            request.images,
            [message.model_dump() for message in request.history],
        )
    except Exception as exc:
        record_usage(
            session_id=session_id,
            question=question,
            status="error",
            duration_ms=round((time.perf_counter() - started_at) * 1000),
            error=str(exc) or type(exc).__name__,
        )
        raise HTTPException(status_code=500, detail=f"问答处理失败：{exc}")

    images = []

    for image in result.get("images", []):
        image_path = Path(image["path"])

        images.append(
            {
                "id": image.get("id"),
                "filename": image.get("filename"),
                "url": f"/images/{image_path.name}",
                "description": image.get("description"),
                "score": image.get("score"),
                "section": image.get("section"),
                "subsection": image.get("subsection"),
                "heading_path": image.get("heading_path"),
            }
        )

    answer = result.get("answer", "")
    usage = result.get("usage") or {}
    record_usage(
        session_id=session_id,
        question=question,
        status="success",
        duration_ms=round((time.perf_counter() - started_at) * 1000),
        answer_length=len(answer),
        image_count=len(images),
        model=usage.get("model"),
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
    )

    return {
        "success": True,
        "question": question,
        "answer": answer,
        "images": images,
    }


@app.get("/admin")
def admin_page():
    return FileResponse(FRONTEND_DIR / "admin.html")


@app.get("/admin/stats")
def admin_stats(
    days: Annotated[int, Query(ge=1, le=365)] = 7,
):
    return get_stats(days)


@app.get("/admin/events")
def admin_events(
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return get_events(limit, offset)


# 前端页面挂载必须放在 API 路由之后，避免拦截 /health 和 /ask
app.mount(
    "/",
    StaticFiles(directory=str(FRONTEND_DIR), html=True),
    name="frontend",
)
