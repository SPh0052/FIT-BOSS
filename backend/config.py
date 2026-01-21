# backend/config.py
from pydantic_settings import BaseSettings
import os
class Settings(BaseSettings):
    # 여기에 변수명만 선언합니다. (기본값 X -> 보안 강화)
    # .env 파일에 이 이름들이 반드시 있어야 합니다.
    MYSQL_USER: str
    MYSQL_PASSWORD: str
    MYSQL_HOST: str
    MYSQL_PORT: int
    MYSQL_DB: str
    
    SECRET_KEY: str
    ALGORITHM: str = "HS256" # 이건 공개돼도 상관없는 알고리즘이라 기본값 가능
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    class Config:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        # 그 폴더 안에 있는 .env 파일을 지목
        env_file = os.path.join(base_dir, ".env")
        env_file_encoding = "utf-8"

# 설정 인스턴스 생성 (이걸 다른 파일에서 가져다 씀)
settings = Settings()
