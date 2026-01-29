<template>
  <div class="download-page">
    <nav class="navbar px-4 py-3">
      <button @click="$router.push('/lobby')" class="btn btn-outline-light rounded-pill px-4">
        ← Back to Lobby
      </button>
    </nav>

    <div class="container d-flex flex-column justify-content-center align-items-center h-100 pb-5">
      
      <div class="card glass-card text-center p-5 animate-fade-up">
        <div class="mb-4 display-1">💾</div>
        
        <h1 class="fw-bold text-white mb-3">Game Client Download</h1>
        <p class="text-white-50 fs-5 mb-5">
          FIT-BOSS를 플레이하려면 전용 클라이언트 설치가 필요합니다.<br>
          설치 후 <strong>[Game Start]</strong> 버튼을 다시 눌러주세요!
        </p>

        <a href="/FitBoss_Setup.exe" download class="btn btn-download btn-lg px-5 py-3 rounded-pill fw-bold mb-4">
          <span class="me-2">📥</span> Windows 버전 다운로드
        </a>
        
        <p class="small text-white-50 mb-0">
          * 현재 Windows OS만 지원합니다. (v1.0.0)
        </p>
      </div>

      <div class="row g-4 mt-4 w-75 animate-fade-up delay-1">
        <div class="col-md-4">
          <div class="step-card text-center p-3">
            <div class="step-num">1</div>
            <h5 class="fw-bold text-white mt-2">다운로드</h5>
            <p class="small text-white-50">설치 파일(.exe)을<br>다운로드합니다.</p>
          </div>
        </div>
        <div class="col-md-4">
          <div class="step-card text-center p-3">
            <div class="step-num">2</div>
            <h5 class="fw-bold text-white mt-2">설치 및 등록</h5>
            <p class="small text-white-50">파일을 실행하여<br>게임을 설치합니다.</p>
          </div>
        </div>
        <div class="col-md-4">
          <div class="step-card text-center p-3">
            <div class="step-num">3</div>
            <h5 class="fw-bold text-white mt-2">게임 시작</h5>
            <p class="small text-white-50">웹페이지로 돌아와<br>Start 버튼 클릭!</p>
          </div>
        </div>
      </div>

    </div>
  </div>
</template>

<script setup>
import { useRouter } from 'vue-router';
const router = useRouter();
// 특별한 로직 없이, a 태그의 href="/FitBoss_Setup.exe"가 public 폴더의 파일을 다운로드하게 합니다.
</script>

<style scoped>
.download-page {
  min-height: 100vh;
  /* 로비와 동일한 배경톤 유지 */
  background: linear-gradient(135deg, #1e3c72 0%, #2a5298 50%, #111 100%);
  color: white;
}

.glass-card {
  background: rgba(255, 255, 255, 0.1);
  backdrop-filter: blur(20px);
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 24px;
  max-width: 600px;
  width: 100%;
  box-shadow: 0 15px 35px rgba(0,0,0,0.3);
}

.btn-download {
  background: linear-gradient(90deg, #00b09b, #96c93d);
  border: none;
  color: white;
  transition: transform 0.2s, box-shadow 0.2s;
}

.btn-download:hover {
  transform: scale(1.05);
  box-shadow: 0 0 20px rgba(150, 201, 61, 0.6);
  color: white;
}

/* 하단 단계 카드 */
.step-card {
  background: rgba(0,0,0,0.3);
  border-radius: 15px;
  border: 1px solid rgba(255,255,255,0.05);
}

.step-num {
  width: 30px; height: 30px;
  background: #fff; color: #333;
  border-radius: 50%;
  font-weight: bold;
  display: flex; align-items: center; justify-content: center;
  margin: 0 auto;
}

/* 애니메이션 */
.animate-fade-up {
  animation: fadeUp 0.8s ease-out forwards;
  opacity: 0;
  transform: translateY(20px);
}
.delay-1 { animation-delay: 0.3s; }

@keyframes fadeUp {
  to { opacity: 1; transform: translateY(0); }
}
</style>