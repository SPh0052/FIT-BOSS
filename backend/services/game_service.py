from game_repository import game_repo
from schemas import GameStartReq, GameStartRes, BossInfoDTO, UserCalibrationData
from sqlalchemy.orm import Session
from fastapi import HTTPException


# [메시지 관리 예시] 추후 i18n이나 DB로 분리 가능
GAME_MESSAGES = {
    "START_SUCCESS": "Game session started successfully",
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


game_service = GameService()
