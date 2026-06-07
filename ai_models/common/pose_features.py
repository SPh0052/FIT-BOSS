"""
자세 측정 정확도 개선 유틸 (2D 카메라 한계 완화)

배경
----
뎁스 카메라(RealSense, 실측 z) → 2D 웹캠(MediaPipe, 추정 z) 전환 후
깊이(z) 정보가 부정확해져 자세 판정이 흔들렸다. 이를 완화하기 위한 4가지 도구:

1. world_z_joints()      : MediaPipe pose_world_landmarks(미터 단위 z) 사용
                           - 기존 정규화 z(hip 상대값)보다 RealSense 분포에 가까움
2. limb_normalize()      : 거리 피처를 '사지 길이'로 나눠 체형 무관화
                           - 16명 데이터로 튜닝한 고정 임계값의 체형 편향 완화
3. visibility_ok()       : 신뢰도 낮은(가려진) 관절이 핵심이면 판정 스킵 → 오탐 감소
4. OneEuroFilter         : 좌표 시간 평활 → 빠른 동작 시 튐(jitter) 억제

모두 기존 파이프라인에 '추가'로 적용 가능하도록 순수 함수/클래스로 작성.
"""
import math
import numpy as np


# ============================================================
# 1) world_landmarks(미터 z) 사용
# ============================================================
def world_z_joints(pose_result):
    """
    camera.PoseExtractor 결과에서 미터 단위 3D 관절을 반환.

    기존 코드는 정규화 landmark의 z(hip 기준 상대값, 부정확)를 썼다.
    MediaPipe는 pose_world_landmarks(미터 단위 추정 3D)도 제공하므로 이를 우선 사용한다.

    Args:
        pose_result: PoseExtractor.get_frame() 결과 dict
                     ('world_landmarks' 키: (33,3) 미터 단위, 없으면 None)
    Returns:
        (33, 3) numpy array (미터) 또는 None
    """
    wl = pose_result.get("world_landmarks")
    if wl is None:
        return None
    return np.asarray(wl, dtype=np.float32)


# ============================================================
# 2) 사지 길이 정규화 (체형 무관 임계값)
# ============================================================
def limb_length(joints, idx_a, idx_b):
    """두 관절 사이 거리(스칼라). joints: (N,3)."""
    return float(np.linalg.norm(joints[idx_a] - joints[idx_b]))


def reference_scale(joints, pairs):
    """
    여러 뼈 길이의 중앙값을 사용자 체형 스케일로 사용 (이상치에 강함).

    Args:
        joints: (N,3)
        pairs: [(a,b), ...] 길이를 잴 관절쌍 (예: 어깨-팔꿈치, 팔꿈치-손목)
    Returns:
        스케일(float). 계산 불가 시 1.0
    """
    lens = [limb_length(joints, a, b) for a, b in pairs]
    lens = [l for l in lens if l > 1e-6]
    return float(np.median(lens)) if lens else 1.0


def limb_normalize(distance, scale):
    """거리 피처를 체형 스케일로 나눠 비율화. scale=0이면 원값 반환."""
    return distance / scale if scale > 1e-6 else distance


# ============================================================
# 3) visibility 게이팅
# ============================================================
def visibility_ok(visibilities, required_idx, thresh=0.5):
    """
    핵심 관절들이 충분히 보이는지 확인.

    Args:
        visibilities: (N,) 관절별 visibility (MediaPipe landmark.visibility)
        required_idx: 이 판정에 꼭 필요한 관절 인덱스 목록
        thresh: 최소 visibility
    Returns:
        bool — 모두 thresh 이상이면 True
    """
    if visibilities is None:
        return True  # 정보 없으면 통과 (보수적으로 판정은 진행)
    return all(visibilities[i] >= thresh for i in required_idx)


# ============================================================
# 4) One-Euro Filter (좌표 시간 평활)
# ============================================================
class OneEuroFilter:
    """
    One-Euro Filter (Casiez et al. 2012).
    느릴 땐 지터를 강하게 줄이고, 빠를 땐 지연을 줄이는 적응형 저역통과 필터.
    관절 좌표 배열에 프레임마다 적용해 튐을 억제한다.
    """
    def __init__(self, freq=30.0, min_cutoff=1.0, beta=0.007, d_cutoff=1.0):
        self.freq = freq
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x_prev = None
        self._dx_prev = None

    @staticmethod
    def _alpha(cutoff, freq):
        tau = 1.0 / (2 * math.pi * cutoff)
        te = 1.0 / freq
        return 1.0 / (1.0 + tau / te)

    def __call__(self, x):
        x = np.asarray(x, dtype=np.float32)
        if self._x_prev is None:
            self._x_prev = x
            self._dx_prev = np.zeros_like(x)
            return x
        dx = (x - self._x_prev) * self.freq
        a_d = self._alpha(self.d_cutoff, self.freq)
        dx_hat = a_d * dx + (1 - a_d) * self._dx_prev
        cutoff = self.min_cutoff + self.beta * np.abs(dx_hat)
        a = self._alpha(cutoff, self.freq)
        x_hat = a * x + (1 - a) * self._x_prev
        self._x_prev = x_hat
        self._dx_prev = dx_hat
        return x_hat

    def reset(self):
        self._x_prev = None
        self._dx_prev = None


# ============================================================
# 자체 검증
# ============================================================
if __name__ == "__main__":
    # limb_normalize: 팔 긴 사람/짧은 사람이 같은 '비율' 오류면 같은 값이 나와야
    short = {"elbow_drift": 3.0, "scale": 30.0}   # 상완 30
    tall = {"elbow_drift": 4.0, "scale": 40.0}    # 상완 40 (체형 큼)
    rs, rt = limb_normalize(3.0, 30.0), limb_normalize(4.0, 40.0)
    assert abs(rs - rt) < 1e-6, "체형 정규화 실패"
    print(f"limb_normalize OK: {rs:.4f} == {rt:.4f} (체형 달라도 동일 비율)")

    # visibility
    vis = np.array([0.9, 0.9, 0.2])
    assert visibility_ok(vis, [0, 1]) is True
    assert visibility_ok(vis, [0, 2]) is False
    print("visibility_ok OK")

    # One-Euro: 노이즈 낀 정지 신호를 평활하면 분산이 줄어야
    rng = np.random.default_rng(0)
    f = OneEuroFilter(freq=30, min_cutoff=1.0, beta=0.0)
    raw = 5.0 + rng.normal(0, 0.5, size=200)
    filt = np.array([f(np.array([v]))[0] for v in raw])
    assert filt[50:].std() < raw[50:].std(), "평활 실패"
    print(f"OneEuroFilter OK: std {raw[50:].std():.3f} -> {filt[50:].std():.3f}")
    print("\n[SELF-TEST] 통과 (PASS)")
