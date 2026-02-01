import httpx
from typing import Optional, Dict, Any
from db.config import settings


class GeminiConfig:
    """GMS Gemini API 설정"""
    BASE_URL = "https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com/v1beta"
    MODEL = "gemini-2.5-pro"
    API_KEY = settings.GMS_KEY or ""

    GENERATION_CONFIG = {
        "temperature": 0.7,
        "topP": 0.9,
        "topK": 40,
        "maxOutputTokens": 2048,
    }

    @classmethod
    def get_endpoint(cls) -> str:
        return f"{cls.BASE_URL}/models/{cls.MODEL}:generateContent"

    @classmethod
    def get_headers(cls) -> dict:
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": cls.API_KEY,
        }


# 운동 종목별 타겟 근육 매핑
SPORT_ID_MUSCLE_MAPPING = {
    1: ["r_ham", "l_ham"],       # 스쿼트
    2: ["r_quad", "l_quad"],     # 사이드런지
    3: ["r_bicep", "l_bicep"],   # 덤벨컬
}

MUSCLE_NAME_KR = {
    "r_ham": "우측 햄스트링",
    "l_ham": "좌측 햄스트링",
    "r_quad": "우측 대퇴사두근",
    "l_quad": "좌측 대퇴사두근",
    "r_bicep": "우측 이두박근",
    "l_bicep": "좌측 이두박근",
    "hamstring": "햄스트링",
    "quadriceps": "대퇴사두근",
    "bicep": "이두박근",
}


class GeminiService:
    """GMS Gemini API 서비스"""

    def __init__(self):
        self.endpoint = GeminiConfig.get_endpoint()
        self.headers = GeminiConfig.get_headers()
        self.generation_config = GeminiConfig.GENERATION_CONFIG

    async def generate(self, prompt: str) -> Optional[str]:
        """Gemini API를 통해 텍스트 생성"""
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": self.generation_config
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.endpoint,
                    headers=self.headers,
                    json=payload
                )
                response.raise_for_status()
                result = response.json()

                if "candidates" in result and len(result["candidates"]) > 0:
                    candidate = result["candidates"][0]
                    if "content" in candidate and "parts" in candidate["content"]:
                        parts = candidate["content"]["parts"]
                        if len(parts) > 0 and "text" in parts[0]:
                            return parts[0]["text"]
                return None

        except httpx.HTTPStatusError as e:
            print(f"[GeminiService] HTTP 에러: {e.response.status_code}")
            return None
        except Exception as e:
            print(f"[GeminiService] 요청 실패: {str(e)}")
            return None

    async def recommend_routine(self, user_data: Dict[str, Any]) -> Optional[str]:
        """루틴 추천 프롬프트 생성 및 호출"""
        prompt = self._build_recommendation_prompt(user_data)
        return await self.generate(prompt)

    def _build_recommendation_prompt(self, user_data: Dict[str, Any]) -> str:
        """루틴 추천 프롬프트 생성"""
        goal = user_data.get('goal', '전체적인 체력 향상')

        return f"""당신은 전문 피트니스 트레이너입니다. 다음 사용자에게 맞춤 운동 루틴을 추천해주세요.

## 사용자 신체 정보
- 키: {user_data.get('height', '정보없음')} cm
- 체중: {user_data.get('weight', '정보없음')} kg
- 성별: {user_data.get('gender', '정보없음')}
- 골격근량: {user_data.get('skeletal_muscle', '정보없음')} kg
- 체지방률: {user_data.get('body_fat', '정보없음')} %

## 운동 목표
{goal}

## 최근 운동 기록
{self._format_workout_history(user_data.get('workout_history', []))}

다음 형식으로 추천 루틴을 JSON으로 제공해주세요:
{{
    "focus_area": "집중 부위",
    "recommended_exercises": [
        {{"exercise_name": "운동명", "target_muscle": "타겟근육", "sets": 세트수, "reps": 횟수, "reason": "추천 이유"}}
    ],
    "reasoning": "전체 추천 이유",
    "next_workout_suggestion": "다음 운동 제안"
}}
"""

    def _format_workout_history(self, history: list) -> str:
        """운동 기록 포맷팅"""
        if not history:
            return "운동 기록 없음"

        lines = []
        for record in history[:10]:  # 최근 10개만
            lines.append(
                f"- {record.get('date', '')}: {record.get('sport_name', '')} "
                f"({record.get('sets', 0)}세트 x {record.get('reps', 0)}회), "
                f"정확도: {record.get('accuracy', 0):.1f}%"
            )
        return "\n".join(lines)
