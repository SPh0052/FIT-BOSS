"""
Side Lunge Isolation Forest 이상 탐지 모델 학습.
Phase별(START, BOTTOM, MID) 개별 모델을 학습.
입력: file_csv/all_frames_side_lunge.csv
출력: models/anomaly_{phase}.pkl, models/scaler_{phase}.pkl
"""

import os
import sys
import pickle
import pandas as pd
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

# 학습에 사용할 특성 컬럼
FEATURE_COLS = [
    "knee_angle_moving",
    "knee_angle_opposite",
    "forward_lean",
    "knee_over_toe",
    "pelvis_level",
    "weight_shift",
    "heel_lift",
    "opposite_knee_bend",
]

# Phase별 모델 학습 대상
TARGET_PHASES = ["START", "BOTTOM", "MID"]

# Isolation Forest 하이퍼파라미터
IF_PARAMS = {
    "n_estimators": 200,
    "contamination": 0.05,
    "random_state": 42,
    "max_samples": "auto",
    "n_jobs": -1,
}


def train_phase_model(df_phase: pd.DataFrame, phase: str, models_dir: str):
    """한 Phase의 Isolation Forest 모델 학습"""
    print(f"\n=== Phase: {phase} ===")
    print(f"  Rows: {len(df_phase)}")

    # 특성 추출 (빈 값 제거)
    X = df_phase[FEATURE_COLS].copy()

    # 빈 문자열 → NaN → 행 제거
    X = X.replace("", np.nan)
    X = X.dropna()
    X = X.astype(float)

    print(f"  Valid rows (after dropna): {len(X)}")

    if len(X) < 10:
        print(f"  [SKIP] Not enough data for {phase}")
        return

    # StandardScaler
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # Isolation Forest
    model = IsolationForest(**IF_PARAMS)
    model.fit(X_scaled)

    # 학습 결과 확인
    scores = model.score_samples(X_scaled)
    predictions = model.predict(X_scaled)
    n_anomaly = (predictions == -1).sum()

    print(f"  Anomalies detected: {n_anomaly} ({100 * n_anomaly / len(X):.1f}%)")
    print(f"  Score range: [{scores.min():.4f}, {scores.max():.4f}]")
    print(f"  Score mean: {scores.mean():.4f}, std: {scores.std():.4f}")

    # 특성별 통계
    print(f"  Feature stats:")
    for col in FEATURE_COLS:
        if col in X.columns:
            vals = X[col]
            print(f"    {col}: mean={vals.mean():.4f}, std={vals.std():.4f}, "
                  f"min={vals.min():.4f}, max={vals.max():.4f}")

    # 모델 저장
    model_path = os.path.join(models_dir, f"anomaly_{phase}.pkl")
    scaler_path = os.path.join(models_dir, f"scaler_{phase}.pkl")

    with open(model_path, "wb") as f:
        pickle.dump(model, f)
    with open(scaler_path, "wb") as f:
        pickle.dump(scaler, f)

    print(f"  [SAVED] {model_path}")
    print(f"  [SAVED] {scaler_path}")


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(script_dir, "file_csv", "all_frames_side_lunge.csv")
    models_dir = os.path.join(script_dir, "models")
    os.makedirs(models_dir, exist_ok=True)

    if not os.path.exists(csv_path):
        print(f"[ERROR] CSV not found: {csv_path}")
        print("Run batch_extract_side_lunge.py first.")
        sys.exit(1)

    # 데이터 로드
    df = pd.read_csv(csv_path)
    print(f"[INFO] Loaded {len(df)} rows from {csv_path}")
    print(f"[INFO] Subjects: {df['subject'].nunique()}")
    print(f"[INFO] Phase distribution:")
    print(df["phase"].value_counts().to_string())

    # Phase별 모델 학습
    for phase in TARGET_PHASES:
        df_phase = df[df["phase"] == phase]
        if len(df_phase) == 0:
            print(f"\n[SKIP] No data for phase {phase}")
            continue
        train_phase_model(df_phase, phase, models_dir)

    print(f"\n[DONE] All models saved to {models_dir}")


if __name__ == "__main__":
    main()
