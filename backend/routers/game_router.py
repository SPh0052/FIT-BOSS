from typing import Optional
from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session
from db.database import get_db
from schemas.game_schemas import GameEndReq, GameEndRes, GameStartReq, GameStartRes
from services.game_service import game_service

router = APIRouter(
    prefix="/api/v1/game",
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


@router.post("/end", response_model=GameEndRes)
def end_game_session(
    req: GameEndReq,
    db: Session = Depends(get_db),
    accept_language: Optional[str] = Header(default="ko", alias="Accept-Language")
):
    """
    게임 종료 API
    - 게임 결과(점수, 데미지)와 운동 기록(횟수, 칼로리)을 저장합니다.
    """
    lang_code = accept_language.split("-")[0] if accept_language else "ko"
    return game_service.end_game(db, req, lang=lang_code)