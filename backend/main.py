from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

# [중요 1] 우리가 만든 로그인 로직(router.py)을 가져옵니다.
# 파일명이 router.py이고, 그 안의 변수명이 router라고 가정합니다.
from router import router as auth_router

import os
import requests
import traceback
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

app = FastAPI(
    title="SSAFY FIT-BOSS Backend",
    description="운동 추천 및 게이미피케이션 플랫폼 API",
    version="1.0.0",
    docs_url="/api/v1/docs",       # <--- 이 부분 추가
    openapi_url="/api/v1/openapi.json" # <--- 이 부분 추가
)

# [중요 2] CORS 설정 (프론트엔드와 통신하기 위해 필수!)
# 이게 없으면 Vue에서 로그인 버튼 눌렀을 때 'Network Error' 또는 'CORS Error'가 뜹니다.
origins = [
    "http://localhost:5173",      # Vue 기본 주소
    "http://127.0.0.1:5173",      # IP로 접속할 경우
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,        # 허용할 프론트엔드 주소들
    allow_credentials=True,       # 쿠키/헤더 포함 허용
    allow_methods=["*"],          # GET, POST, PUT, DELETE 등 모두 허용
    allow_headers=["*"],          # 모든 헤더 허용
)

# [중요 3] 가져온 라우터를 앱에 등록합니다.
# prefix="/api/v1"을 붙이면 주소 앞에 자동으로 붙습니다.
# 예: http://localhost:8000/api/v1/auth/google
app.include_router(auth_router, prefix="/api/v1")

# .env 파일 로드
load_dotenv()

# 환경변수에서 Webhook URL 가져오기 (없으면 None)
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
        
        # 2. Mattermost 알림 발송 (비동기 처리가 좋지만, 간단하게 동기로 처리)
        send_mattermost_alert(error_trace)
        
        # 3. 클라이언트에게 500 에러 응답
        return JSONResponse(
            status_code=500,
            content={"message": "Internal Server Error. 관리자에게 알림이 전송되었습니다."}
        )

# ... 아래에 기존 API 라우터들 ...
# 헬스 체크 API
@app.get("/")
def health_check():
    return {"status": "ok", "message": "FIT-BOSS Backend is running!"}