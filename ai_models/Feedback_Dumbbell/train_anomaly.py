"""
정상 자세 데이터(AI Hub)로 Isolation Forest 이상 탐지 모델 학습.
Phase(EXT/CURL/MID)별로 별도 모델을 학습한다.
  - EXT일 때 정상 범위와 CURL일 때 정상 범위가 다르기 때문.

입력:  file_csv/all_frames_3d.csv
출력:  models/anomaly_EXT.pkl, anomaly_CURL.pkl, anomaly_MID.pkl
       models/scaler_EXT.pkl, scaler_CURL.pkl, scaler_MID.pkl
"""
import os
import pandas as pd
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
import joblib

FEATURE_COLS = [
    "elbow_angle",
    "elbow_drift",
    "shoulder_hike",
    "upper_arm_swing_angle",
    "wrist_angle",
    "spine_tilt",
    "torso_sway",
]

# contamination: 데이터 중 이상치 비율 추정 (AI Hub 정상 데이터이므로 낮게)
CONTAMINATION = 0.05
RANDOM_STATE = 42


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(script_dir, "file_csv", "all_frames_3d.csv")
    model_dir = os.path.join(script_dir, "models")
    os.makedirs(model_dir, exist_ok=True)

    df = pd.read_csv(csv_path)
    print(f"[INFO] Loaded {len(df)} rows")

    # 결측 제거
    df_clean = df.dropna(subset=FEATURE_COLS)
    print(f"[INFO] After dropna: {len(df_clean)} rows")

    phases = ["EXT", "CURL", "MID"]

    for phase in phases:
        sub = df_clean[df_clean["phase"] == phase]
        if len(sub) < 10:
            print(f"[WARN] {phase}: only {len(sub)} rows, skipping")
            continue

        X = sub[FEATURE_COLS].values.astype(np.float64)
        print(f"\n[{phase}] {len(sub)} rows")
        print(f"  Features mean: {np.mean(X, axis=0).round(2)}")
        print(f"  Features std : {np.std(X, axis=0).round(2)}")

        # 스케일링
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X)

        # Isolation Forest 학습
        model = IsolationForest(
            contamination=CONTAMINATION,
            random_state=RANDOM_STATE,
            n_estimators=200,
            max_samples="auto",
        )
        model.fit(X_scaled)

        # 학습 데이터 자체의 이상치 비율 확인
        preds = model.predict(X_scaled)
        n_anomaly = (preds == -1).sum()
        print(f"  Training anomalies: {n_anomaly}/{len(sub)} ({n_anomaly/len(sub)*100:.1f}%)")

        # 저장
        model_path = os.path.join(model_dir, f"anomaly_{phase}.pkl")
        scaler_path = os.path.join(model_dir, f"scaler_{phase}.pkl")
        joblib.dump(model, model_path)
        joblib.dump(scaler, scaler_path)
        print(f"  Saved: {model_path}")
        print(f"  Saved: {scaler_path}")

    # feature 컬럼 순서 저장 (추론 시 동일 순서 보장)
    meta_path = os.path.join(model_dir, "feature_cols.txt")
    with open(meta_path, "w") as f:
        f.write("\n".join(FEATURE_COLS))
    print(f"\n[DONE] Models saved to {model_dir}")


if __name__ == "__main__":
    main()
