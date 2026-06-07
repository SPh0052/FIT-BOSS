# temp_run/ — 이두근 EMG 예측 모델 실험 ("motion" 버전)

inhoo가 직접 구현·평가한 **pose→EMG 예측 모델("motion" 버전)** 실험 영역.
(제품에 최종 탑재된 것은 `projects/덤벨컬모델_경량화_ai모델/`의 "3d" 버전이며, 이 폴더는 별도 실험 라인이다.)

## 핵심 자산

| 파일 | 내용 |
|------|------|
| `train_bicep_motion.py` | 모델 학습 (입력: `../projects/덤벨컬_이두박근_데이터셋/raw`) |
| `extract_bicep_motion.py` | 관절 → 45차원 피처 추출 |
| `evaluate_bicep_motion.py` | 검증 → `eval_results_motion.json` 생성 |
| `best_bicep_motion.pth` / `final_bicep_motion.pth` | 학습된 가중치 |
| `eval_results_motion.json` | **평가 결과 (R²=0.60, Pearson r=0.80, Peak r=0.47)** |
| `personalize_bicep_motion.py` / `prepare_personal_data.py` | 개인화 실험 |
| `compare_models*.py` | 일반/개인 모델 비교 (시간지연 허용 최대상관) |

## 정리 내역 (2026)

- 이 폴더에 있던 1,439개 중복 JSON(`only_3d_441_472/`)은 `Feedback_Dumbbell/`과 동일하여 제거함.
- 일부 라벨링 스크립트(`label_curl_3d.py` 등)는 `Feedback_Dumbbell/`의 사본이므로 그쪽이 정본(canonical).
