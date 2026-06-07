# archive/ — 보존용 실험·디버그 스크립트

제품(`realtime/`)이 사용하지 않는 **일회성 디버그/실험 스크립트**를 라이브 코드와 분리해 보존한 곳.
삭제하지 않고 옮겨만 둔 이유는, 트러블슈팅 과정의 기록 가치가 있기 때문이다.

## dumbbell_debug_scripts/

덤벨컬 EMG 예측의 "0으로 쏠림(mode collapse)" 문제를 추적·해결하던 스크립트들.

| 파일 | 용도 |
|------|------|
| `fundamental_fix.py` | 근본 원인 분석 + Dynamic Range Expansion / Peak-Aware 후처리 시도 |
| `fix_general_model.py` | 일반 모델 출력 보정 실험 |
| `apply_fix.py` | 수정안 적용 테스트 |
| `debug_model_prediction.py` | 모델 예측값 디버깅 |
| `improved_calibration.py` | 캘리브레이션 개선 실험 |
| `final_comparison.py` | 일반/개인 모델 최종 비교 |
| `*.png` | 위 실험 결과 시각화 |

> 필요 없어지면 이 폴더째 삭제해도 제품 동작에는 영향 없음.
