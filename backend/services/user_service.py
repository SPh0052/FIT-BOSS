from sqlalchemy.orm import Session
from sqlalchemy import select, desc
import datetime

# [모델 Import] 프로젝트 구조에 맞춰 수정
from db.models import User
from db.models import BodyLog  # HealthLog 대신 BodyLog 사용
from schemas.account_schemas import ProfileUpdateReq


def update_user_profile_logic(db: Session, user_id: int, req: ProfileUpdateReq):
    """
    마이페이지 정보 수정 로직 (리팩토링 및 성별 저장 수정 완료)
    1. User 테이블: gender, height, weight 업데이트 (최신 상태 유지)
    2. BodyLog 테이블: 신체 치수 히스토리 INSERT (기존 값 계승)
    """

    # -------------------------------------------------------
    # 1. User 테이블 업데이트 (기본 정보)
    # -------------------------------------------------------
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise Exception("User not found")

    # [핵심 수정] 성별(gender) 업데이트 로직 추가
    # 프론트엔드에서 받은 성별 값을 DB에 저장합니다.
    if req.gender is not None:
        user.gender = req.gender  # type: ignore

    # 키/몸무게 업데이트 (User 테이블)
    if req.height is not None:
        user.height = req.height  # type:ignore
    if req.weight is not None:
        user.weight = req.weight  # type:ignore

    # [수정] 운동 목표 업데이트 로직 추가
    if req.exercise_goal is not None:
        user.exercise_goal = req.exercise_goal  # type:ignore
    if req.exercise_goal_time is not None:
        user.exercise_goal_time = req.exercise_goal_time  # type:ignore
    # (주의: commit은 마지막에 한 번에 합니다)

    # -------------------------------------------------------
    # 2. BodyLog 테이블 INSERT (신체 기록 히스토리)
    # -------------------------------------------------------

    # 2-1. 데이터 계승을 위해 가장 최신 'BodyLog' 조회
    stmt = (
        select(BodyLog)
        .where(BodyLog.user_id == user_id)
        .order_by(desc(BodyLog.recorded_at))
        .limit(1)
    )

    latest_log = db.execute(stmt).scalars().first()

    # 2-2. 새 로그에 들어갈 데이터 준비
    # 요청(req)에 값이 있으면 사용, 없으면 이전 기록(latest_log) 사용 (계승)

    new_body_log = BodyLog(
        user_id=user_id,
        recorded_at=datetime.datetime.now(),
        # 키/몸무게도 히스토리로 남깁니다.
        height=(
            req.height
            if req.height is not None
            else (latest_log.height if latest_log else None)
        ),
        weight=(
            req.weight
            if req.weight is not None
            else (latest_log.weight if latest_log else None)
        ),
        # 상세 치수
        skeletal_muscle=(
            req.skeletal_muscle
            if req.skeletal_muscle is not None
            else (latest_log.skeletal_muscle if latest_log else None)
        ),
        body_fat=(
            req.body_fat
            if req.body_fat is not None
            else (latest_log.body_fat if latest_log else None)
        ),
        inseam=(
            req.inseam
            if req.inseam is not None
            else (latest_log.inseam if latest_log else None)
        ),
        arm_length_u=(
            req.arm_length_u
            if req.arm_length_u is not None
            else (latest_log.arm_length_u if latest_log else None)
        ),
        arm_length_l=(
            req.arm_length_l
            if req.arm_length_l is not None
            else (latest_log.arm_length_l if latest_log else None)
        ),
        has_disease=(
            req.has_disease
            if req.has_disease is not None
            else (latest_log.has_disease if latest_log else None)
        ),
    )

    db.add(new_body_log)

    # -------------------------------------------------------
    # 3. 트랜잭션 확정
    # -------------------------------------------------------
    try:
        db.commit()  # User Update + BodyLog Insert 동시 반영
        db.refresh(user)  # 업데이트된 User 정보 갱신
        db.refresh(new_body_log)  # 생성된 Log 정보 갱신
    except Exception as e:
        db.rollback()
        raise e

    # 보통 업데이트된 User 정보를 리턴하여 프론트엔드 상태를 갱신합니다.
    return user


def get_user_profile(db: Session, user_id: int):
    """
    마이페이지 조회: User 정보(키, 몸무게 등) + 최신 BodyLog 정보(상세 치수) 합치기
    """
    # 1. User 정보 조회
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        return None

    # 2. 최신 BodyLog 조회 (HealthLog 아님!)
    stmt = (
        select(BodyLog)
        .where(BodyLog.user_id == user_id)
        .order_by(desc(BodyLog.recorded_at))
        .limit(1)
    )
    latest_log = db.execute(stmt).scalars().first()

    # 3. 반환 객체 구성
    return {
        # --- User 테이블 정보 ---
        "user_id": user.user_id,
        "user_name": user.name,  # User 모델 필드명 확인 필요
        "email": user.email,
        "gender": user.gender,  # [추가] 성별 정보도 반환
        "height": user.height,  # User 테이블의 현재 키
        "weight": user.weight,  # User 테이블의 현재 몸무게
        "exercise_goal": user.exercise_goal,
        "exercise_goal_time": user.exercise_goal_time,
        # --- BodyLog 테이블 정보 (없으면 None) ---
        "skeletal_muscle": latest_log.skeletal_muscle if latest_log else None,
        "body_fat": latest_log.body_fat if latest_log else None,
        "inseam": latest_log.inseam if latest_log else None,
        "arm_length_u": latest_log.arm_length_u if latest_log else None,
        "arm_length_l": latest_log.arm_length_l if latest_log else None,
        "has_disease": latest_log.has_disease if latest_log else None,
        # [참고] 운동 목표 등은 User 테이블이나 별도 목표 테이블로 관리 필요
        "exercise_goal": user.exercise_goal,
        "exercise_goal_time": user.exercise_goal_time,
        "recorded_at": latest_log.recorded_at if latest_log else None,
    }
