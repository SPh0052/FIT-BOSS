"""
자세 정확도 기반 피드백 추론

입력: 3D JSON 파일 1개
출력:
  - 프레임별 labels CSV (규칙 플래그 + accuracy_score)
  - rep별 summary CSV (평균/최고 정확도)
  - 콘솔에 한국어 피드백 출력

정확도 계산 (100점 만점, 감점 방식):
  - spine_tilt (상체 반동): -35점
  - elbow_drift (팔꿈치 흔들림): -25점
  - shoulder_hike (어깨 올라감): -20점
  - wrist_angle (손목 꺾임): -12점
  - rom (가동 범위 부족): -8점

사용법:
  python inference_curl_3d.py <input_3d.json>
"""
import json
import math
import csv
import os
import sys
import numpy as np

from label_curl_3d import (
    normalize_pts, angle_3d, dist3,
    classify_phase, count_reps,
    compute_features, compute_flags, build_rep_summaries,
    SIDE, EXTENDED_THRESH, CURLED_THRESH,
    ELBOW_DRIFT_MAX, SHOULDER_HIKE_MAX, WRIST_NEUTRAL_MIN, SPINE_TILT_MAX,
    ROM_MAX_FLEX_BAD, ROM_MAX_EXT_BAD,
)

PREFIX = "R" if SIDE == "Right" else "L"

# =============================
# 정확도 감점 가중치
# =============================
ACCURACY_PENALTIES = {
    "spine_tilt": 35,      # 상체 반동
    "elbow_drift": 25,     # 팔꿈치 흔들림
    "shoulder_hike": 20,   # 어깨 올라감
    "wrist_angle": 12,     # 손목 꺾임
    "rom": 8,              # 가동 범위 부족
}


def calculate_accuracy(feat_dict: dict, phase: str, elbow_angle: float) -> tuple:
    """
    자세 정확도 계산 (0-100점)

    Returns:
        (accuracy_score, penalties_dict, error_list)
    """
    score = 100
    penalties = {}
    errors = []

    # 1. 상체 반동 (spine_tilt) - CURL 단계에서만 체크
    spine_tilt = feat_dict.get("spine_tilt")
    if spine_tilt is not None and phase == "CURL":
        if spine_tilt > SPINE_TILT_MAX:
            penalties["spine_tilt"] = ACCURACY_PENALTIES["spine_tilt"]
            errors.append("spine_tilt")

    # 2. 팔꿈치 흔들림 (elbow_drift)
    elbow_drift = feat_dict.get("elbow_drift")
    if elbow_drift is not None and elbow_drift > ELBOW_DRIFT_MAX:
        penalties["elbow_drift"] = ACCURACY_PENALTIES["elbow_drift"]
        errors.append("elbow_drift")

    # 3. 어깨 올라감 (shoulder_hike)
    shoulder_hike = feat_dict.get("shoulder_hike")
    if shoulder_hike is not None and shoulder_hike > SHOULDER_HIKE_MAX:
        penalties["shoulder_hike"] = ACCURACY_PENALTIES["shoulder_hike"]
        errors.append("shoulder_hike")

    # 4. 손목 꺾임 (wrist_angle)
    wrist_angle = feat_dict.get("wrist_angle")
    if wrist_angle is not None and wrist_angle < WRIST_NEUTRAL_MIN:
        penalties["wrist_angle"] = ACCURACY_PENALTIES["wrist_angle"]
        errors.append("wrist_angle")

    # 5. 가동 범위 부족 (ROM)
    if elbow_angle is not None:
        if phase == "CURL" and elbow_angle > ROM_MAX_FLEX_BAD:
            penalties["rom"] = ACCURACY_PENALTIES["rom"]
            errors.append("rom")
        elif phase == "EXT" and elbow_angle < ROM_MAX_EXT_BAD:
            penalties["rom"] = ACCURACY_PENALTIES["rom"]
            errors.append("rom")

    # 최종 점수 계산
    total_penalty = sum(penalties.values())
    score = max(0, 100 - total_penalty)

    return score, penalties, errors


# =============================
# 한국어 피드백 생성
# =============================
# 오류 우선순위 (가중치 기반)
ERROR_PRIORITY = {
    "spine_tilt": (1, 35, "상체가 뒤로 젖혀지며 반동을 사용합니다."),
    "elbow_drift": (2, 25, "팔꿈치가 고정되지 않고 앞뒤로 움직입니다."),
    "shoulder_hike": (3, 20, "무게를 들 때 어깨가 올라갑니다."),
    "wrist_angle": (4, 12, "손목이 중립을 벗어나 꺾여 있습니다."),
    "rom": (5, 8, "팔을 끝까지 접거나 펴지 않습니다."),
}


def generate_feedback(rep_summaries, all_feats, all_flags, all_accuracy, phases, rep_ids):
    """rep별 한국어 피드백 문자열 리스트 (우선순위 최상위 1개만)"""
    feedback_lines = []

    total_reps = max(rep_ids) if rep_ids else 0
    feedback_lines.append(f"총 {total_reps}회 반복 감지")
    feedback_lines.append("")

    for rid, r in sorted(rep_summaries.items()):
        msgs = []

        # Rep의 프레임들
        rep_frames = [i for i, rid2 in enumerate(rep_ids) if rid2 == rid]

        # Rep 평균/최고 정확도 계산
        rep_accuracies = [all_accuracy[i][0] for i in rep_frames if all_accuracy[i][0] is not None]
        avg_acc = sum(rep_accuracies) // len(rep_accuracies) if rep_accuracies else 100
        max_acc = max(rep_accuracies) if rep_accuracies else 100

        msgs.append(f"[Rep {rid}] 정확도: {avg_acc}점 (최고: {max_acc}점) | 각도: {r.min_angle:.0f}° ~ {r.max_angle:.0f}°")

        # 오류 후보 수집 (우선순위, 감점, 메시지)
        error_candidates = []

        # 1. spine_tilt (상체 반동) - 프레임별로 체크
        spine_tilt_violations = 0
        for i in rep_frames:
            if phases[i] == "CURL" and all_feats[i].get("spine_tilt"):
                if all_feats[i]["spine_tilt"] > SPINE_TILT_MAX:
                    spine_tilt_violations += 1

        if spine_tilt_violations > 0:
            priority, penalty, msg = ERROR_PRIORITY["spine_tilt"]
            error_candidates.append((priority, penalty, f"  - {msg} (-{penalty}점)"))

        # 2. elbow_drift (팔꿈치 흔들림)
        if r.elbow_drift_max and r.elbow_drift_max > ELBOW_DRIFT_MAX:
            priority, penalty, msg = ERROR_PRIORITY["elbow_drift"]
            error_candidates.append((priority, penalty, f"  - {msg} (-{penalty}점)"))

        # 3. shoulder_hike (어깨 으쓱)
        if r.shoulder_hike_max and r.shoulder_hike_max > SHOULDER_HIKE_MAX:
            priority, penalty, msg = ERROR_PRIORITY["shoulder_hike"]
            error_candidates.append((priority, penalty, f"  - {msg} (-{penalty}점)"))

        # 4. wrist_angle (손목 꺾임)
        if r.wrist_angle_min and r.wrist_angle_min < WRIST_NEUTRAL_MIN:
            priority, penalty, msg = ERROR_PRIORITY["wrist_angle"]
            error_candidates.append((priority, penalty, f"  - {msg} (-{penalty}점)"))

        # 5. ROM (가동범위 부족)
        if r.rom_ok is False:
            priority, penalty, msg = ERROR_PRIORITY["rom"]
            details = []
            if r.min_angle and r.min_angle > ROM_MAX_FLEX_BAD:
                details.append(f"수축 부족: 최소 {r.min_angle:.0f}°")
            if r.max_angle and r.max_angle < ROM_MAX_EXT_BAD:
                details.append(f"이완 부족: 최대 {r.max_angle:.0f}°")
            if details:
                error_candidates.append((priority, penalty, f"  - {msg} ({', '.join(details)}) (-{penalty}점)"))
            else:
                error_candidates.append((priority, penalty, f"  - {msg} (-{penalty}점)"))

        # 우선순위가 가장 높은(숫자가 작은) 오류 하나만 선택
        if error_candidates:
            error_candidates.sort(key=lambda x: x[0])  # priority 기준 정렬
            msgs.append(error_candidates[0][2])  # 최우선 메시지만 추가
        else:
            msgs.append("  완벽한 자세!")

        feedback_lines.extend(msgs)
        feedback_lines.append("")

    return feedback_lines


# =============================
# 메인
# =============================
def main(input_json: str, out_frame_csv: str, out_rep_csv: str):
    # JSON 로드
    with open(input_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    frames = data.get("frames", [])
    if not frames:
        raise ValueError("frames가 비어있습니다.")

    # 1) pts, angles, phases, reps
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

    # 2) ref 자세
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "EXT":
            ref_idx = i
            break
    ref_pts = pts_seq[ref_idx]

    # 3) 프레임별 features, flags, accuracy
    all_feats = []
    all_flags = []
    all_accuracy = []  # (score, penalties, errors)

    for i in range(len(frames)):
        feats = compute_features(pts_seq[i], ref_pts, side=PREFIX)
        flags = compute_flags(feats, phases[i])
        all_feats.append(feats)
        all_flags.append(flags)

        # 정확도 계산
        feat_dict = {
            "elbow_drift": feats["elbow_drift"],
            "shoulder_hike": feats["shoulder_hike"],
            "wrist_angle": feats["wrist_angle"],
            "spine_tilt": feats["spine_tilt"],
        }
        score, penalties, errors = calculate_accuracy(feat_dict, phases[i], angles[i])
        all_accuracy.append((score, penalties, errors))

    # 4) rep summary
    rep_map = build_rep_summaries(rep_ids, angles, all_feats)

    # 5) frame CSV
    frame_rows = []
    for i in range(len(frames)):
        fe = all_feats[i]
        fl = all_flags[i]
        acc_score, acc_penalties, acc_errors = all_accuracy[i]
        frame_rows.append({
            "frame_idx": i,
            "elbow_angle": "" if angles[i] is None else round(angles[i], 3),
            "phase": phases[i],
            "rep_id": rep_ids[i],
            "elbow_drift": "" if fe["elbow_drift"] is None else round(fe["elbow_drift"], 4),
            "shoulder_hike": "" if fe["shoulder_hike"] is None else round(fe["shoulder_hike"], 4),
            "upper_arm_swing_angle": "" if fe["upper_arm_swing_angle"] is None else round(fe["upper_arm_swing_angle"], 3),
            "wrist_angle": "" if fe["wrist_angle"] is None else round(fe["wrist_angle"], 3),
            "spine_tilt": "" if fe["spine_tilt"] is None else round(fe["spine_tilt"], 4),
            "torso_sway": "" if fe["torso_sway"] is None else round(fe["torso_sway"], 4),
            "elbow_fixed": "" if fl["elbow_fixed"] is None else int(fl["elbow_fixed"]),
            "wrist_neutral": "" if fl["wrist_neutral"] is None else int(fl["wrist_neutral"]),
            "spine_neutral": "" if fl["spine_neutral"] is None else int(fl["spine_neutral"]),
            "no_shrug": "" if fl["no_shrug"] is None else int(fl["no_shrug"]),
            "accuracy_score": acc_score,
            "errors": ",".join(acc_errors) if acc_errors else "",
        })

    frame_fields = list(frame_rows[0].keys())
    with open(out_frame_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=frame_fields)
        w.writeheader()
        w.writerows(frame_rows)

    # 6) rep CSV - 각 Rep의 평균/최고 정확도 계산
    rep_rows = []
    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        rep_frames = [i for i, rid2 in enumerate(rep_ids) if rid2 == rid]

        # Rep의 정확도 통계
        rep_accuracies = [all_accuracy[i][0] for i in rep_frames]
        avg_accuracy = sum(rep_accuracies) // len(rep_accuracies) if rep_accuracies else 100
        max_accuracy = max(rep_accuracies) if rep_accuracies else 100
        min_accuracy = min(rep_accuracies) if rep_accuracies else 100

        rep_rows.append({
            "rep_id": r.rep_id,
            "frame_count": len(r.frames),
            "min_angle": "" if r.min_angle is None else round(r.min_angle, 3),
            "max_angle": "" if r.max_angle is None else round(r.max_angle, 3),
            "elbow_drift_max": "" if r.elbow_drift_max is None else round(r.elbow_drift_max, 4),
            "shoulder_hike_max": "" if r.shoulder_hike_max is None else round(r.shoulder_hike_max, 4),
            "wrist_angle_min": "" if r.wrist_angle_min is None else round(r.wrist_angle_min, 3),
            "torso_sway_max": "" if r.torso_sway_max is None else round(r.torso_sway_max, 4),
            "rom_ok": "" if r.rom_ok is None else int(r.rom_ok),
            "avg_accuracy": avg_accuracy,
            "max_accuracy": max_accuracy,
            "min_accuracy": min_accuracy,
        })

    rep_fields = list(rep_rows[0].keys()) if rep_rows else [
        "rep_id", "frame_count", "min_angle", "max_angle",
        "elbow_drift_max", "shoulder_hike_max", "wrist_angle_min", "torso_sway_max",
        "rom_ok", "avg_accuracy", "max_accuracy", "min_accuracy",
    ]
    with open(out_rep_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rep_fields)
        w.writeheader()
        w.writerows(rep_rows)

    print(f"[OK] Frame labels: {out_frame_csv}")
    print(f"[OK] Rep summary : {out_rep_csv}")

    # 7) 한국어 피드백 출력
    print("\n" + "="*50)
    print("  덤벨 컬 자세 피드백")
    print("="*50)

    # 전체 세트 평균 정확도 (각 Rep의 최고 정확도 사용)
    all_rep_max_accuracies = [max([all_accuracy[i][0] for i in [j for j, rid2 in enumerate(rep_ids) if rid2 == rid]])
                              for rid in sorted(rep_map.keys())]
    set_avg_accuracy = sum(all_rep_max_accuracies) // len(all_rep_max_accuracies) if all_rep_max_accuracies else 100
    print(f"\n세트 평균 정확도: {set_avg_accuracy}점 (각 Rep 최고점 기준)")

    fb = generate_feedback(rep_map, all_feats, all_flags, all_accuracy, phases, rep_ids)
    for line in fb:
        print(line)

    # 최종 결과 반환 (다른 모듈에서 사용 가능)
    return {
        "total_reps": max(rep_ids) if rep_ids else 0,
        "set_avg_accuracy": set_avg_accuracy,
        "rep_accuracies": [{"rep_id": rid, "max_accuracy": max([all_accuracy[i][0] for i in [j for j, rid2 in enumerate(rep_ids) if rid2 == rid]])}
                          for rid in sorted(rep_map.keys())],
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python inference_curl_3d.py <input_3d.json>")
        sys.exit(1)

    input_json = sys.argv[1]
    base = os.path.splitext(os.path.basename(input_json))[0]

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    out_frame = os.path.join(out_dir, f"labels_{base}_hybrid.csv")
    out_rep = os.path.join(out_dir, f"rep_{base}_hybrid.csv")

    main(input_json, out_frame, out_rep)
