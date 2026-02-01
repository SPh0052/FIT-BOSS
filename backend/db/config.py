import os
from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    """
    [환경 변수 관리 클래스]
    os.getcwd()를 사용하여 프로젝트 실행 루트에서 .env 파일을 찾습니다.
    """

    # 1. 데이터베이스
    MYSQL_USER: str
    MYSQL_PASSWORD: str
    MYSQL_HOST: str
    MYSQL_PORT: int
    MYSQL_DB: str

    # 2. 보안
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # 3. 구글 로그인
    GOOGLE_CLIENT_ID: str      
    GOOGLE_CLIENT_SECRET: str  
    GOOGLE_REDIRECT_URI: str   
    
    MM_WEBHOOK_URL: Optional[str] = None

    # 4. GMS Gemini API
    GMS_KEY: Optional[str] = None

    class Config:
        # [수정됨] 복잡한 경로 계산 대신 실행 위치(CWD) 기준 설정
        # 장점: 파일 위치가 바뀌어도 실행 위치만 루트라면 코드 수정 불필요
        env_file = os.path.join(os.getcwd(), ".env")
        env_file_encoding = "utf-8"
        extra = "ignore"

settings = Settings() #type:ignore