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
        
        # 1. 게임 로그 조회
        game_log = game_repo.get_game_log_by_id(db, req.log_id)
        if not game_log:
            raise HTTPException(status_code=404, detail="Game log not found")

        # 2. 중복 종료 방지
        if game_log.health_log_id is not None:
            raise HTTPException(status_code=400, detail="Game already ended")

        # 3. 보스 정보 조회
        boss = game_repo.get_boss_by_id(db, game_log.boss_id)
        if not boss:
            raise HTTPException(status_code=404, detail="Boss info not found")
        
        target_sports_id = boss.sports_id

        # 4. 운동 기록 생성
        count_val = getattr(req, "total_count", 0)
        
        new_health_log = game_repo.create_health_log(
            db, 
            user_id=game_log.user_id, 
            sports_id=target_sports_id, 
            count=count_val
        )
        
        # 5. 게임 로그 업데이트
        updated_log = game_repo.update_game_result(
            db, 
            game_log=game_log, 
            health_log_id=new_health_log.health_log_id, 
            req_data=req
        )
        
        # -----------------------------------------------------------
        # [수정 핵심] 라우터 스키마가 원하는 키 이름으로 매핑해서 리턴
        # -----------------------------------------------------------
        return {
            "message": "Game ended successfully",
            
            # [Fix 1] 'session_id'가 누락되었으므로 추가
            "session_id": updated_log.log_id,
            
            # [Fix 2] 스키마는 'final_score'를 원하는데 'score'로 보내서 에러남 -> 이름 변경
            "final_score": updated_log.score,  
            
            "is_clear": updated_log.is_clear
        }

# [필수] 인스턴스 생성
game_service = GameService()