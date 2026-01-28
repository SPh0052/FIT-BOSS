from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Boolean,
    DateTime,
    Time,
    ForeignKey,
    BigInteger,
    Enum,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from .database import Base


# ==========================================
# 1. 사용자 (Users)
# - 서비스의 핵심 회원 정보를 저장하는 테이블
# - 기본 신체 정보(키, 몸무게)를 포함하여 운동량 계산의 기초 데이터로 활용됨
# ==========================================
class User(Base):
    __tablename__ = "users"

    # 기본키 (PK): 자동 증가하는 고유 ID
    user_id = Column(BigInteger, primary_key=True, index=True, autoincrement=True)

    # 이메일: 로그인 ID로 사용되며 중복될 수 없음 (Unique)
    email = Column(String(100), unique=True, nullable=False)

    name = Column(String(50), nullable=True)  # 구글 닉네임 저장용
    # 성별: 'M'(남성) 또는 'F'(여성)만 저장 가능 (Enum 타입)
    gender = Column(Enum("M", "F", name="gender_enum"), nullable=True)

    # 신장(cm): BMI 및 운동 소모 칼로리 계산용
    height = Column(Float, nullable=True)

    # 체중(kg): BMI 및 운동 소모 칼로리 계산용
    weight = Column(Float, nullable=True)

    # 회원가입 일시: 데이터 생성 시 현재 시간 자동 입력
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # 정보 수정 일시: 데이터 수정 시 현재 시간으로 자동 갱신 (onupdate 옵션)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=True,
    )

    # [관계 설정]
    # User(1) : HealthLog(N) -> 한 명의 유저는 여러 개의 운동 기록을 가짐
    health_logs = relationship("HealthLog", back_populates="user")
    # User(1) : GameLog(N) -> 한 명의 유저는 여러 판의 게임 기록을 가짐
    game_logs = relationship("GameLog", back_populates="user")

    # [추가할 컬럼]
    # 1. 소셜 제공자 (kakao, google, naver)
    provider = Column(String(20), nullable=False)

    # 2. 소셜 고유 ID (카카오는 숫자, 구글은 긴 문자열이라 String 추천)
    social_id = Column(String(255), nullable=False)


# ==========================================
# 2. 운동 종목 (Sports)
# - 수행 가능한 운동 종류(스쿼트, 푸쉬업 등)를 관리하는 기준 정보 테이블
# ==========================================
class Sport(Base):
    __tablename__ = "sports"

    # 기본키 (PK)
    sports_id = Column(BigInteger, primary_key=True, index=True, autoincrement=True)

    # 운동 명칭: 예) "Squat", "PushUp", "Plank" 등
    name = Column(String(20), nullable=False)

    # [관계 설정]
    # Sport(1) : HealthLog(N) -> 하나의 운동 종목은 여러 기록에 참조됨
    health_logs = relationship("HealthLog", back_populates="sport")


# ==========================================
# 3. 보스 (Bosses)
# - 게임 내 등장하는 몬스터(보스)의 정보를 담은 메타 데이터 테이블
# ==========================================
class Boss(Base):
    __tablename__ = "bosses"

    # 기본키 (PK)
    boss_id = Column(BigInteger, primary_key=True, index=True, autoincrement=True)

    # 보스 이름: 예) "Fire Dragon", "Golem"
    name = Column(String(50), nullable=False)

    # 최대 체력: 유저가 입혀야 할 총 데미지 양
    max_hp = Column(Integer, nullable=False)

    # 에셋 경로: 유니티(FE)에서 로드할 보스 3D 모델/이미지 파일 경로
    asset_path = Column(String(100), nullable=False)

    # 제한 시간(초): 해당 보스를 잡기 위해 주어진 시간 (Time Attack)
    limit_time = Column(Integer, nullable=False)

    # [관계 설정]
    # Boss(1) : GameLog(N) -> 하나의 보스는 여러 게임 판에 등장함
    game_logs = relationship("GameLog", back_populates="boss")


# ==========================================
# 4. 운동 기록 (Health Logs)
# - 유저가 실제 수행한 운동 데이터(세트, 횟수)와 신체 측정 정보를 저장
# - 게임 결과와도 1:1로 매핑되어 "어떤 운동을 해서 게임을 깼는지" 추적 가능
# ==========================================
class HealthLog(Base):
    __tablename__ = "health_logs"

    # 기본키 (PK)
    body_log_id = Column(BigInteger, primary_key=True, index=True, autoincrement=True)

    # [외래키] 어떤 유저의 기록인지
    user_id = Column(BigInteger, ForeignKey("users.user_id"), nullable=False)
    # [외래키] 어떤 운동을 수행했는지
    sports_id = Column(BigInteger, ForeignKey("sports.sports_id"), nullable=False)

    # 기록 측정 일시
    recorded_at = Column(DateTime(timezone=True), server_default=func.now())

    # 세트 수: ★ DB 컬럼명은 'set'이지만 파이썬 예약어 충돌 방지를 위해 'set_count'로 사용
    set_count = Column("set", Integer, nullable=False)

    # 총 수행 횟수 (Reps): 예) 스쿼트 50회
    count = Column(Integer, nullable=False)

    # 목표 달성률(%): (실제 수행 / 목표) * 100
    plan_achieved = Column(Float, nullable=False, default=0.0)

    # 운동 목표(텍스트): 예) "오늘 하체 조지기"
    exercise_goal = Column(String(255), nullable=True)

    # 목표 운동 시간: 예) 01:30:00 (1시간 30분)
    exercise_goal_time = Column(Time, nullable=True)

    # --- [상세 신체 정보 / 인바디 데이터] ---
    skeletal_muscle = Column(Float, nullable=True)  # 골격근량 (kg)
    body_fat = Column(Float, nullable=True)  # 체지방률 (%)
    inseam = Column(
        Float, nullable=True
    )  # 인심(다리 길이) - 자전거 피팅 등에 활용 가능
    arm_length_u = Column(Float, nullable=True)  # 상박 길이 (어깨~팔꿈치)
    arm_length_l = Column(Float, nullable=True)  # 하박 길이 (팔꿈치~손목)
    has_disease = Column(Boolean, nullable=True)  # 기저 질환 여부 (운동 강도 추천용)

    # [관계 설정]
    user = relationship("User", back_populates="health_logs")
    sport = relationship("Sport", back_populates="health_logs")

    # HealthLog(1) : GameLog(1) -> 이 운동 기록 하나가 게임 한 판의 결과로 이어짐
    game_log = relationship("GameLog", back_populates="health_log", uselist=False)


# ==========================================
# 5. 게임 로그 (Game Logs)
# - 운동을 통해 진행된 '게이미피케이션' 결과 데이터
# - 센서 데이터 통계(정확도, 근전도)와 게임 점수 정보를 포함
# ==========================================
class GameLog(Base):
    __tablename__ = "game_logs"

    log_id = Column(BigInteger, primary_key=True, index=True, autoincrement=True)
    
    # [기존에 해결한 부분]
    user_id = Column(BigInteger, ForeignKey("users.user_id"), nullable=False)
    boss_id = Column(BigInteger, ForeignKey("bosses.boss_id"), nullable=False)
    body_log_id: int = Column(BigInteger, ForeignKey("health_logs.body_log_id"), nullable=True) # type: ignore

    # [★ 여기를 수정하세요 ★] 
    # 빨간 줄이 뜨는 모든 필드에 타입 힌트(: type)와 # type: ignore를 추가합니다.

    # 1. Float 필드 -> : float
    avg_accuracy: float = Column(Float, default=0.0) # type: ignore
    
    # 2. Integer 필드 -> : int
    avg_emg_value: int = Column(Integer, default=0, nullable=False) # type: ignore
    
    # 3. Float 필드 -> : float
    burned_calories: float = Column(Float, default=0.0) # type: ignore
    
    # 4. Nullable Integer -> : Optional[int] 또는 그냥 : int (Pylance 허용범위 내)
    total_damage: int = Column(Integer, nullable=True) # type: ignore
    
    # 5. Boolean 필드 -> : bool
    is_clear: bool = Column(Boolean, default=False) # type: ignore
    
    # 6. Integer 필드 -> : int
    play_time: int = Column(Integer, default=0) # type: ignore
    score: int = Column(Integer, default=0) # type: ignore
    
    played_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="game_logs")
    boss = relationship("Boss", back_populates="game_logs")
    # health_log 관계 정의 시 uselist=False 등으로 1:1 설정 
    health_log = relationship("HealthLog", back_populates="game_log", uselist=False)
