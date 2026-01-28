import os
from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    """
    [환경 변수 관리 클래스]
    .env 파일의 내용을 읽어와 Python 객체로 매핑합니다.
    """

    # ----------------------------------------------------------------
    # 1. 데이터베이스(MySQL) 연결 정보
    # ----------------------------------------------------------------
    MYSQL_USER: str
    MYSQL_PASSWORD: str
    MYSQL_HOST: str
    MYSQL_PORT: int
    MYSQL_DB: str
    
    # ----------------------------------------------------------------
    # 2. 보안 및 인증(JWT) 관련 설정
    # ----------------------------------------------------------------
    SECRET_KEY: str
    
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # ----------------------------------------------------------------
    # 3. 구글 소셜 로그인 (OAuth2) 설정
    # (개발 단계에서 에러 방지를 위해 Optional로 변경하거나, 
    # .env에 더미 값을 채워넣어야 합니다. 여기서는 필수값으로 유지합니다.)
    # ----------------------------------------------------------------
    GOOGLE_CLIENT_ID: str      
    GOOGLE_CLIENT_SECRET: str  
    GOOGLE_REDIRECT_URI: str   
    
    MM_WEBHOOK_URL: Optional[str] = None

    class Config:
        """
        [설정 로드 규칙 정의]
        """
        # 1. 현재 파일(config.py)의 절대 경로를 구합니다.
        # 예: .../S14P11E102/backend/db
        _current_file_dir = os.path.dirname(os.path.abspath(__file__))

        # 2. .env 파일이 있는 'backend' 루트 경로를 계산합니다.
        # 현재 config.py가 'backend/db/' 안에 있다면, 부모의 부모 폴더가 아니라 '부모 폴더'가 backend입니다.
        # 상황 1: config.py가 backend/db/config.py 에 있는 경우 -> os.path.dirname을 한 번 더 써야 함
        # 상황 2: config.py가 backend/config.py 에 있는 경우 -> _current_file_dir 그대로 사용
        
        # [수정 포인트] 
        # config.py가 'backend/db' 폴더 안에 있다고 가정하고 한 단계 위로 올라갑니다.
        # 만약 config.py를 'backend' 폴더로 옮기셨다면 아래 줄을 주석 처리하고 
        # _base_dir = _current_file_dir 로 변경하세요.
        _base_dir = os.path.dirname(_current_file_dir) 

        # 3. 경로 결합
        env_file = os.path.join(_base_dir, ".env")
        env_file_encoding = "utf-8"
        
        # .env 파일에 정의되지 않은 추가 변수가 있어도 에러를 내지 않도록 설정 (안전장치)
        extra = "ignore"

# ----------------------------------------------------------------
# 전역 설정 인스턴스 생성
# ----------------------------------------------------------------
settings = Settings() #type:ignore