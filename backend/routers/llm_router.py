from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from db.database import get_db
from schemas.llm_schemas import (
    RecommendationReq,
    RoutineRecommendationRes,
    QuickRecommendationRes
)
from services.recommendation_service import RecommendationService

router = APIRouter(
    prefix="/api/v1/llm",
    tags=["LLM - AI 운동 추천"]
)


@router.post("/recommend", response_model=RoutineRecommendationRes)
async def recommend_routine(
    req: RecommendationReq,
    db: Session = Depends(get_db)
):
    """
    AI 맞춤 운동 루틴 추천 (Gemini LLM 기반)

    사용자의 신체정보, 운동기록을 종합하여
    Gemini AI가 맞춤 운동 루틴을 추천합니다.

    - **user_id**: 사용자 ID
    - **goal**: 운동 목표 (선택, 예: "하체 강화", "체지방 감량")
    """
    try:
        service = RecommendationService(db)
        result = await service.recommend_routine(req)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"추천 생성 실패: {str(e)}")


@router.get("/recommend/{user_id}", response_model=RoutineRecommendationRes)
async def recommend_routine_get(
    user_id: int,
    goal: str = None,
    db: Session = Depends(get_db)
):
    """
    AI 맞춤 운동 루틴 추천 (GET 방식)

    - **user_id**: 사용자 ID
    - **goal**: 운동 목표 (선택)
    """
    try:
        req = RecommendationReq(user_id=user_id, goal=goal)
        service = RecommendationService(db)
        result = await service.recommend_routine(req)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"추천 생성 실패: {str(e)}")


@router.get("/quick/{user_id}", response_model=QuickRecommendationRes)
async def quick_recommendation(
    user_id: int,
    db: Session = Depends(get_db)
):
    """
    빠른 운동 추천 (LLM 호출 없이 규칙 기반)

    최근 운동 기록을 분석하여 부족한 부위를 즉시 추천합니다.
    LLM 호출이 없어 응답이 빠릅니다.

    - **user_id**: 사용자 ID
    """
    try:
        service = RecommendationService(db)
        result = service.get_quick_recommendation(user_id)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"추천 조회 실패: {str(e)}")
