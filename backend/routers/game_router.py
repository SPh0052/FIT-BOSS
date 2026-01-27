from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from database import get_db
from schemas import GameStartReq, GameStartRes
from services.game_service import game_service

router = APIRouter(
    prefix="/game",
    tags=["Game Session"]
)

@router.post("/start", response_model=GameStartRes, status_code=status.HTTP_201_CREATED)
def start_game_session(
    req: GameStartReq,
    db: Session = Depends(get_db)
):
    """
    게임 시작 (세션 생성) API
    - 유니티에서 보스 레이드 진입 시 호출
    - 게임 로그 ID(Session ID) 발급 및 보스/유저 정보 반환
    """
    return game_service.start_game(db, req)