<!-- LobbyView.vue -->
<template>
  <div class="lobby-page">
    <nav class="navbar navbar-dark bg-transparent px-4 py-3">
      <div class="container-fluid d-flex justify-content-between align-items-center">
        <a class="navbar-brand fw-bold fst-italic fs-3 text-shadow" href="#">
          ⚡ FIT-BOSS
        </a>
        <div class="d-flex align-items-center gap-3">
          <!-- <div class="user-badge text-white px-3 py-1 rounded-pill bg-opacity-25 bg-black border border-light border-opacity-25">
            <span class="me-2">👤</span>
            <span class="fw-bold">{{ userName }}</span> 님
          </div> -->
          <button @click="handleLogout" class="btn btn-sm btn-outline-light rounded-pill px-3">
            로그아웃
          </button>
        </div>
      </div>
    </nav>

    <div class="container py-5 h-75 d-flex flex-column justify-content-center">
      <div class="row g-4 align-items-center">
        
        <div class="col-md-5 animate-slide-right">
          <div class="card profile-card text-white border-0 shadow-lg h-100">
            <div class="card-body text-center p-5">
              <div class="avatar-circle mb-4 mx-auto">
                <img src="https://api.dicebear.com/7.x/adventurer/svg?seed=Felix" alt="Avatar" width="120">
              </div>
              <h2 class="fw-bold mb-1">LV. 1 Beginner</h2>
              <p class="text-white-50 mb-4">오늘도 몬스터를 물리치러 가볼까요?</p>
              
              <div class="row g-2">
                <div class="col-6">
                  <div class="stat-box p-2 rounded">
                    <small class="d-block text-uppercase opacity-75">Total Kcal</small>
                    <strong class="fs-4">0</strong>
                  </div>
                </div>
                <div class="col-6">
                  <div class="stat-box p-2 rounded">
                    <small class="d-block text-uppercase opacity-75">Battles</small>
                    <strong class="fs-4">0</strong>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="col-md-7 animate-slide-left">
          <div class="row g-3">
            <div class="col-12">
              <div class="card game-mode-card boss-mode text-white border-0 shadow" @click="startGame">
                <div class="card-body p-4 d-flex align-items-center justify-content-between">
                  <div>
                    <h5 class="badge bg-danger mb-2">MAIN BATTLE</h5>
                    <h1 class="display-5 fw-bold mb-1">BOSS RAID</h1>
                    <p class="mb-0 opacity-75">보스와 싸우며 칼로리를 태우세요!</p>
                  </div>
                  <div class="icon-area display-1">⚔️</div>
                </div>
              </div>
            </div>

            <div class="col-md-6">
              <div class="card game-mode-card rank-mode text-white border-0 shadow">
                <div class="card-body p-4">
                  <div class="fs-1 mb-2">🏆</div>
                  <h4 class="fw-bold">Ranking</h4>
                  <p class="small opacity-75 mb-0">전체 랭킹 확인하기</p>
                </div>
              </div>
            </div>

            <div class="col-md-6">
              <div class="card game-mode-card history-mode text-white border-0 shadow">
                <div class="card-body p-4">
                  <div class="fs-1 mb-2">📊</div>
                  <h4 class="fw-bold">My Log</h4>
                  <p class="small opacity-75 mb-0">지난 운동 기록 보기</p>
                </div>
              </div>
            </div>
          </div>
        </div>

      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue';
import { useRouter } from 'vue-router';
// import axios from 'axios'; // 나중에 사용자 정보 조회 API 연동 시 사용

const router = useRouter();
const userName = ref('Player'); // 기본값

onMounted(() => {
  // 1. 토큰 체크 (로그인 안했으면 튕겨내기)
  const token = localStorage.getItem('accessToken');
  if (!token) {
    alert("로그인이 필요합니다.");
    router.replace('/');
    return;
  }

  // 2. (임시) 로컬 스토리지 등에 저장된 이름이 있다면 가져오기
  // 실제로는 여기서 GET /api/v1/user/info 등을 호출해야 함
  // userName.value = '김싸피'; 
});

const handleLogout = () => {
  if(confirm("정말 로그아웃 하시겠습니까?")) {
    localStorage.removeItem('accessToken');
    localStorage.removeItem('refreshToken');
    router.replace('/');
  }
};

const startGame = () => {
  alert("⚔️ 유니티(Unity) 게임 클라이언트를 실행하거나 연결할 페이지로 이동합니다!");
  // router.push('/game'); // 나중에 게임 페이지로 이동
};
</script>

<style scoped>
.lobby-page {
  min-height: 100vh;
  /* 짙은 남색 + 보라색 그라데이션 (우주/게임 느낌) */
  background: linear-gradient(135deg, #1e3c72 0%, #2a5298 50%, #667eea 100%);
  color: white;
  overflow-x: hidden;
}

.text-shadow {
  text-shadow: 0 2px 4px rgba(0,0,0,0.3);
}

/* 프로필 카드 스타일 */
.profile-card {
  background: rgba(255, 255, 255, 0.1);
  backdrop-filter: blur(15px);
  border: 1px solid rgba(255,255,255,0.2);
  border-radius: 20px;
}

.avatar-circle {
  width: 120px;
  height: 120px;
  background: white;
  border-radius: 50%;
  padding: 5px;
  overflow: hidden;
  border: 4px solid #a1c4fd;
}

.stat-box {
  background: rgba(0,0,0,0.2);
}

/* 게임 모드 카드 공통 */
.game-mode-card {
  border-radius: 20px;
  cursor: pointer;
  transition: transform 0.3s ease, box-shadow 0.3s ease;
  overflow: hidden;
  position: relative;
}

.game-mode-card:hover {
  transform: translateY(-5px);
  box-shadow: 0 10px 20px rgba(0,0,0,0.3) !important;
}

/* 개별 카드 배경색 (그라데이션) */
.boss-mode {
  background: linear-gradient(45deg, #ff416c, #ff4b2b);
}

.rank-mode {
  background: linear-gradient(45deg, #f7971e, #ffd200);
}

.history-mode {
  background: linear-gradient(45deg, #00b09b, #96c93d);
}

/* 애니메이션 */
.animate-slide-right {
  animation: slideInRight 0.8s ease-out;
}
.animate-slide-left {
  animation: slideInLeft 0.8s ease-out;
}

@keyframes slideInRight {
  from { opacity: 0; transform: translateX(-30px); }
  to { opacity: 1; transform: translateX(0); }
}

@keyframes slideInLeft {
  from { opacity: 0; transform: translateX(30px); }
  to { opacity: 1; transform: translateX(0); }
}
</style>