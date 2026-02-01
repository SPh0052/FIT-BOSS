"""Check sports table"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.database import SessionLocal
from db.models import Sport

def check_sports():
    db = SessionLocal()
    try:
        sports = db.query(Sport).all()
        print("[SPORTS TABLE]")
        print("-" * 50)
        for s in sports:
            print(f"  sports_id={s.sports_id}: {s.name} [{s.sports_part_name}]")
        print("-" * 50)
    finally:
        db.close()

if __name__ == "__main__":
    check_sports()
