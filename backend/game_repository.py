from sqlalchemy.orm import Session
from models import Boss
from models import GameLog
from models import User  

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

# 싱글톤 인스턴스 생성
game_repo = GameRepository()