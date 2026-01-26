# schemas.py
from pydantic import BaseModel
from typing import Literal
# [Input] 프론트엔드가 보내줄 데이터
class GoogleLoginRequest(BaseModel):
    code: str  # 구글 인증 후 받은 1회용 코드

# [Output] 우리가 프론트엔드에 줄 데이터
class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_name: str
    needs_profile_setup: bool

class UserProfileUpdate(BaseModel):
    gender: Literal["M", "F"]  # "M" 또는 "F"만 허용
    height: float
    weight: float