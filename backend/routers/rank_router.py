from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional

# [필수] 프로젝트 구조에 맞는 의존성 가져오기
from db.database import get_db          # DB 세션 의존성 (경로 확인 필요)
from dependencies import get_current_user  # 현재 로그인 유저 가져오기 (경로 확인 필요)
from db.models import GameLog, User           # User 모델

# [우리가 만든 것들]
from schemas.rank_schemas import RankResponse
from services.rank_service import rank_service

router = APIRouter(prefix="/api/v1/game")

@router.get("/weekly", response_model=RankResponse)
def get_weekly_ranking(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    # 주간 랭킹 조회 API
    - 이번 주(월~일) 데이터 기준
    - 1~100위 리더보드 + 내 랭킹 정보 반환
    """
    # 서비스 로직 호출 (로그인한 유저의 ID를 넘겨서 '내 등수'도 계산)
    return rank_service.get_weekly_ranking(db, current_user.user_id)

@router.post("/reset-weekly")
def reset_weekly_ranking(
    db: Session = Depends(get_db),
    # 관리자 권한 체크가 있으면 좋지만, 지금은 테스트니 생략
):
    """
    [테스트용] 모든 게임 로그의 점수를 0으로 초기화합니다.
    주의: 실제 운영 시에는 '이번 주' 데이터만 필터링하거나, 
    기존 기록을 History 테이블로 옮기고 0으로 만드는 방식을 권장합니다.
    """
    try:
        # game_logs 테이블의 모든 score를 0으로, is_clear를 False로 업데이트
        db.query(GameLog).update({
            GameLog.score: 0,
            GameLog.is_clear: False  # 랭킹 집계에서 제외되도록(쿼리에 따라 다름)
        })
        db.commit()
        return {"status": "success", "message": "모든 랭킹 점수가 초기화되었습니다."}
        
    except Exception as e:
        db.rollback()
        return {"status": "error", "message": str(e)}