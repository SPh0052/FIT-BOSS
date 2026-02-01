"""
FIT-BOSS 7-Day Growth Scenario Dummy Data
- muscle_activity: 50 -> 90 (progressive increase)
- Various sports: DumbbellCurl, Squat, SideLunge
- Daily sets/reps gradually increase
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from db.database import SessionLocal
from db.models import User, BodyLog, HealthLog

def insert_growth_data():
    db: Session = SessionLocal()

    try:
        # 1. User lookup
        user = db.query(User).filter(User.email == "dlals335@gmail.com").first()
        if not user:
            print("[ERROR] User not found: dlals335@gmail.com")
            return

        print(f"[OK] User found: {user.name} (user_id: {user.user_id})")

        # 2. Clean up existing data (last 14 days)
        two_weeks_ago = datetime.now() - timedelta(days=14)
        deleted_health = db.query(HealthLog).filter(
            HealthLog.user_id == user.user_id,
            HealthLog.recorded_at >= two_weeks_ago
        ).delete()
        deleted_body = db.query(BodyLog).filter(
            BodyLog.user_id == user.user_id,
            BodyLog.recorded_at >= two_weeks_ago
        ).delete()
        print(f"[CLEANUP] Deleted: health_logs {deleted_health}, body_logs {deleted_body}")

        # 3. Insert body_log (improving body composition)
        body_log = BodyLog(
            user_id=user.user_id,
            recorded_at=datetime.now(),
            height=175.0,
            weight=76.0,  # Lost some weight
            skeletal_muscle=27.0,  # Improved from 25kg
            body_fat=24.0,  # Reduced from 26.5%
            has_disease=False
        )
        db.add(body_log)
        print("[OK] body_logs inserted: skeletal_muscle=27kg, body_fat=24%")

        # 4. 7-Day Progressive Growth Data
        # DB sports mapping:
        # 1: SideLunge (quad)
        # 2: DumbbellCurl (bicep)
        # 3: Squat (ham)

        growth_data = [
            # Day 7 (oldest) - Starting weak, biceps only
            {
                "days_ago": 7,
                "workouts": [
                    {"sport_id": 2, "sets": [(1, 10, 50), (2, 8, 52)]},  # DumbbellCurl
                ]
            },
            # Day 6 - Adding squats, still low activity
            {
                "days_ago": 6,
                "workouts": [
                    {"sport_id": 2, "sets": [(1, 10, 55), (2, 10, 58)]},  # DumbbellCurl
                    {"sport_id": 3, "sets": [(1, 12, 52), (2, 10, 55)]},  # Squat
                ]
            },
            # Day 5 - Improving form, better activation
            {
                "days_ago": 5,
                "workouts": [
                    {"sport_id": 3, "sets": [(1, 12, 60), (2, 12, 62), (3, 10, 65)]},  # Squat
                    {"sport_id": 1, "sets": [(1, 10, 58), (2, 10, 60)]},  # SideLunge
                ]
            },
            # Day 4 - Good progress, balanced workout
            {
                "days_ago": 4,
                "workouts": [
                    {"sport_id": 2, "sets": [(1, 12, 65), (2, 12, 68), (3, 10, 70)]},  # DumbbellCurl
                    {"sport_id": 1, "sets": [(1, 12, 62), (2, 12, 65)]},  # SideLunge
                ]
            },
            # Day 3 - Strong performance
            {
                "days_ago": 3,
                "workouts": [
                    {"sport_id": 3, "sets": [(1, 15, 72), (2, 12, 75), (3, 10, 78)]},  # Squat
                    {"sport_id": 2, "sets": [(1, 12, 70), (2, 12, 73), (3, 10, 75)]},  # DumbbellCurl
                ]
            },
            # Day 2 - Peak performance approaching
            {
                "days_ago": 2,
                "workouts": [
                    {"sport_id": 1, "sets": [(1, 15, 78), (2, 15, 80), (3, 12, 82)]},  # SideLunge
                    {"sport_id": 3, "sets": [(1, 15, 80), (2, 12, 82), (3, 10, 85)]},  # Squat
                ]
            },
            # Day 1 (yesterday) - Best performance!
            {
                "days_ago": 1,
                "workouts": [
                    {"sport_id": 2, "sets": [(1, 15, 85), (2, 15, 88), (3, 12, 90), (4, 10, 92)]},  # DumbbellCurl
                    {"sport_id": 3, "sets": [(1, 15, 85), (2, 15, 88), (3, 12, 90)]},  # Squat
                    {"sport_id": 1, "sets": [(1, 12, 82), (2, 12, 85)]},  # SideLunge
                ]
            },
        ]

        inserted_count = 0
        for day_data in growth_data:
            recorded_at = datetime.now() - timedelta(days=day_data["days_ago"])

            for workout in day_data["workouts"]:
                for set_num, reps, activity in workout["sets"]:
                    health_log = HealthLog(
                        user_id=user.user_id,
                        sports_id=workout["sport_id"],
                        recorded_at=recorded_at,
                        set_count=set_num,
                        count=reps,
                        plan_achieved=100.0,
                        muscle_activity=activity
                    )
                    db.add(health_log)
                    inserted_count += 1

        print(f"[OK] health_logs inserted: {inserted_count} records")

        # 5. Commit
        db.commit()
        print("\n" + "="*60)
        print("7-DAY GROWTH SCENARIO DATA INSERTED!")
        print("="*60)
        print("""
Growth Scenario Summary:
- Day 7: muscle_activity 50-52 (Starting weak, biceps only)
- Day 6: muscle_activity 52-58 (Adding squats)
- Day 5: muscle_activity 58-65 (Improving form)
- Day 4: muscle_activity 62-70 (Good progress)
- Day 3: muscle_activity 70-78 (Strong performance)
- Day 2: muscle_activity 78-85 (Peak approaching)
- Day 1: muscle_activity 82-92 (Best day!)

Sports Mix:
- DumbbellCurl (Biceps): Day 7, 6, 4, 3, 1
- Squat (Hamstrings): Day 6, 5, 3, 2, 1
- SideLunge (Quads): Day 5, 4, 2, 1

Expected Chart Result:
- Line chart showing upward trend from ~50 to ~90
- Bar chart showing increasing efficiency index
- Trend badge should show "UP"
        """)

    except Exception as e:
        db.rollback()
        print(f"[ERROR] {e}")
        raise
    finally:
        db.close()

if __name__ == "__main__":
    insert_growth_data()
