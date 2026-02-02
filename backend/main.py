from contextlib import asynccontextmanager
import os
import requests
import traceback
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from routers import user_router,sensor_router,game_router,rank_router
from sqlalchemy.orm import Session
from db.database import SessionLocal
from db.models import GameLog
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from routers.account_router import router as auth_router

from LLM_Reasoning_Ability.routers import exercise_router, analysis_router, recommendation_router, test_router

# .env 파일 로드
load_dotenv()

# ==========================================
# 1. 스케줄러 & Lifespan 설정 (앱 생성보다 먼저 정의해야 함)
# ==========================================


# ⏰ [스케줄러 함수] 실제 DB를 초기화하는 로직
def reset_weekly_ranking_job():
    db: Session = SessionLocal()
    try:

        # 모든 점수 0점, 클리어 기록 초기화
        db.query(GameLog).update({GameLog.score: 0, GameLog.is_clear: False})
        db.commit()
    except Exception as e:
        print(f"❌ [Scheduler Error] {e}")
        db.rollback()
    finally:
        db.close()


# 🚀 [Lifespan] 서버 시작/종료 시 실행될 로직
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. 서버 켜질 때 스케줄러 시작
    scheduler = BackgroundScheduler()

    # 2. 작업 등록: 매주 월요일(mon) 오전 9시 0분 0초 (Asia/Seoul 기준)
    scheduler.add_job(
        reset_weekly_ranking_job,
        CronTrigger(day_of_week="mon", hour=9, minute=0, timezone="Asia/Seoul"),
    )
    scheduler.start()

    yield  # 여기서 서버가 돌아감

    # 3. 서버 꺼질 때 스케줄러 종료
    scheduler.shutdown()


# ==========================================
# 2. FastAPI 앱 생성 (단 한 번만 생성해야 함!)
# ==========================================
app = FastAPI(
    title="SSAFY FIT-BOSS Backend",
    description="운동 추천 및 게이미피케이션 플랫폼 API",
    version="1.0.0",
    # [중요] 스웨거 문서 주소 설정
    docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
    # [중요] 여기에 lifespan을 연결합니다
    lifespan=lifespan,
)


# ==========================================
# 3. 미들웨어 & 라우터 설정
# ==========================================

# [CORS 설정]
origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# [라우터 등록]
app.include_router(sensor_router.router)
app.include_router(game_router.router)
app.include_router(rank_router.router)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(user_router.router)  # prefix는 user_router 내부에서 설정됨

# 3. [NEW] LLM 추론 기능 라우터 등록 -> /api/v1/llm/...
app.include_router(exercise_router, prefix="/api/v1/llm")
app.include_router(analysis_router, prefix="/api/v1/llm")
app.include_router(recommendation_router, prefix="/api/v1/llm")
app.include_router(test_router, prefix="/api/v1/llm")  # 테스트 페이지


# [Mattermost 에러 알림 설정]
MM_WEBHOOK_URL = os.getenv("MM_WEBHOOK_URL")


def send_mattermost_alert(error_msg: str):
    if not MM_WEBHOOK_URL:
        return

    payload = {
        "text": f":boom: **[Server Error]** FastAPI에서 예외가 발생했습니다.\n```python\n{error_msg}\n```",
        "username": "Backend Error Bot",
        "icon_url": "https://mattermost.com/wp-content/uploads/2022/02/icon_WS.png",
    }

    try:
        requests.post(MM_WEBHOOK_URL, json=payload, timeout=2)
    except Exception as e:
        print(f"매터모스트 알림 전송 실패: {e}")


@app.middleware("http")
async def catch_exceptions_middleware(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:
        error_trace = traceback.format_exc()
        print(f"SERVER ERROR: {error_trace}")
        send_mattermost_alert(error_trace)
        return JSONResponse(
            status_code=500,
            content={
                "message": "Internal Server Error. 관리자에게 알림이 전송되었습니다."
            },
        )


# 헬스 체크 API
@app.get("/")
def health_check():
    return {"status": "ok", "message": "FIT-BOSS Backend is running!"}