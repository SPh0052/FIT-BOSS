from sqlalchemy.orm import Session
from fastapi import HTTPException

from  game_repository import game_repo
from schemas import GameStartReq, GameStartRes, BossInfoDTO, UserCalibrationData

class GameService:
    def start_game(self, db: Session, req: GameStartReq) -> GameStartRes:
        # 1. 유저 존재 확인
        user = game_repo.get_user_by_id(db, req.user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        # 2. 보스 존재 확인
        boss = game_repo.get_boss_by_id(db, req.boss_id)
        if not boss:
            raise HTTPException(status_code=404, detail="Boss not found")

        # 3. 게임 로그(세션) 생성
        game_log = game_repo.create_game_log(db, req.user_id, req.boss_id)

        # 4. 응답 데이터 구성
        # 4-1. 보스 정보 매핑
        boss_dto = BossInfoDTO(
            boss_id=boss.boss_id, #type: ignore
            name=boss.name, #type: ignore
            max_hp=boss.max_hp, # type: ignore 
            limit_time=boss.limit_time,# type: ignore
            asset_path=boss.asset_path # type: ignore
        )

        # 4-2. 유저 신체 데이터 매핑 (User 모델에 해당 필드가 있다고 가정)
        # 만약 User 모델에 inseam 등이 없다면 0.0으로 처리하거나 health_logs에서 가져와야 함
        user_calib = UserCalibrationData(
            height=getattr(user, "height", None),
            weight=getattr(user, "weight", None),
            inseam=getattr(user, "inseam", 0.0),
            arm_length_u=getattr(user, "arm_length_u", 0.0),
            arm_length_l=getattr(user, "arm_length_l", 0.0)
        )

        return GameStartRes(
            session_id=game_log.log_id,# type: ignore
            boss_info=boss_dto,
            user_calibration=user_calib
        )

# 싱글톤 인스턴스
game_service = GameService()