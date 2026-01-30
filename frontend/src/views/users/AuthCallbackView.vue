<!-- AuthCallbackView.vue -->
<template>
 
</template>

<script setup>
import { onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import axios from 'axios';
import Swal from 'sweetalert2';

const route = useRoute();
const router = useRouter();

onMounted(async () => {
  // 1. URL에서 'code' 파라미터 추출 (예: ?code=4/0Afge...)
  const authCode = route.query.code;

  if (!authCode) {
    await Swal.fire({
      icon: 'error',
      title: '잘못된 접근',
      text: '다시 로그인해주세요.'
    });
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
      router.replace('/onboarding');
    } else {
      // 정보가 다 있으면 -> 메인 로비로
      router.replace('/lobby');
    }

  } catch (error) {
    console.error("소셜 로그인 실패:", error);
    await Swal.fire({
      icon: 'error',
      title: '로그인 실패',
      text: '로그인 처리에 실패했습니다. 다시 시도해주세요.'
    });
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