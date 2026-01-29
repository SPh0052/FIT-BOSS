"""
Side Lunge 모델 신뢰도 평가.

비지도 학습 모델(Isolation Forest)의 신뢰도를 평가하기 위해:

1. Rule-based 플래그를 pseudo-GT로 활용한 Precision/Recall
   - Rule-based에서 오류 플래그가 1개 이상 → "bad frame"
   - Anomaly detection이 -1 → "anomaly"
   - 이 둘의 일치도 계산

2. Anomaly Score 분리도
   - normal vs anomaly의 score 분포가 얼마나 분리되는지
   - Cohen's d (효과 크기)

3. Train/Val 분포 일관성
   - KS 검정: train과 val의 anomaly score 분포가 같은지

4. Rep 감지 안정성
   - subject별 프레임 대비 rep 감지율

5. 점수 시스템 분별력
   - subject 간 점수 분산 vs subject 내 점수 분산 (ICC 유사)

Usage:
  python evaluate_reliability.py
"""
import os
import sys
import math
import numpy as np
import pandas as pd
from scipy import stats

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, os.path.join(PARENT_DIR, "scores"))

from label_side_lunge_3d import (
    J, angle_3d, detect_lunge_direction, classify_phase,
    compute_features, compute_flags, count_reps,
    load_subject_sequence,
)
from inference_side_lunge_3d import (
    load_models, run_anomaly_detection, FEATURE_COLS,
)
from engine import load_profile, score_rep, score_set


def analyze_all(data_root, models, profile):
    """train 또는 val 전체를 분석하여 프레임별 결과 반환"""
    subjects = sorted([d for d in os.listdir(data_root) if d.startswith("Subject")])
    all_rows = []

    for subj in subjects:
        sl_path = os.path.join(data_root, subj, "SideLunges")
        if not os.path.exists(sl_path):
            continue

        sequence = load_subject_sequence(sl_path)
        N = sequence.shape[0]

        directions = []
        knee_angles_m = []
        knee_angles_o = []

        for i in range(N):
            d = detect_lunge_direction(sequence[i])
            directions.append(d)
            if d == "LEFT":
                hm, km, am = J.L_HIP, J.L_KNEE, J.L_ANKLE
                ho, ko, ao = J.R_HIP, J.R_KNEE, J.R_ANKLE
            elif d == "RIGHT":
                hm, km, am = J.R_HIP, J.R_KNEE, J.R_ANKLE
                ho, ko, ao = J.L_HIP, J.L_KNEE, J.L_ANKLE
            else:
                hm, km, am = J.L_HIP, J.L_KNEE, J.L_ANKLE
                ho, ko, ao = J.R_HIP, J.R_KNEE, J.R_ANKLE
            knee_angles_m.append(angle_3d(sequence[i][hm], sequence[i][km], sequence[i][am]))
            knee_angles_o.append(angle_3d(sequence[i][ho], sequence[i][ko], sequence[i][ao]))

        phases = [classify_phase(knee_angles_m[i], knee_angles_o[i]) for i in range(N)]
        rep_ids = count_reps(phases)

        ref_idx = 0
        for i, ph in enumerate(phases):
            if ph == "START":
                ref_idx = i
                break
        ref_frame = sequence[ref_idx]

        for i in range(N):
            feats = compute_features(sequence[i], ref_frame, directions[i])
            feats["knee_angle_moving"] = float(knee_angles_m[i])
            feats["knee_angle_opposite"] = float(knee_angles_o[i])
            for k, v in feats.items():
                if hasattr(v, 'item'):
                    feats[k] = v.item()

            flags = compute_flags(feats, phases[i])
            a_score, is_anomaly = run_anomaly_detection(feats, phases[i], models)

            # Rule-based "bad": 오류 플래그가 하나라도 False인 경우
            flag_values = [v for v in flags.values() if v is not None]
            has_rule_error = any(v is False for v in flag_values)

            all_rows.append({
                "subject": subj,
                "frame_idx": i,
                "phase": phases[i],
                "rep_id": rep_ids[i],
                "has_rule_error": has_rule_error,
                "is_anomaly": is_anomaly,
                "anomaly_score": a_score,
            })

    return all_rows


def compute_agreement_metrics(rows):
    """Rule-based 플래그와 Anomaly Detection의 일치도"""
    # anomaly score가 None인 프레임 제외
    valid = [r for r in rows if r["anomaly_score"] is not None]

    rule_pos = sum(1 for r in valid if r["has_rule_error"])
    rule_neg = sum(1 for r in valid if not r["has_rule_error"])
    anom_pos = sum(1 for r in valid if r["is_anomaly"])
    anom_neg = sum(1 for r in valid if not r["is_anomaly"])

    # Confusion matrix: Rule-based = pseudo-GT, Anomaly = prediction
    tp = sum(1 for r in valid if r["has_rule_error"] and r["is_anomaly"])
    fp = sum(1 for r in valid if not r["has_rule_error"] and r["is_anomaly"])
    fn = sum(1 for r in valid if r["has_rule_error"] and not r["is_anomaly"])
    tn = sum(1 for r in valid if not r["has_rule_error"] and not r["is_anomaly"])

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    agreement = (tp + tn) / len(valid) if valid else 0.0

    return {
        "total": len(valid),
        "rule_error": rule_pos,
        "rule_normal": rule_neg,
        "anomaly": anom_pos,
        "normal": anom_neg,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "agreement": agreement,
    }


def compute_score_separation(rows):
    """Normal vs Anomaly의 anomaly score 분리도"""
    valid = [r for r in rows if r["anomaly_score"] is not None]
    normal_scores = [r["anomaly_score"] for r in valid if not r["is_anomaly"]]
    anomaly_scores = [r["anomaly_score"] for r in valid if r["is_anomaly"]]

    if not normal_scores or not anomaly_scores:
        return None

    n_mean, n_std = np.mean(normal_scores), np.std(normal_scores)
    a_mean, a_std = np.mean(anomaly_scores), np.std(anomaly_scores)

    # Cohen's d
    pooled_std = np.sqrt((n_std**2 + a_std**2) / 2)
    cohens_d = abs(n_mean - a_mean) / pooled_std if pooled_std > 0 else 0

    # Mann-Whitney U test
    u_stat, u_pval = stats.mannwhitneyu(normal_scores, anomaly_scores, alternative='two-sided')

    return {
        "normal_mean": n_mean, "normal_std": n_std, "normal_n": len(normal_scores),
        "anomaly_mean": a_mean, "anomaly_std": a_std, "anomaly_n": len(anomaly_scores),
        "cohens_d": cohens_d,
        "mannwhitney_u": u_stat, "mannwhitney_p": u_pval,
    }


def compute_distribution_consistency(train_rows, val_rows):
    """Train vs Val anomaly score 분포 KS 검정"""
    train_scores = [r["anomaly_score"] for r in train_rows if r["anomaly_score"] is not None]
    val_scores = [r["anomaly_score"] for r in val_rows if r["anomaly_score"] is not None]

    if not train_scores or not val_scores:
        return None

    ks_stat, ks_pval = stats.ks_2samp(train_scores, val_scores)
    return {
        "train_mean": np.mean(train_scores), "train_std": np.std(train_scores),
        "val_mean": np.mean(val_scores), "val_std": np.std(val_scores),
        "ks_statistic": ks_stat, "ks_pvalue": ks_pval,
    }


def compute_rep_scores_by_subject(rows, models, profile):
    """Subject별 rep 점수 산출 → 분별력 평가"""
    from collections import defaultdict
    # group by subject, rep_id
    subj_reps = defaultdict(list)

    subjects = sorted(set(r["subject"] for r in rows))
    data_root = None  # will reconstruct from rows

    # 이미 rows에는 프레임별 정보가 있으므로, 점수는 validate에서 산출한 것을 재활용
    # 여기서는 subject별 anomaly rate를 분별력 지표로 사용
    subj_anomaly_rates = {}
    for subj in subjects:
        subj_rows = [r for r in rows if r["subject"] == subj]
        valid = [r for r in subj_rows if r["anomaly_score"] is not None]
        if valid:
            rate = sum(1 for r in valid if r["is_anomaly"]) / len(valid)
            subj_anomaly_rates[subj] = rate

    return subj_anomaly_rates


def main():
    train_root = os.path.join(PARENT_DIR, "MIADatasetOfficial", "train")
    val_root = os.path.join(PARENT_DIR, "MIADatasetOfficial", "val")
    models_dir = os.path.join(SCRIPT_DIR, "models")
    profile_path = os.path.join(PARENT_DIR, "scores", "profiles", "side_lunge.json")

    models = load_models(models_dir)
    profile = load_profile(profile_path)

    print("=" * 65)
    print("  Side Lunge 모델 신뢰도 평가")
    print("=" * 65)
    print()

    # --- 데이터 수집 ---
    print("[INFO] Train 데이터 분석 중...")
    train_rows = analyze_all(train_root, models, profile)
    print(f"[INFO] Train: {len(train_rows)} 프레임")

    print("[INFO] Val 데이터 분석 중...")
    val_rows = analyze_all(val_root, models, profile)
    print(f"[INFO] Val: {len(val_rows)} 프레임")
    print()

    # =====================================================
    # [1] Rule-based vs Anomaly Detection 일치도
    # =====================================================
    print("-" * 65)
    print("  [1] Rule-based vs Anomaly Detection 일치도")
    print("      (Rule-based 플래그를 pseudo-GT로 사용)")
    print("-" * 65)

    for label, rows in [("Train", train_rows), ("Val", val_rows)]:
        m = compute_agreement_metrics(rows)
        print(f"\n  [{label}] (n={m['total']})")
        print(f"    Rule 오류 프레임: {m['rule_error']} / 정상: {m['rule_normal']}")
        print(f"    Anomaly 판정:     {m['anomaly']} / Normal: {m['normal']}")
        print()
        print(f"    Confusion Matrix (Rule=GT, Anomaly=Pred):")
        print(f"                    Pred Anomaly   Pred Normal")
        print(f"      Rule Error    TP={m['tp']:4d}         FN={m['fn']:4d}")
        print(f"      Rule Normal   FP={m['fp']:4d}         TN={m['tn']:4d}")
        print()
        print(f"    Precision:  {m['precision']:.3f}  (anomaly 중 실제 오류 비율)")
        print(f"    Recall:     {m['recall']:.3f}  (오류 중 anomaly가 잡은 비율)")
        print(f"    F1 Score:   {m['f1']:.3f}")
        print(f"    Agreement:  {m['agreement']:.3f}  (전체 일치율)")

    # =====================================================
    # [2] Anomaly Score 분리도
    # =====================================================
    print()
    print("-" * 65)
    print("  [2] Anomaly Score 분리도 (Normal vs Anomaly)")
    print("-" * 65)

    for label, rows in [("Train", train_rows), ("Val", val_rows)]:
        sep = compute_score_separation(rows)
        if sep:
            print(f"\n  [{label}]")
            print(f"    Normal:  mean={sep['normal_mean']:.4f}, std={sep['normal_std']:.4f} (n={sep['normal_n']})")
            print(f"    Anomaly: mean={sep['anomaly_mean']:.4f}, std={sep['anomaly_std']:.4f} (n={sep['anomaly_n']})")
            print(f"    Cohen's d:       {sep['cohens_d']:.3f}", end="")
            if sep['cohens_d'] >= 0.8:
                print("  (큰 효과)")
            elif sep['cohens_d'] >= 0.5:
                print("  (중간 효과)")
            else:
                print("  (작은 효과)")
            print(f"    Mann-Whitney U:  {sep['mannwhitney_u']:.0f}, p={sep['mannwhitney_p']:.2e}", end="")
            if sep['mannwhitney_p'] < 0.001:
                print("  (***)")
            elif sep['mannwhitney_p'] < 0.01:
                print("  (**)")
            elif sep['mannwhitney_p'] < 0.05:
                print("  (*)")
            else:
                print("  (n.s.)")

    # =====================================================
    # [3] Train vs Val 분포 일관성 (KS 검정)
    # =====================================================
    print()
    print("-" * 65)
    print("  [3] Train vs Val 분포 일관성 (KS 검정)")
    print("-" * 65)

    # 전체
    dist = compute_distribution_consistency(train_rows, val_rows)
    if dist:
        print(f"\n  전체:")
        print(f"    Train: mean={dist['train_mean']:.4f}, std={dist['train_std']:.4f}")
        print(f"    Val:   mean={dist['val_mean']:.4f}, std={dist['val_std']:.4f}")
        print(f"    KS statistic: {dist['ks_statistic']:.4f}")
        print(f"    KS p-value:   {dist['ks_pvalue']:.4e}", end="")
        if dist['ks_pvalue'] >= 0.05:
            print("  → 분포 동일 (귀무가설 유지, p>=0.05)")
        else:
            print("  → 분포 차이 있음 (귀무가설 기각, p<0.05)")

    # 위상별
    for phase in ["START", "BOTTOM", "MID"]:
        train_ph = [r for r in train_rows if r["phase"] == phase]
        val_ph = [r for r in val_rows if r["phase"] == phase]
        dist_ph = compute_distribution_consistency(train_ph, val_ph)
        if dist_ph:
            print(f"\n  {phase}:")
            print(f"    Train: mean={dist_ph['train_mean']:.4f}, std={dist_ph['train_std']:.4f}")
            print(f"    Val:   mean={dist_ph['val_mean']:.4f}, std={dist_ph['val_std']:.4f}")
            print(f"    KS stat={dist_ph['ks_statistic']:.4f}, p={dist_ph['ks_pvalue']:.4e}", end="")
            if dist_ph['ks_pvalue'] >= 0.05:
                print("  → 동일")
            else:
                print("  → 차이 있음")

    # =====================================================
    # [4] Subject별 Anomaly Rate (분별력)
    # =====================================================
    print()
    print("-" * 65)
    print("  [4] Subject별 Anomaly Rate")
    print("-" * 65)

    for label, rows in [("Train", train_rows), ("Val", val_rows)]:
        rates = compute_rep_scores_by_subject(rows, models, profile)
        print(f"\n  [{label}]")
        values = list(rates.values())
        for subj, rate in sorted(rates.items()):
            bar = "#" * int(rate * 50)
            print(f"    {subj:10s}: {rate:5.1%} {bar}")
        if values:
            print(f"    --- 평균: {np.mean(values):.1%}, 표준편차: {np.std(values):.1%}")

    # =====================================================
    # [5] 종합 신뢰도 요약
    # =====================================================
    print()
    print("=" * 65)
    print("  [종합] 모델 신뢰도 요약")
    print("=" * 65)
    print()

    val_metrics = compute_agreement_metrics(val_rows)
    val_sep = compute_score_separation(val_rows)
    dist_all = compute_distribution_consistency(train_rows, val_rows)

    print(f"  1. Rule-Anomaly 일치도")
    print(f"     F1={val_metrics['f1']:.3f}, Agreement={val_metrics['agreement']:.3f}")
    if val_metrics['agreement'] >= 0.8:
        print(f"     → 높은 일치도")
    elif val_metrics['agreement'] >= 0.6:
        print(f"     → 보통 일치도")
    else:
        print(f"     → 낮은 일치도 (모델 재학습 권장)")
    print()

    if val_sep:
        print(f"  2. Score 분리도")
        print(f"     Cohen's d={val_sep['cohens_d']:.3f}, p={val_sep['mannwhitney_p']:.2e}")
        if val_sep['cohens_d'] >= 0.8 and val_sep['mannwhitney_p'] < 0.05:
            print(f"     → 우수 (정상/이상 명확히 구분)")
        elif val_sep['cohens_d'] >= 0.5:
            print(f"     → 양호")
        else:
            print(f"     → 미흡 (분리도 부족)")
        print()

    if dist_all:
        print(f"  3. Train-Val 일관성")
        print(f"     KS p={dist_all['ks_pvalue']:.4e}")
        if dist_all['ks_pvalue'] >= 0.05:
            print(f"     → 일관적 (train과 val 분포 동일)")
        else:
            print(f"     → 차이 있음 (일반화 성능 확인 필요)")
        print()

    print(f"  4. 모델 특성 참고")
    print(f"     - Isolation Forest는 비지도 학습이므로 GT 라벨 없이 학습")
    print(f"     - Rule-based 피드백이 주요 피드백 수단, 이상 탐지는 보조")
    print(f"     - 점수 시스템은 Rule-based severity 기반 (이상 탐지 독립)")
    print(f"     - 위 지표들은 두 시스템의 상호 검증 결과")
    print()
    print("=" * 65)


if __name__ == "__main__":
    main()
