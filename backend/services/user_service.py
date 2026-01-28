from sqlalchemy.orm import Session
from sqlalchemy import select, desc
from db.models import HealthLog, User
from schemas.account_schemas import ProfileUpdateReq
import datetime

# [설정] DB 'sports' 테이블에 반드시 존재하는 '신체 측정'용 ID
# (이 ID가 DB에 없으면 에러가 발생하니 꼭 확인하세요!)
MEASUREMENT_SPORTS_ID = 1 

def update_user_profile_logic(db: Session, user_id: int, req: ProfileUpdateReq):
    """
    마이페이지 정보 수정 로직
    1. User 테이블: height, weight 업데이트
    2. HealthLog 테이블: 나머지 상세 정보로 새로운 로그 INSERT (기존 값 계승)
    """
    
    # -------------------------------------------------------
    # 1. User 테이블 업데이트 (키, 몸무게)
    # -------------------------------------------------------
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise Exception("User not found") # 라우터에서 404 처리됨

    # 요청에 키/몸무게가 있다면 User 테이블 정보 수정
    if req.height is not None:
        user.height = req.height #type:ignore
    if req.weight is not None:
        user.weight = req.weight #type:ignore
    
    # (주의: 여기서 commit을 바로 하지 않고, 아래 HealthLog까지 다 하고 한 번에 합니다)

    # -------------------------------------------------------
    # 2. HealthLog 테이블 INSERT (상세 치수)
    # -------------------------------------------------------
    
    # 2-1. 데이터 계승을 위해 가장 최신 기록 조회
    stmt = select(HealthLog)\
        .where(HealthLog.user_id == user_id)\
        .order_by(desc(HealthLog.recorded_at))\
        .limit(1)
    
    latest_log = db.execute(stmt).scalars().first()

    # 2-2. 새 로그에 들어갈 데이터 준비
    # 요청(req)에 값이 있으면 그걸 쓰고, 없으면(None) 이전 기록(latest_log)을 사용 (계승)
    new_data = {
        "skeletal_muscle": req.skeletal_muscle if req.skeletal_muscle is not None else (latest_log.skeletal_muscle if latest_log else None),
        "body_fat": req.body_fat if req.body_fat is not None else getattr(latest_log, "body_fat", None),
        "inseam": req.inseam if req.inseam is not None else getattr(latest_log, "inseam", None),
        "arm_length_u": req.arm_length_u if req.arm_length_u is not None else getattr(latest_log, "arm_length_u", None),
        "arm_length_l": req.arm_length_l if req.arm_length_l is not None else getattr(latest_log, "arm_length_l", None),
        "has_disease": req.has_disease if req.has_disease is not None else getattr(latest_log, "has_disease", None),
        "exercise_goal": req.exercise_goal if req.exercise_goal is not None else getattr(latest_log, "exercise_goal", None),
        "exercise_goal_time": req.exercise_goal_time if req.exercise_goal_time is not None else getattr(latest_log, "exercise_goal_time", None),
    }

    # 2-3. HealthLog 객체 생성
    # ★ 더미 데이터 전략: 필수값(sports_id, set_count 등)을 기본값으로 채움
    health_log = HealthLog(
        user_id=user_id,
        sports_id=MEASUREMENT_SPORTS_ID,  # DB에 존재하는 '신체측정' ID
        set_count=0,       # 더미 데이터
        count=0,           # 더미 데이터
        plan_achieved=0.0, # 더미 데이터
        recorded_at=datetime.datetime.now(),
        **new_data # 위에서 정리한 상세 정보 언패킹
    )

    db.add(health_log)
    
    # -------------------------------------------------------
    # 3. 트랜잭션 확정
    # -------------------------------------------------------
    try:
        db.commit() # User Update + HealthLog Insert 동시 반영
        db.refresh(user)      # 업데이트된 User 정보 갱신
        db.refresh(health_log) # 생성된 Log 정보 갱신
    except Exception as e:
        db.rollback()
        raise e
    
    return health_log

def get_user_profile(db: Session, user_id: int):
    """
    마이페이지 조회: User 정보(키, 몸무게 등) + 최신 HealthLog 정보(상세 치수) 합치기
    """
    # 1. User 정보 조회
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        return None

    # 2. 최신 HealthLog 조회
    stmt = select(HealthLog)\
        .where(HealthLog.user_id == user_id)\
        .order_by(desc(HealthLog.recorded_at))\
        .limit(1)
    latest_log = db.execute(stmt).scalars().first()
    
    # 3. 반환 객체 구성 (Schema의 ProfileRes 형태)
    return {
        # --- User 테이블 정보 ---
        "user_id": user.user_id,
        "user_name": user.name, 
        "email": user.email,
        "height": user.height, # User 테이블의 키
        "weight": user.weight, # User 테이블의 몸무게
        
        # --- HealthLog 테이블 정보 (없으면 None) ---
        "skeletal_muscle": latest_log.skeletal_muscle if latest_log else None,
        "body_fat": latest_log.body_fat if latest_log else None,
        "inseam": latest_log.inseam if latest_log else None,
        "arm_length_u": latest_log.arm_length_u if latest_log else None,
        "arm_length_l": latest_log.arm_length_l if latest_log else None,
        "has_disease": latest_log.has_disease if latest_log else None,
        "exercise_goal": latest_log.exercise_goal if latest_log else None,
        "exercise_goal_time": latest_log.exercise_goal_time if latest_log else None,
        "recorded_at": latest_log.recorded_at if latest_log else None
    }