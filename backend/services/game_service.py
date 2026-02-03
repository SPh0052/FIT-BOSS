from sqlalchemy.orm import Session
from fastapi import HTTPException
from db.game_repository import game_repo
from schemas.game_schemas import GameEndReq

class GameService:
    # ---------------------------------------------------------
    # 1. 게임 시작
    # ---------------------------------------------------------
    def start_game(self, db: Session, req):
        # 유저/보스 조회
        user = game_repo.get_user_by_id(db, req.user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        boss = game_repo.get_boss_by_id(db, req.boss_id)
        if not boss:
            raise HTTPException(status_code=404, detail="Boss not found")

        # 게임 로그 생성 (Flush)
        game_log = game_repo.create_game_log(db, req.user_id, req.boss_id)

        try:
            db.commit() # 확정 저장 (log_id 생성)
        except Exception as e:
            db.rollback()
            raise HTTPException(status_code=500, detail="Database error")

        return {
            "log_id": game_log.log_id,
            "session_id": game_log.log_id,
            "message": "Game session started successfully",
            # 유니티가 당장은 안 쓰더라도 추후 확장성을 위해 데이터 넣어줌
            "boss_info": {
                "boss_id": boss.boss_id,
                "name": boss.name,
                "max_hp": boss.max_hp,
                "limit_time": boss.limit_time,
                "asset_path": boss.asset_path
            }
        }

    # ---------------------------------------------------------
    # 2. 게임 종료
    # ---------------------------------------------------------
    def end_game(self, db: Session, req: GameEndReq, lang: str = "ko"):
        # 1. 게임 로그 조회
        game_log = game_repo.get_game_log_by_id(db, req.log_id)
        if not game_log:
            raise HTTPException(status_code=404, detail=f"Game log {req.log_id} not found")

        # 2. 이미 종료된 게임인지 체크
        if game_log.health_log_id is not None:
             # 유니티가 재전송할 경우를 대비해 에러 대신 성공 메시지 반환도 고려 가능하나,
             # 현재는 엄격하게 처리함
            raise HTTPException(status_code=400, detail="Game already ended")

        # 3. 운동 기록(HealthLog) 생성
        # 유니티가 보낸 sports_id와 exercise_stats.count를 사용
        new_health_log = game_repo.create_health_log(
            db,
            user_id=req.user_id,
            sports_id=req.sports_id,
            count=req.exercise_stats.count,
        )
        db.flush() # ID 발급

        # 4. 게임 로그 업데이트
        # 유니티에서 넘어온 game_stats 데이터 매핑
        game_log.health_log_id = new_health_log.health_log_id
        game_log.is_clear = req.is_clear
        game_log.play_time = req.play_time
        
        game_log.score = req.game_stats.score
        game_log.total_damage = req.game_stats.total_damage
        game_log.avg_accuracy = req.game_stats.avg_accuracy
        game_log.avg_emg_value = req.game_stats.avg_emg_value
        
        game_log.burned_calories = req.exercise_stats.burned_calories

        # 5. 최종 저장
        db.commit()
        db.refresh(game_log)

        return {
            "log_id": game_log.log_id,
            "is_clear": game_log.is_clear,
            "final_score": game_log.score,
            "message": "Game ended successfully"
        }

game_service = GameService()