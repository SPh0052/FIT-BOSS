# schemas.py

# Pydantic의 핵심 클래스인 BaseModel을 임포트합니다. 
# 모든 스키마(DTO) 클래스는 이 BaseModel을 상속받아 데이터 검증 기능을 사용합니다.
from pydantic import BaseModel

# 타입 힌팅을 위한 모듈을 임포트합니다.
# Literal: 변수가 가질 수 있는 특정 값들을 제한할 때 사용합니다. (예: 성별은 'M' 또는 'F'만 가능)
# Optional: 해당 필드가 필수값이 아님(None 가능)을 명시할 때 사용합니다.
from typing import Literal, Optional

# 날짜와 시간 데이터를 다루기 위한 표준 라이브러리입니다.
# time: 시간 정보 (예: 01:30:00)
# datetime: 날짜와 시간 정보 (예: 2026-01-26 14:00:00)
from datetime import time, datetime


# ==========================================
# 1. 인증 (Authentication) 관련 스키마
# ==========================================

# [Input] 프론트엔드가 구글 로그인 완료 후 백엔드로 보낼 데이터 모델
class GoogleLoginRequest(BaseModel):
    # 구글 인증 서버로부터 받은 '인가 코드(Authorization Code)'입니다.
    # 백엔드는 이 코드를 사용해 구글로부터 실제 액세스 토큰과 유저 정보를 요청합니다.
    code: str


# [Output] 백엔드가 처리 후 프론트엔드에게 응답할 토큰 데이터 모델
class TokenResponse(BaseModel):
    # API 요청 시 헤더에 담아 보낼 JWT(JSON Web Token) 액세스 토큰입니다.
    access_token: str
    
    # 액세스 토큰 만료 시 재발급을 받기 위한 리프레시 토큰입니다.
    refresh_token: str
    
    # 토큰의 타입을 명시합니다. OAuth2 표준에 따라 기본값은 "bearer"로 고정합니다.
    token_type: str = "bearer"
    
    # 프론트엔드 상단에 표시할 사용자 이름(닉네임)입니다.
    user_name: str
    
    # 추가 정보 입력(온보딩) 필요 여부입니다.
    # True일 경우 프론트엔드는 사용자를 정보 입력 페이지로 이동시켜야 합니다.
    needs_profile_setup: bool


# ==========================================
# 2. 사용자 정보 및 신체 기록 관련 스키마
# ==========================================

# [Input] 회원가입 직후 초기 필수 정보를 입력받을 때 사용하는 모델
class UserProfileUpdate(BaseModel):
    # 성별 정보입니다. "M"(남성) 또는 "F"(여성) 값만 허용하도록 제한합니다.
    gender: Literal["M", "F"]
    
    # 사용자의 키(cm) 정보입니다. (실수형)
    height: float
    
    # 사용자의 몸무게(kg) 정보입니다. (실수형)
    weight: float





# [요청] 신체 정보 수정 시 받을 데이터
class ProfileUpdateReq(BaseModel):
    # --- 1. User 테이블 업데이트용 ---
    # 키와 몸무게는 User 테이블에 있으므로 여기서 받아서 User를 업데이트합니다.
    height: Optional[float] = None
    weight: Optional[float] = None

    # --- 2. HealthLog 테이블 INSERT용 (AI 보정용) ---
    # 사용자가 입력하지 않은 값은 이전 기록을 계승하거나 Null로 처리합니다.
    skeletal_muscle: Optional[float] = None
    body_fat: Optional[float] = None
    inseam: Optional[float] = None
    arm_length_u: Optional[float] = None
    arm_length_l: Optional[float] = None
    
    # --- 3. 목표 및 질환 ---
    exercise_goal: Optional[str] = None
    exercise_goal_time: Optional[time] = None # "01:30:00" 형태
    has_disease: Optional[bool] = None

# [응답] 마이페이지 진입 시 보여줄 데이터
class ProfileRes(ProfileUpdateReq):
    user_id: int
    user_name: str # User 테이블의 이름
    email: str     # User 테이블의 이메일
    
    # 최근 측정일 (HealthLog 기준)
    recorded_at: Optional[datetime] = None

    class Config:
        from_attributes = True # ORM 객체를 Pydantic으로 변환 허용

# schemas.py 에 추가

from pydantic import BaseModel, Field
from typing import Optional

class SensorDataReq(BaseModel):
    """
    하드웨어(ESP32/Unity)로부터 수신되는 센서 데이터 스키마
    """
    ts: int = Field(..., description="타임스탬프", examples=[11670])
    emg: int = Field(..., description="근전도 센서값 (0~4095)", ge=0, le=4095)
    
    # [확장성] 나중에 IMU나 Vision 데이터가 들어올 것을 대비해 Optional로 선언
    imu: Optional[dict] = Field(None, description="IMU 센서 데이터 (가속도/자이로)")
    vision: Optional[dict] = Field(None, description="비전 AI 좌표 데이터")

class SensorDataRes(BaseModel):
    """
    분석 후 클라이언트(게임/프론트)에게 돌려줄 응답 스키마
    """
    status: str
    message: str
    processed_emg: int # 필터링되거나 가공된 EMG 값
    is_activated: bool # 근육 활성화 여부 (임계값 넘었는지)

# [Request] 게임 시작 요청
class GameStartReq(BaseModel):
    user_id: int
    boss_id: int
    sports_id: int  # 이번 판에 수행할 운동 종목 (스쿼트 등)

# [Sub-Schema] 유저 신체 보정 데이터 (AI 전송용)
class UserCalibrationData(BaseModel):
    height: Optional[float] = None
    weight: Optional[float] = None
    inseam: Optional[float] = None
    arm_length_u: Optional[float] = None
    arm_length_l: Optional[float] = None

# [Sub-Schema] 보스 정보
class BossInfoDTO(BaseModel):
    boss_id: int
    name: str
    max_hp: int
    limit_time: int
    asset_path: str

# [Response] 게임 시작 응답
class GameStartRes(BaseModel):
    session_id: int          # 생성된 game_log_id
    boss_info: BossInfoDTO
    user_calibration: UserCalibrationData
    message: str = "Game session started successfully"

    class Config:
        from_attributes = True