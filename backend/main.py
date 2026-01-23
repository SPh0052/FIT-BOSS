from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

# [중요 1] 우리가 만든 로그인 로직(router.py)을 가져옵니다.
# 파일명이 router.py이고, 그 안의 변수명이 router라고 가정합니다.
from router import router as auth_router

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


# 헬스 체크 API
@app.get("/")
def health_check():
    return {"status": "ok", "message": "FIT-BOSS Backend is running!"}