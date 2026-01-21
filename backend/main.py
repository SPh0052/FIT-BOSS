from fastapi import FastAPI
# [변경] Alembic을 사용하므로 이제 main.py에서 직접 DB 엔진을 건드릴 필요가 없습니다.
# from database import engine 
# import models 

# 1. 앱 생성
app = FastAPI(
    title="SSAFY FIT-BOSS Backend",
    description="운동 추천 및 게이미피케이션 플랫폼 API",
    version="1.0.0"
)

# 2. DB 테이블 자동 생성 (삭제/주석 처리)
# [설명] 이제부터 테이블 생성과 변경은 'alembic upgrade head' 명령어로 관리합니다.
# 서버가 켜질 때마다 멋대로 테이블을 만들지 않도록 아래 줄을 막아둡니다.
# models.Base.metadata.create_all(bind=engine)

# 3. 헬스 체크 API (접속 테스트용)
@app.get("/")
def health_check():
    return {"status": "ok", "message": "FIT-BOSS Backend is running!"}