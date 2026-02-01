# backend/database.py
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from .config import settings
import redis.asyncio as redis

# ----------------------------------------------------------------
# 1. SQLAlchemy(MySQL) 연결 설정
# ----------------------------------------------------------------

# config.py에서 로드한 환경변수를 사용하여 DB 접속 URL을 조립합니다.
# 형식: mysql+pymysql://<user>:<password>@<host>:<port>/<db_name>
SQLALCHEMY_DATABASE_URL = f"mysql+pymysql://{settings.MYSQL_USER}:{settings.MYSQL_PASSWORD}@{settings.MYSQL_HOST}:{settings.MYSQL_PORT}/{settings.MYSQL_DB}"

# 데이터베이스 엔진 생성 (실제 DB와의 연결 통로)
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    # echo=True: 실행되는 모든 SQL 쿼리를 콘솔에 출력합니다. (디버깅용)
    # TODO: 실제 배포(Production) 환경에서는 성능을 위해 False로 변경해야 합니다.
    echo=True,
)

# ----------------------------------------------------------------
# 2. DB 세션(Session) 설정
# ----------------------------------------------------------------
# SessionLocal: 실제로 DB 작업을 수행할 때마다 찍어내는 '세션 공장'입니다.
# - autocommit=False: 실수로 커밋되는 것을 방지, 개발자가 명시적으로 commit() 해야 함.
# - autoflush=False: flush()를 수동으로 제어함.
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ORM 모델들이 상속받을 부모 클래스 (Base)
# models.py에서 class User(Base): 형태로 사용됩니다.
Base = declarative_base()

def get_db():
    """
    [FastAPI Dependency]
    API 요청이 들어올 때 DB 세션을 열고, 작업이 끝나면 반드시 닫습니다.
    Depends(get_db)를 통해 라우터에 주입됩니다.
    """
    db = SessionLocal()
    try:
        yield db  # 라우터 로직이 실행되는 동안 세션을 유지해줍니다.
    finally:
        db.close() # 요청 처리가 끝나거나 에러가 나더라도 세션을 반드시 반납합니다.


# ----------------------------------------------------------------
# 3. Redis(비동기) 연결 설정
# ----------------------------------------------------------------
# 비동기 처리를 위해 redis.asyncio를 사용합니다.
redis_client = redis.Redis(
    host="localhost",          # 주의: Docker Compose 간 통신 시 서비스명(예: 'redis')으로 변경 필요할 수 있음
    port=6379,
    db=0,                      # 기본 데이터베이스(0번) 사용
    decode_responses=True,     # True 설정 시, 데이터를 bytes가 아닌 str(문자열)로 반환합니다.
)

async def get_redis():
    """
    [FastAPI Dependency]
    Redis 클라이언트 객체를 반환합니다.
    라우터에서 await get_redis() 형태로 사용하지 않고 Depends로 주입받아 사용합니다.
    """
    return redis_client