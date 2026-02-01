import os
import requests
import traceback
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from routers import user_router,sensor_router,game_router
# [중요 1] 라우터 가져오기
# 1. 기존 로그인 로직 (router.py 파일)
from router import router as auth_router
# 2. [NEW] 새로 만든 유저/마이페이지 로직 (routers/user_router.py 파일)
# 3. [NEW] LLM 추론 기능 라우터
from LLM추론기능구현.routers import exercise_router, analysis_router, recommendation_router, test_router

# .env 파일 로드
load_dotenv()

# FastAPI 앱 설정
app = FastAPI(
    title="SSAFY FIT-BOSS Backend",
    description="운동 추천 및 게이미피케이션 플랫폼 API",
    version="1.0.0",
    # [중요] 스웨거 문서 주소 설정 (접속 주소: http://localhost:8000/api/v1/docs)
    docs_url="/api/v1/docs",       
    openapi_url="/api/v1/openapi.json" 
)

app.include_router(sensor_router.router)
app.include_router(game_router.router)
# [중요 2] CORS 설정 (프론트엔드 통신 허용)
origins = [
    "http://localhost:5173",      # Vue 로컬 (npm run dev)
    "http://127.0.0.1:5173",      # IP 접속
    # 배포된 프론트엔드 도메인이 있다면 여기에 추가 (예: "https://j10...ssafy.io")
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,        # 허용할 프론트엔드 주소들
    allow_credentials=True,       # 쿠키/헤더 포함 허용
    allow_methods=["*"],          # GET, POST, PUT, DELETE 등 모두 허용
    allow_headers=["*"],          # 모든 헤더 허용
)

# [중요 3] 라우터 등록 (여기서 URL이 연결됩니다)

# 1. 구글 로그인 (기존) -> /api/v1/auth/google 등
app.include_router(auth_router, prefix="/api/v1")

# 2. [NEW] 마이페이지/유저 (신규) -> /api/v1/users/me/profile 등
# user_router 내부에서 이미 prefix="/api/v1/users"를 설정했으므로 그대로 등록합니다.
app.include_router(user_router.router)

# 3. [NEW] LLM 추론 기능 라우터 등록 -> /api/v1/llm/...
app.include_router(exercise_router, prefix="/api/v1/llm")
app.include_router(analysis_router, prefix="/api/v1/llm")
app.include_router(recommendation_router, prefix="/api/v1/llm")
app.include_router(test_router, prefix="/api/v1/llm")  # 테스트 페이지


# [중요 4] Mattermost 알림 설정
MM_WEBHOOK_URL = os.getenv("MM_WEBHOOK_URL")

def send_mattermost_alert(error_msg: str):
    """에러 메시지를 Mattermost로 전송하는 함수"""
    if not MM_WEBHOOK_URL:
        return # URL 설정이 없으면 전송 안 함

    payload = {
        "text": f":boom: **[Server Error]** FastAPI에서 예외가 발생했습니다.\n```python\n{error_msg}\n```",
        "username": "Backend Error Bot",
        "icon_url": "https://mattermost.com/wp-content/uploads/2022/02/icon_WS.png"
    }
    
    try:
        # 2초 안에 응답 없으면 무시 (봇 때문에 서버가 느려지면 안 되므로)
        requests.post(MM_WEBHOOK_URL, json=payload, timeout=2)
    except Exception as e:
        print(f"매터모스트 알림 전송 실패: {e}")

@app.middleware("http")
async def catch_exceptions_middleware(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:
        # 1. 에러 로그 출력 (서버 콘솔용)
        error_trace = traceback.format_exc()
        print(f"SERVER ERROR: {error_trace}")
        
        # 2. Mattermost 알림 발송
        send_mattermost_alert(error_trace)
        
        # 3. 클라이언트에게 500 에러 응답
        return JSONResponse(
            status_code=500,
            content={"message": "Internal Server Error. 관리자에게 알림이 전송되었습니다."}
        )

# 헬스 체크 API
@app.get("/")
def health_check():
    return {"status": "ok", "message": "FIT-BOSS Backend is running!"}