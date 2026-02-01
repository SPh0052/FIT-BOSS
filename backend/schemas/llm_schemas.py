from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


# ==========================================
# 루틴 추천 관련 스키마
# ==========================================
class RecommendationReq(BaseModel):
    """루틴 추천 요청"""
    user_id: int
    goal: Optional[str] = Field(
        default=None,
        description="운동 목표",
        example="하체 강화"
    )


class ExerciseRecommendation(BaseModel):
    """운동 추천 항목"""
    exercise_name: str
    target_muscle: str
    sets: int
    reps: int
    reason: str


class RoutineRecommendationRes(BaseModel):
    """루틴 추천 응답"""
    user_id: int
    recommended_exercises: List[ExerciseRecommendation]
    focus_area: str
    reasoning: str
    next_workout_suggestion: str
    generated_at: datetime


# ==========================================
# 빠른 추천 (규칙 기반) 스키마
# ==========================================
class QuickRecommendationRes(BaseModel):
    """빠른 추천 응답 (LLM 호출 없음)"""
    user_id: int
    recommended_focus: str
    reason: str
    weak_muscles: List[str]
    body_part_stats: dict
    suggestion: str


# ==========================================
# 운동 분석 관련 스키마
# ==========================================
class WorkoutAnalysisReq(BaseModel):
    """운동 분석 요청"""
    user_id: int
    days: int = Field(default=7, description="분석 기간 (일)")


class MuscleAnalysis(BaseModel):
    """근육별 분석 결과"""
    muscle_name: str
    avg_activity: float
    trend: str  # "improving", "stable", "declining"
    recommendation: str


class WorkoutAnalysisRes(BaseModel):
    """운동 분석 응답"""
    user_id: int
    analysis_period: str
    total_workouts: int
    total_calories: float
    muscle_analysis: List[MuscleAnalysis]
    strengths: List[str]
    weaknesses: List[str]
    overall_assessment: str
    generated_at: datetime
