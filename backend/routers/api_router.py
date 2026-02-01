# router.py (FastAPI 예시)
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from backend.db.models import User  # User 모델 (SQLAlchemy)
import backend.services.auth_service as auth_service  # 위에서 만든 함수들
import backend.account.security as security    # 자체 JWT 발급 모듈 (별도 구현 필요)
import schemas.account_schemas as schemas

router = APIRouter()

@router.post("/auth/google", response_model=schemas.TokenResponse)
def google_login(req: schemas.GoogleLoginRequest, db: Session = Depends(get_db)):
    try:
        # [Step 1] 구글 액세스 토큰 발급
        google_token = auth_service.get_google_access_token(req.code)
        
        # [Step 2] 구글 유저 정보 가져오기
        user_info = auth_service.get_google_user_info(google_token)
        
        email = user_info.get('email')
        name = user_info.get('name')
        
        # [Step 3] DB 로직 (Find or Create)
        # 3-1. 이메일로 기존 회원인지 확인
        existing_user = db.query(User).filter(User.email == email).first()
        
        if existing_user:
            # CASE 1: 이미 가입된 유저 -> 로그인 처리 대상
            target_user = existing_user
        else:
            # CASE 2: 신규 유저 -> 회원가입 진행
            new_user = User(
                email=email,
                name=name,
                social_provider="google", # 소셜 로그인 출처 표시
                # 비밀번호는 소셜 로그인이므로 랜덤값이나 비워둠
            )
            db.add(new_user)
            db.commit()
            db.refresh(new_user)
            target_user = new_user
            
        # [Step 4] 서비스 전용 JWT 토큰 발급
        # (주의: 구글 토큰을 주는 게 아니라, 우리 서버가 만든 토큰을 줘야 함)
        access_token = security.create_access_token(user_id=target_user.id)
        refresh_token = security.create_refresh_token(user_id=target_user.id)
        
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "user_name": target_user.name
        }

    except Exception as e:
        # 에러 로그 출력 및 400 에러 반환
        print(f"로그인 에러: {str(e)}")
        raise HTTPException(status_code=400, detail="구글 로그인 실패")