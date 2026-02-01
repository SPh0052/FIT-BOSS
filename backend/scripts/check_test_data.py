"""Test data verification script"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from db.database import SessionLocal
from db.models import User, BodyLog, HealthLog, Sport

def check_test_data():
    db: Session = SessionLocal()

    try:
        # 1. User check
        user = db.query(User).filter(User.email == "dlals335@gmail.com").first()
        if not user:
            print("[ERROR] User not found")
            return

        print(f"[USER] user_id={user.user_id}, name={user.name}")
        print(f"       height={user.height}, weight={user.weight}, gender={user.gender}")
        print()

        # 2. BodyLog check
        body_log = db.query(BodyLog).filter(BodyLog.user_id == user.user_id).order_by(BodyLog.recorded_at.desc()).first()
        if body_log:
            print(f"[BODY_LOG] skeletal_muscle={body_log.skeletal_muscle}kg, body_fat={body_log.body_fat}%")
            print(f"           recorded_at={body_log.recorded_at}")
        else:
            print("[BODY_LOG] No data")
        print()

        # 3. HealthLog check (recent 14 days)
        start_date = datetime.now() - timedelta(days=14)
        health_logs = (
            db.query(HealthLog, Sport)
            .join(Sport, HealthLog.sports_id == Sport.sports_id)
            .filter(
                HealthLog.user_id == user.user_id,
                HealthLog.recorded_at >= start_date
            )
            .order_by(HealthLog.recorded_at.desc())
            .all()
        )

        print(f"[HEALTH_LOGS] Total: {len(health_logs)} records in last 14 days")
        print("-" * 70)

        if health_logs:
            for hl, sport in health_logs:
                print(f"  {hl.recorded_at.strftime('%Y-%m-%d %H:%M')} | {sport.name:10} | "
                      f"set={hl.set_count}, reps={hl.count}, muscle_activity={hl.muscle_activity}")
        else:
            print("  No health logs found!")

        print("-" * 70)

        # 4. Summary by sport
        print("\n[SUMMARY BY SPORT]")
        sport_summary = {}
        for hl, sport in health_logs:
            if sport.name not in sport_summary:
                sport_summary[sport.name] = {"count": 0, "total_activity": 0, "activities": []}
            sport_summary[sport.name]["count"] += 1
            if hl.muscle_activity:
                sport_summary[sport.name]["total_activity"] += hl.muscle_activity
                sport_summary[sport.name]["activities"].append(hl.muscle_activity)

        for sport_name, data in sport_summary.items():
            avg_activity = data["total_activity"] / len(data["activities"]) if data["activities"] else 0
            print(f"  {sport_name}: {data['count']} records, avg_muscle_activity={avg_activity:.1f}")

    except Exception as e:
        print(f"[ERROR] {e}")
        raise
    finally:
        db.close()

if __name__ == "__main__":
    check_test_data()
