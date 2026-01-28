from sqlalchemy.orm import Session
from schemas.game_schemas import GameEndReq
from db.models import Boss, HealthLog
from db.models import GameLog
from db.models import User  

class GameRepository:
    # 보스 ID로 보스 정보 조회
    def get_boss_by_id(self, db: Session, boss_id: int) -> Boss:
        return db.query(Boss).filter(Boss.boss_id == boss_id).first()

    # 유저 ID로 유저 정보 조회 (신체 데이터 포함)
    def get_user_by_id(self, db: Session, user_id: int) -> User:
        return db.query(User).filter(User.user_id == user_id).first()

    # 게임 세션(로그) 생성
    def create_game_log(self, db: Session, user_id: int, boss_id: int) -> GameLog:
        new_log = GameLog(
            user_id=user_id,
            boss_id=boss_id,
            body_log_id=None,  # 시작 시점엔 없음
            is_clear=False,
            play_time=0,
            score=0,
            total_damage=0
        )
        db.add(new_log)
        db.commit()
        db.refresh(new_log)
        return new_log
    # [추가] 로그 ID로 게임 세션 조회
    def get_game_log_by_id(self, db: Session, log_id: int) -> GameLog:
        return db.query(GameLog).filter(GameLog.log_id == log_id).first()

    # [추가] 운동 기록(HealthLog) 생성
    def create_health_log(self, db: Session, user_id: int, sports_id: int, count: int) -> HealthLog:
        # User의 최신 신체 정보를 가져와서 넣는 로직이 있다면 여기서 조회 후 삽입
        new_health = HealthLog(
            user_id=user_id,
            sports_id=sports_id,
            count=count,
            set_count=1, # 기본 1세트
            # skeletal_muscle, body_fat 등은 user 테이블에서 가져오거나 NULL
        )
        db.add(new_health)
        db.commit()
        db.refresh(new_health)
        return new_health

    # [추가] 게임 기록 업데이트 (결과 저장)
    def update_game_result(self, db: Session, game_log: GameLog, body_log_id: int, req_data: GameEndReq) -> GameLog:
        """
        게임 결과 업데이트
        - body_log_id: int 타입을 명시하여 타입 안정성 확보
        """
        
        # [설명] SQLAlchemy에서 Column으로 정의된 필드는 
        # 인스턴스화 되었을 때 해당 파이썬 타입(int 등)으로 동작합니다.
        # 따라서 명시적으로 body_log_id가 int임을 선언하면 type: ignore 없이도 안전합니다.
        
        # 만약 런타임 검증까지 원하신다면 아래 assert를 사용할 수 있습니다.
        assert isinstance(body_log_id, int), "body_log_id must be an integer"

        game_log.body_log_id = body_log_id 
        
        game_log.is_clear = req_data.is_clear
        game_log.play_time = req_data.play_time
        game_log.score = req_data.game_stats.score
        game_log.total_damage = req_data.game_stats.total_damage
        game_log.avg_accuracy = req_data.game_stats.avg_accuracy
        game_log.avg_emg_value = req_data.game_stats.avg_emg_value
        game_log.burned_calories = req_data.exercise_stats.burned_calories
        
        db.commit()
        db.refresh(game_log)
        return game_log
# 싱글톤 인스턴스 생성
game_repo = GameRepository()