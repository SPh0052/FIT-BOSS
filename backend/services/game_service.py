from sqlalchemy.orm import Session
from fastapi import HTTPException

# [필수] Repository 인스턴스 가져오기
from db.game_repository import game_repo
# [필수] 스키마 가져오기
from schemas.game_schemas import GameEndReq

class GameService:
    
    # ---------------------------------------------------------
    # 1. 게임 시작
    # ---------------------------------------------------------
    def start_game(self, db: Session, req):
        game_log = game_repo.create_game_log(db, req.user_id, req.boss_id)
        
        boss = game_repo.get_boss_by_id(db, req.boss_id)
        if not boss:
            raise HTTPException(status_code=404, detail="Boss not found")
            
        user = game_repo.get_user_by_id(db, req.user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        return {
            "message": "Game session started successfully",
            "session_id": game_log.log_id,
            "boss_info": boss,
            "user_calibration": user
        }

    # ---------------------------------------------------------
    # 2. 게임 종료 (ResponseValidationError 해결)
    # ---------------------------------------------------------
    def end_game(self, db: Session, req: GameEndReq, lang: str = "ko"):
        # [디버깅] 수신된 원본 데이터를 사전 형태로 출력하여 눈으로 확인
        raw_data = req.dict()
        print(f"\n[DEBUG] 수신된 전체 데이터: {raw_data}\n")

        # 1. 게임 로그 조회 (session_id 사용)
        game_log = game_repo.get_game_log_by_id(db, req.session_id)
        if not game_log:
            raise HTTPException(status_code=404, detail="Game log not found")

        # 2. 중복 종료 방지
        if game_log.health_log_id is not None:
            raise HTTPException(status_code=400, detail="Game already ended")

        # 3. 보스 정보 조회
        boss = game_repo.get_boss_by_id(db, game_log.boss_id)
        target_sports_id = boss.sports_id if boss else 1

        # 4. 운동 기록 생성 및 ID 확보
        # getattr 대신 직접 접근하거나 .dict().get() 방식을 사용하여 확실히 값을 가져옵니다.
        stats_exercise = raw_data.get("exercise_stats", {})
        count_val = stats_exercise.get("total_count", 0)
        
        new_health_log = game_repo.create_health_log(
            db, 
            user_id=game_log.user_id, 
            sports_id=target_sports_id, 
            count=count_val
        )
        db.flush() # health_log_id를 생성하기 위해 실행

        # 5. 게임 로그 데이터 업데이트 (핵심: 계층 구조 접근)
        stats_game = raw_data.get("game_stats", {})
        
        # 실제 DB 객체 필드에 값 할당
        game_log.score = stats_game.get("score", 0) 
        game_log.is_clear = stats_game.get("is_clear", False)
        game_log.play_time = stats_game.get("play_time", 0)
        game_log.total_damage = stats_game.get("total_damage", 0)
        game_log.health_log_id = new_health_log.health_log_id 

        # [중요] 변경된 사항을 세션에 명시적으로 알림
        db.add(game_log) 

        # 6. 최종 저장
        try:
            db.commit()
            db.refresh(game_log)
            print(f"[DEBUG] DB 저장 완료! 최종 점수: {game_log.score}")
        except Exception as e:
            db.rollback()
            print(f"[ERROR] DB 저장 중 오류 발생: {e}")
            raise HTTPException(status_code=500, detail="Database update failed")

        return {
            "message": "Game ended successfully",
            "session_id": game_log.log_id,
            "final_score": game_log.score,
            "is_clear": game_log.is_clear
        }
# [필수] 인스턴스 생성
game_service = GameService()