"""
자세 피드백 시스템 정량 평가 (Precision / Recall / F1)

목적
----
규칙 기반 자세 피드백 시스템이 "자세 오류"를 얼마나 정확히 잡아내는지를
사람이 라벨링한 정답(ground truth)과 비교해 수치로 평가한다.
(이상탐지 모델 불필요 — 규칙 시스템 출력만 있으면 된다.)

핵심 개념
--------
- 각 오류 항목은 "flag key"로 표현한다. 규칙 시스템은 항목별로 True(정상)/False(오류)/None(판단불가)을 낸다.
  본 평가에서는 **flag가 False(=오류 발생)인 항목**을 "예측된 오류"로 본다.
- Precision(정밀도) = 시스템이 오류라고 한 것 중 실제 오류였던 비율 = TP / (TP + FP)
- Recall(재현율)   = 실제 오류 중 시스템이 잡아낸 비율            = TP / (TP + FN)
- F1               = 2 * P * R / (P + R)

정답 매니페스트 형식 (JSON)
--------------------------
{
  "exercise": "dumbbell_curl",
  "clips": [
    {"clip": "../Feedback_Dumbbell/only_3d_441_472/....json",
     "true_errors": ["elbow_fixed", "no_shrug"]},          # 이 클립에 '존재하는' 오류(flag key)들
    {"clip": "....json", "true_errors": []},                # 오류 없음(정상)

    # 자동 예측이 안 되는 종목(스쿼트/사이드런지)은 pred_errors를 직접 적어도 됨:
    {"clip": "subjectX", "true_errors": ["torso_upright"], "pred_errors": ["torso_upright", "knee_tracking"]}
  ]
}

- true_errors: 정답. 해당 클립에 실제로 존재하는 오류 항목(flag key) 목록.
- pred_errors: (선택) 시스템 예측을 직접 지정. 없으면 종목별 자동 예측기를 사용.

사용법
------
  # 덤벨컬: 자동 예측 (clip = 3D JSON 경로)
  python evaluate_posture_labeled.py --manifest my_labels.json

  # 메트릭 엔진 동작 확인 (데이터 불필요)
  python evaluate_posture_labeled.py --self-test

종목별 오류 항목(flag key) 참고
------------------------------
- dumbbell_curl: elbow_fixed, wrist_neutral, spine_neutral, no_shrug, rom_ok
- squat:         torso_upright, back_not_rounded, back_not_hyperextended,
                 hip_not_too_back, feet_grounded, knee_tracking
- side_lunge:    torso_upright, knee_safe, pelvis_level, opposite_knee_bend, rom_ok
"""
import os
import sys
import json
import argparse
from collections import defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
AI_MODELS_DIR = os.path.dirname(SCRIPT_DIR)

# 종목별 오류 항목 어휘 (리포트용 참고값)
EXERCISE_ERROR_KEYS = {
    "dumbbell_curl": ["elbow_fixed", "wrist_neutral", "spine_neutral", "no_shrug", "rom_ok"],
    "squat": ["torso_upright", "back_not_rounded", "back_not_hyperextended",
              "hip_not_too_back", "feet_grounded", "knee_tracking"],
    "side_lunge": ["torso_upright", "knee_safe", "pelvis_level", "opposite_knee_bend", "rom_ok"],
}


# ============================================================
# 1) 메트릭 엔진 (종목 무관, 핵심)
# ============================================================
def compute_metrics(records, all_error_keys=None):
    """
    records: list of dict {"true_errors": iterable, "pred_errors": iterable}
    all_error_keys: 평가할 오류 항목 전체 목록 (None이면 데이터에서 자동 수집)

    Returns: dict (per_error 메트릭 + micro/macro 평균 + 클립단위 오류검출)
    """
    # 평가 대상 오류 항목 수집
    keys = set(all_error_keys or [])
    for r in records:
        keys |= set(r.get("true_errors", []))
        keys |= set(r.get("pred_errors", []))
    keys = sorted(keys)

    per_error = {}
    micro_tp = micro_fp = micro_fn = micro_tn = 0

    for k in keys:
        tp = fp = fn = tn = 0
        for r in records:
            true_has = k in set(r.get("true_errors", []))
            pred_has = k in set(r.get("pred_errors", []))
            if true_has and pred_has:
                tp += 1
            elif (not true_has) and pred_has:
                fp += 1
            elif true_has and (not pred_has):
                fn += 1
            else:
                tn += 1
        per_error[k] = _prf(tp, fp, fn, tn)
        micro_tp += tp; micro_fp += fp; micro_fn += fn; micro_tn += tn

    # macro 평균 (항목별 P/R/F1의 단순 평균)
    if per_error:
        macro = {
            "precision": sum(v["precision"] for v in per_error.values()) / len(per_error),
            "recall": sum(v["recall"] for v in per_error.values()) / len(per_error),
            "f1": sum(v["f1"] for v in per_error.values()) / len(per_error),
        }
    else:
        macro = {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    # 클립 단위: "오류가 하나라도 있는가"를 맞췄는지 (전반적 분별력)
    c_tp = c_fp = c_fn = c_tn = 0
    for r in records:
        true_any = len(set(r.get("true_errors", []))) > 0
        pred_any = len(set(r.get("pred_errors", []))) > 0
        if true_any and pred_any: c_tp += 1
        elif (not true_any) and pred_any: c_fp += 1
        elif true_any and (not pred_any): c_fn += 1
        else: c_tn += 1

    return {
        "n_clips": len(records),
        "error_keys": keys,
        "per_error": per_error,
        "micro": _prf(micro_tp, micro_fp, micro_fn, micro_tn),
        "macro": macro,
        "clip_level_detection": _prf(c_tp, c_fp, c_fn, c_tn),
    }


def _prf(tp, fp, fn, tn):
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    acc = (tp + tn) / (tp + fp + fn + tn) if (tp + fp + fn + tn) else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4), "accuracy": round(acc, 4)}


# ============================================================
# 2) 종목별 자동 예측기 (clip -> 예측 오류 집합)
# ============================================================
def predict_errors_dumbbell(json_path):
    """덤벨컬 3D JSON을 규칙 시스템으로 돌려 '예측된 오류(flag key)' 집합 반환."""
    sys.path.insert(0, os.path.join(AI_MODELS_DIR, "Feedback_Dumbbell"))
    from label_curl_3d import (
        normalize_pts, angle_3d, classify_phase, count_reps,
        compute_features, compute_flags, build_rep_summaries, PREFIX,
    )

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    frames = data.get("frames", [])
    if not frames:
        return set()

    pts_seq = [normalize_pts(fr.get("pts", {})) for fr in frames]
    S, E, W = PREFIX + "Shoulder", PREFIX + "Elbow", PREFIX + "Wrist"
    angles = []
    for pts in pts_seq:
        if S in pts and E in pts and W in pts:
            angles.append(angle_3d(pts[S], pts[E], pts[W]))
        else:
            angles.append(None)
    phases = [classify_phase(a) for a in angles]
    rep_ids = count_reps(phases)

    ref_idx = next((i for i, ph in enumerate(phases) if ph == "EXT"), 0)
    ref_pts = pts_seq[ref_idx]

    predicted = set()
    all_feats, all_flags = [], []
    for i in range(len(frames)):
        feats = compute_features(pts_seq[i], ref_pts, side=PREFIX)
        flags = compute_flags(feats, phases[i])
        all_feats.append(feats)
        all_flags.append(flags)
        # flag가 False면 그 프레임에 해당 오류가 '검출'된 것
        for k, v in flags.items():
            if v is False:
                predicted.add(k)

    # ROM 오류는 rep 단위로 판정됨
    try:
        reps = build_rep_summaries(rep_ids, angles, all_feats)
        for r in reps:
            if getattr(r, "rom_ok", None) is False:
                predicted.add("rom_ok")
    except Exception:
        pass

    return predicted


PREDICTORS = {
    "dumbbell_curl": predict_errors_dumbbell,
    # squat / side_lunge: npy 로더가 달라 자동화 미구현.
    # 매니페스트에 pred_errors를 직접 넣어 평가하거나, inference_*.py 출력 CSV를 연결해 확장.
}


# ============================================================
# 3) 실행 / 리포트
# ============================================================
def run(manifest_path):
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    exercise = manifest.get("exercise", "dumbbell_curl")
    clips = manifest.get("clips", [])
    predictor = PREDICTORS.get(exercise)

    records = []
    for c in clips:
        true_errors = list(c.get("true_errors", []))
        if "pred_errors" in c:
            pred_errors = list(c["pred_errors"])
        elif predictor is not None:
            clip_path = c["clip"]
            if not os.path.isabs(clip_path):
                clip_path = os.path.join(os.path.dirname(os.path.abspath(manifest_path)), clip_path)
            try:
                pred_errors = sorted(predictor(clip_path))
            except Exception as e:
                print(f"[WARN] 예측 실패: {c.get('clip')} -> {e}")
                pred_errors = []
        else:
            print(f"[WARN] '{exercise}' 자동 예측기가 없습니다. pred_errors를 매니페스트에 직접 넣어주세요: {c.get('clip')}")
            pred_errors = []
        records.append({"clip": c.get("clip"), "true_errors": true_errors, "pred_errors": pred_errors})

    metrics = compute_metrics(records, EXERCISE_ERROR_KEYS.get(exercise))
    print_report(exercise, metrics)

    out_path = os.path.join(SCRIPT_DIR, "results",
                            f"posture_eval_{exercise}.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"exercise": exercise, "records": records, "metrics": metrics},
                  f, ensure_ascii=False, indent=2)
    print(f"\n[저장] {out_path}")
    return metrics


def print_report(exercise, m):
    print("=" * 64)
    print(f"  자세 피드백 정량 평가 - {exercise}  (clips={m['n_clips']})")
    print("=" * 64)
    print(f"\n{'오류 항목':<24}{'P':>8}{'R':>8}{'F1':>8}{'TP':>5}{'FP':>5}{'FN':>5}")
    print("-" * 64)
    for k in m["error_keys"]:
        v = m["per_error"][k]
        print(f"{k:<24}{v['precision']:>8.2f}{v['recall']:>8.2f}{v['f1']:>8.2f}"
              f"{v['tp']:>5}{v['fp']:>5}{v['fn']:>5}")
    print("-" * 64)
    mi, ma = m["micro"], m["macro"]
    cl = m["clip_level_detection"]
    print(f"{'micro 평균':<24}{mi['precision']:>8.2f}{mi['recall']:>8.2f}{mi['f1']:>8.2f}")
    print(f"{'macro 평균':<24}{ma['precision']:>8.2f}{ma['recall']:>8.2f}{ma['f1']:>8.2f}")
    print(f"{'클립단위 오류검출':<22}{cl['precision']:>8.2f}{cl['recall']:>8.2f}{cl['f1']:>8.2f}")


def self_test():
    """데이터 없이 메트릭 엔진 동작 확인."""
    print("[SELF-TEST] 합성 데이터로 메트릭 엔진 검증\n")
    records = [
        {"true_errors": ["elbow_fixed", "no_shrug"], "pred_errors": ["elbow_fixed"]},          # no_shrug 놓침(FN)
        {"true_errors": [], "pred_errors": ["wrist_neutral"]},                                  # 헛알람(FP)
        {"true_errors": ["spine_neutral"], "pred_errors": ["spine_neutral"]},                   # 정확(TP)
        {"true_errors": [], "pred_errors": []},                                                 # 정상 정확(TN)
    ]
    m = compute_metrics(records, EXERCISE_ERROR_KEYS["dumbbell_curl"])
    print_report("dumbbell_curl(self-test)", m)
    # 기대: elbow_fixed P=1 R=1 / no_shrug R=0 / wrist_neutral P=0(FP) / spine_neutral P=1 R=1
    assert m["per_error"]["elbow_fixed"]["tp"] == 1
    assert m["per_error"]["no_shrug"]["fn"] == 1
    assert m["per_error"]["wrist_neutral"]["fp"] == 1
    print("\n[SELF-TEST] 통과 (PASS)")


def main():
    ap = argparse.ArgumentParser(description="자세 피드백 정량 평가 (precision/recall)")
    ap.add_argument("--manifest", help="정답 매니페스트 JSON 경로")
    ap.add_argument("--self-test", action="store_true", help="합성 데이터로 엔진 검증")
    args = ap.parse_args()

    if args.self_test:
        self_test()
    elif args.manifest:
        run(args.manifest)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
