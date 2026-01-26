<!-- AuthCallbackView.vue -->
<template>
  <div class="callback-page d-flex flex-column align-items-center justify-content-center text-white">
    <div class="spinner-border text-light mb-4" role="status" style="width: 3rem; height: 3rem;">
      <span class="visually-hidden">Loading...</span>
    </div>

    <h2 class="fw-bold animate-pulse">로그인 처리 중입니다...</h2>
    <p class="opacity-75">잠시만 기다려주세요.</p>
  </div>
</template>

<script setup>
import { onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import axios from 'axios';

const route = useRoute();
const router = useRouter();

onMounted(async () => {
  // 1. URL에서 'code' 파라미터 추출 (예: ?code=4/0Afge...)
  const authCode = route.query.code;

  if (!authCode) {
    alert("잘못된 접근입니다.");
    router.replace('/'); // 코드가 없으면 로그인 화면으로 튕겨냄
    return;
  }

  try {
    // 2. 백엔드로 code 전송하여 토큰 요청
    // (VITE_API_BASE_URL은 .env에 설정된 http://localhost:8000/api/v1 등)
    const response = await axios.post(`${import.meta.env.VITE_API_BASE_URL}/auth/google`, {
      code: authCode
    });

    // 3. 백엔드 응답 데이터 분해
    const { access_token, refresh_token, needs_profile_setup } = response.data;
    
    // 4. 토큰을 로컬 스토리지에 저장 (브라우저 껐다 켜도 유지)
    localStorage.setItem('accessToken', access_token);
    localStorage.setItem('refreshToken', refresh_token);

    // 5. 상태에 따른 페이지 이동
    if (needs_profile_setup) {
      // 키/몸무게 정보가 없으면 -> 온보딩 페이지로
      console.log("추가 정보 입력 필요");
      router.replace('/onboarding');
    } else {
      // 정보가 다 있으면 -> 메인 로비로
      console.log("로그인 성공");
      router.replace('/lobby');
    }

  } catch (error) {
    console.error("소셜 로그인 실패:", error);
    alert("로그인 처리에 실패했습니다. 다시 시도해주세요.");
    router.replace('/'); // 실패 시 로그인 화면으로 복귀
  }
});
</script>

<style scoped>
/* 로그인 페이지와 자연스럽게 이어지도록 비슷한 배경 적용 */
.callback-page {
  height: 100vh;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
}

/* 텍스트가 깜빡이는 애니메이션 */
@keyframes pulse {
  0% { opacity: 1; }
  50% { opacity: 0.5; }
  100% { opacity: 1; }
}

.animate-pulse {
  animation: pulse 1.5s infinite ease-in-out;
}
</style>