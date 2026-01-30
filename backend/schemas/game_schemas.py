# schemas.py

# Pydantic의 핵심 클래스인 BaseModel을 임포트합니다. 
# 모든 스키마(DTO) 클래스는 이 BaseModel을 상속받아 데이터 검증 기능을 사용합니다.
from pydantic import BaseModel

# 타입 힌팅을 위한 모듈을 임포트합니다.
# Optional: 해당 필드가 필수값이 아님(None 가능)을 명시할 때 사용합니다.
from typing import Optional
from pydantic import ConfigDict 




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
       # ✅ Unity 호환 핵심: log_id 제공
    log_id: int

    # ✅ 기존 호환용(원하면 유지). 필요 없으면 제거 가능
    session_id: Optional[int] = None

    # ✅ MVP 안정화: Optional 처리
    boss_info: Optional[BossInfoDTO] = None
    user_calibration: Optional[UserCalibrationData] = None

    message: str

    model_config = ConfigDict(from_attributes=True)

    class Config:
        from_attributes = True

class GameStatsDTO(BaseModel):
    score: int
    total_damage: int
    avg_accuracy: float
    avg_emg_value: int

# [Sub-Schema] 운동 수행 통계
class ExerciseStatsDTO(BaseModel):
    count: int              # 운동 횟수
    burned_calories: float  # 소모 칼로리

# [Request] 게임 종료 요청
class GameEndReq(BaseModel):
    log_id: int             # 게임 세션 ID (game_log_id)
    user_id: int
    boss_id: int
    sports_id: int          # 수행한 운동 종목
    is_clear: bool
    play_time: int          # 실제 플레이 시간(초)
    
    game_stats: GameStatsDTO
    exercise_stats: ExerciseStatsDTO

# [Response] 게임 종료 응답
class GameEndRes(BaseModel):
    log_id: int                 # ✅ 추가(권장)
    session_id: Optional[int] = None 
    is_clear: bool
    final_score: int
    message: str