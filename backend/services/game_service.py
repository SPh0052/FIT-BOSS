from db.game_repository import game_repo
from schemas.game_schemas import GameEndReq, GameEndRes, GameStartReq, GameStartRes, BossInfoDTO, UserCalibrationData
from sqlalchemy.orm import Session
from fastapi import HTTPException


# [메시지 관리 예시] 추후 i18n이나 DB로 분리 가능
GAME_MESSAGES = {
    "START_SUCCESS": "Game session started successfully",
    "GAME_END_SUCCESS": "Game session ended successfully",
    "USER_NOT_FOUND": "User not found",
    "BOSS_NOT_FOUND": "Boss not found",
}


class GameService:
    def start_game(self, db: Session, req: GameStartReq) -> GameStartRes:
        # 1. 유저 존재 확인
        user = game_repo.get_user_by_id(db, req.user_id)
        if not user:
            raise HTTPException(status_code=404, detail=GAME_MESSAGES["USER_NOT_FOUND"])

        # 2. 보스 존재 확인
        boss = game_repo.get_boss_by_id(db, req.boss_id)
        if not boss:
            raise HTTPException(status_code=404, detail=GAME_MESSAGES["BOSS_NOT_FOUND"])

        # 3. 게임 로그(세션) 생성
        game_log = game_repo.create_game_log(db, req.user_id, req.boss_id)

        # 4. 응답 데이터 구성
        boss_dto = BossInfoDTO(
            boss_id=boss.boss_id,  # type: ignore
            name=boss.name,  # type: ignore
            max_hp=boss.max_hp,  # type: ignore
            limit_time=boss.limit_time,  # type: ignore
            asset_path=boss.asset_path,  # type: ignore
        )

        # [수정됨] 데이터가 없을 경우 0.0 대신 None 반환
        user_calib = UserCalibrationData(
            height=getattr(user, "height", None),
            weight=getattr(user, "weight", None),
            inseam=getattr(user, "inseam", None),
            arm_length_u=getattr(user, "arm_length_u", None),
            arm_length_l=getattr(user, "arm_length_l", None),
        )

        return GameStartRes(
            session_id=game_log.log_id, # type: ignore
            boss_info=boss_dto,
            user_calibration=user_calib,
            message=GAME_MESSAGES["START_SUCCESS"],  # 메시지 주입
        )
    def end_game(self, db: Session, req: GameEndReq, lang: str = "ko") -> GameEndRes:
        """
        [게임 종료 로직]
        1. 세션(GameLog) 존재 확인
        2. HealthLog(운동 기록) 생성
        3. GameLog(게임 기록) 업데이트 및 HealthLog 연결
        """
        
        # 1. 게임 세션 조회
        game_log = game_repo.get_game_log_by_id(db, req.session_id)
        if not game_log:
            # "유효하지 않은 게임 세션입니다."
            raise HTTPException(status_code=404, detail="Game session not found")

        # (선택사항) 이미 종료된 게임인지 체크
        if game_log.body_log_id is not None:
             raise HTTPException(status_code=400, detail="This game session is already finished")

        # 2. HealthLog 생성 (운동 기록 저장)
        health_log = game_repo.create_health_log(
            db, 
            user_id=req.user_id, 
            sports_id=req.sports_id, 
            count=req.exercise_stats.count
        )

        # 3. GameLog 업데이트 (결과 저장 + FK 연결)
        updated_log = game_repo.update_game_result(
            db, 
            game_log=game_log, 
            body_log_id=health_log.body_log_id, # 생성된 ID 연결 # type: ignore
            req_data=req
        )

        # 4. 응답 반환
        return GameEndRes(
            session_id=updated_log.log_id, # type: ignore
            is_clear=updated_log.is_clear, # type: ignore
            final_score=updated_log.score, # type: ignore
            message=GAME_MESSAGES["GAME_END_SUCCESS"] # "게임 결과가 저장되었습니다."
        )

game_service = GameService()
