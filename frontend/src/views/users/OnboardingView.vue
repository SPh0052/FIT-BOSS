<!-- OnboardingView.vue -->
<template>
  <div class="onboarding-page d-flex align-items-center justify-content-center">
    <div class="card game-card shadow-lg p-4 animate-pop-in">
      <div class="card-body text-center">
        <div class="emoji-icon mb-3">🤩</div>
        
        <h2 class="card-title fw-bold mb-2">환영합니다, 미래의 챔피언!</h2>
        <p class="text-muted mb-4">당신의 피트니스 모험을 시작해볼까요?</p>

        <!-- <div class="form-group mb-3 text-start">
          <label class="form-label fw-bold small text-uppercase">히어로 닉네임</label>
          <input type="text" class="form-control game-input" placeholder="이름을 입력해주세요" v-model="profile.name">
        </div> -->

        <div class="row g-3 mb-4">
          <div class="col-12 text-start">
            <label class="form-label fw-bold small text-uppercase">성별</label>
            <select class="form-select game-input" v-model="profile.gender">
               <option value="M">남성</option>
               <option value="F">여성</option>
            </select>
          </div>

          <div class="col-6 text-start">
            <label class="form-label fw-bold small text-uppercase">신장 (cm)</label>
            <input type="number" class="form-control game-input" placeholder="175" v-model="profile.height">
          </div>

          <div class="col-6 text-start">
            <label class="form-label fw-bold small text-uppercase">체중 (kg)</label>
            <input type="number" class="form-control game-input" placeholder="70" v-model="profile.weight">
          </div>
        </div>

        <button @click="submitProfile" class="btn btn-primary w-100 game-btn py-3 fw-bold">
          ✨ 모험 시작하기! ✨
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive } from 'vue';
import { useRouter } from 'vue-router';
import axios from 'axios';

const router = useRouter();
const profile = reactive({
  name: '', // (참고: 현재 백엔드 로직상 이름 업데이트가 포함 안 되어 있다면 무시될 수 있음)
  gender: 'M',
  height: null,
  weight: null
});

const submitProfile = async () => {
  // 간단한 유효성 검사 (빈 값 방지)
  if (!profile.height || !profile.weight) {
    alert("신장과 체중을 모두 입력해주세요!");
    return;
  }

  try {
    const token = localStorage.getItem('accessToken');
    
    // [수정 완료] 백엔드 스펙에 맞게 변경
    // 1. Method: PUT -> POST
    // 2. URL: /user/profile -> /users/me/profile
    await axios.post(`${import.meta.env.VITE_API_BASE_URL}/users/me/profile`, profile, {
      headers: { Authorization: `Bearer ${token}` }
    });

    alert("설정이 완료되었습니다! 로비로 이동합니다.");
    router.push('/lobby');

  } catch (error) {
    console.error(error);
    alert("정보 저장 중 오류가 발생했습니다. 다시 시도해주세요.");
  }
};
</script>

<style scoped>
.onboarding-page {
  height: 100vh;
  /* 부드러운 파스텔톤 그라데이션 */
  background: linear-gradient(120deg, #a1c4fd 0%, #c2e9fb 100%); 
}

.game-card {
  max-width: 450px;
  width: 90%;
  border-radius: 25px;
  border: none;
  background: rgba(255, 255, 255, 0.95); /* 살짝 투명한 흰색 배경 */
}

.emoji-icon {
  font-size: 4rem;
  animation: bounce 2s infinite;
}

.game-input {
  border-radius: 12px;
  background-color: #f3f4f6;
  border: 1px solid #e5e7eb;
  padding: 12px;
  font-weight: 500;
  transition: all 0.2s;
}

.game-input:focus {
  background-color: #fff;
  border-color: #a1c4fd;
  box-shadow: 0 0 0 4px rgba(161, 196, 253, 0.3);
  outline: none;
}

.game-btn {
  background: linear-gradient(to right, #a18cd1 0%, #fbc2eb 100%); /* 보라-핑크 그라데이션 */
  border: none;
  border-radius: 50px;
  font-size: 1.1rem;
  letter-spacing: 1px;
  transition: transform 0.2s, box-shadow 0.2s;
  color: white;
  text-shadow: 0 1px 2px rgba(0,0,0,0.2);
}

.game-btn:hover {
  transform: translateY(-2px);
  filter: brightness(1.1);
  box-shadow: 0 5px 15px rgba(161, 140, 209, 0.4);
}

.game-btn:active {
  transform: translateY(0);
}

@keyframes bounce {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-10px); }
}

@keyframes popIn {
  0% { transform: scale(0.9); opacity: 0; }
  100% { transform: scale(1); opacity: 1; }
}

.animate-pop-in {
  animation: popIn 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275);
}
</style>