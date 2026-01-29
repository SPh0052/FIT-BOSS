from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional

# [필수] 프로젝트 구조에 맞는 의존성 가져오기
from db.database import get_db          # DB 세션 의존성 (경로 확인 필요)
from dependencies import get_current_user  # 현재 로그인 유저 가져오기 (경로 확인 필요)
from models import User           # User 모델

# [우리가 만든 것들]
from schemas.rank_schemas import RankResponse
from services.rank_service import rank_service

router = APIRouter()

@router.get("/weekly", response_model=RankResponse)
def get_weekly_ranking(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    주간 랭킹 조회 API
    - 이번 주(월~일) 데이터 기준
    - 1~100위 리더보드 + 내 랭킹 정보 반환
    """
    # 서비스 로직 호출 (로그인한 유저의 ID를 넘겨서 '내 등수'도 계산)
    return rank_service.get_weekly_ranking(db, current_user.user_id)