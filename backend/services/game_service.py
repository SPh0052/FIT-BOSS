from sqlalchemy.orm import Session
from fastapi import HTTPException

# [필수] Repository 인스턴스 가져오기
from db.game_repository import game_repo

# [필수] 스키마 가져오기
from schemas.game_schemas import GameEndReq

# db/game_service.py


class GameService:

    # ---------------------------------------------------------
    # 1. 게임 시작 (순서 수정됨)
    # ---------------------------------------------------------
    def start_game(self, db: Session, req):
        # 1. 유저 존재 확인
        user = game_repo.get_user_by_id(db, req.user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        # 2. 보스 존재 확인
        boss = game_repo.get_boss_by_id(db, req.boss_id)
        if not boss:
            raise HTTPException(status_code=404, detail="Boss not found")

        # 3. 로그 생성 (여기선 flush만 됨)
        game_log = game_repo.create_game_log(db, req.user_id, req.boss_id)

        # 4. [추가] 여기서 최종 저장!
        try:
            db.commit()
        except Exception as e:
            db.rollback()
            raise HTTPException(status_code=500, detail="Database error")

        return {
            "message": "Game session started successfully",
            "log_id": game_log.log_id,
            "session_id": game_log.log_id,
        }

    # ---------------------------------------------------------
    # 2. 게임 종료 (ResponseValidationError 해결)
    # ---------------------------------------------------------
    def end_game(self, db: Session, req: GameEndReq, lang: str = "ko"):

        # 1. 게임 로그 조회 (log_id 또는 session_id 사용)
        game_log = game_repo.get_game_log_by_id(db, req.log_id)
        if not game_log:
            raise HTTPException(status_code=404, detail="Game log not found")

        # 2. 중복 종료 방지
        if game_log.health_log_id is not None:
            raise HTTPException(status_code=400, detail="Game already ended")

        # 3. 운동 기록(health_log) 생성
        # exercise_stats 주머니 안의 count를 사용합니다.
        new_health_log = game_repo.create_health_log(
            db,
            user_id=req.user_id,
            sports_id=req.sports_id,
            count=req.exercise_stats.count,
        )
        db.flush()  # 여기서 health_log_id 생성됨

        # 4. game_logs 데이터 업데이트 (FK 포함)
        game_log.health_log_id = new_health_log.health_log_id  # 이제 NULL이 아닙니다!
        game_log.is_clear = req.is_clear
        game_log.play_time = req.play_time

        # 5. 계층형 데이터(game_stats)에서 점수와 능력치 추출
        game_log.score = req.game_stats.score
        game_log.total_damage = req.game_stats.total_damage
        game_log.avg_accuracy = req.game_stats.avg_accuracy
        game_log.avg_emg_value = req.game_stats.avg_emg_value
        game_log.burned_calories = req.exercise_stats.burned_calories

        # 6. 최종 저장
        db.commit()
        db.refresh(game_log)

        return {
            "log_id": game_log.log_id,
            # "session_id": game_log.log_id,
            "is_clear": game_log.is_clear,
            "final_score": game_log.score,
            "message": "Game ended successfully",
        }


# [필수] 인스턴스 생성
game_service = GameService()
