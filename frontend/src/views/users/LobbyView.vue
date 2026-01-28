<template>
  <div class="lobby-page">
    <nav class="navbar navbar-dark bg-transparent px-4 py-3">
      <div class="container-fluid d-flex justify-content-between align-items-center">
        <a class="navbar-brand fw-bold fst-italic fs-3 text-shadow" href="#">
          ⚡ FIT-BOSS
        </a>
        <div class="d-flex align-items-center gap-3">
          <div class="user-badge text-white px-3 py-1 rounded-pill bg-opacity-25 bg-black border border-light border-opacity-25">
            <span class="me-2">👤</span>
            <span class="fw-bold">{{ userName }}</span> 님
          </div>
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
              <h2 class="fw-bold mb-1">{{ userName }}</h2> 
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
                    <p class="mb-0 opacity-75">
                      {{ isLoading ? '게임 실행 준비 중...' : '클릭하여 게임 시작 (PC 클라이언트)' }}
                    </p>
                  </div>
                  <div class="icon-area display-1">
                    <span v-if="isLoading" class="spinner-border text-light" role="status"></span>
                    <span v-else>⚔️</span>
                  </div>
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
              <div class="card game-mode-card history-mode text-white border-0 shadow" @click="goToMyPage">
                <div class="card-body p-4">
                  <div class="fs-1 mb-2">📊</div>
                  <h4 class="fw-bold">My Log / Status</h4>
                  <p class="small opacity-75 mb-0">내 정보 및 기록 보기</p>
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
import axios from 'axios'; 

const router = useRouter();
const userName = ref('Player');
const isLoading = ref(false); // 로딩 상태 추가

// 환경 변수 처리 (없으면 기본값)
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

// [기능 1] 로그아웃
const handleLogout = () => {
  if(confirm("정말 로그아웃 하시겠습니까?")) {
    localStorage.removeItem('accessToken');
    localStorage.removeItem('refreshToken');
    router.replace('/');
  }
};

// [기능 2] 게임 시작 (핵심 로직 통합)
const startGame = async () => {
  if (isLoading.value) return; // 중복 클릭 방지

  isLoading.value = true;
  try {
    const token = localStorage.getItem('accessToken');
    
    // 1. 백엔드에 세션 생성 요청 (POST /game/start)
    // boss_id는 일단 1번으로 고정 (추후 선택 UI 추가 가능)
    const res = await axios.post(`${API_BASE_URL}/game/start`, 
      { boss_id: 1 }, 
      { headers: { Authorization: `Bearer ${token}` } }
    );

    const gameData = res.data;
    console.log("Game Session Created:", gameData);

    // 2. 응답 데이터에서 ID 추출 (백엔드 키 이름에 따라 자동 대응)
    const sessionId = gameData.log_id || gameData.session_id || 0;
    const bossId = gameData.boss_info?.boss_id || 1; 

    // 3. Custom URI Scheme 생성
    // (아까 레지스트리에 등록한 'fitboss://' 프로토콜 사용)
    const scheme = `fitboss://start?sessionId=${sessionId}&bossId=${bossId}`;

    // 4. 실행 (브라우저가 외부 앱 실행 시도)
    console.log("Launching Client:", scheme);
    window.location.href = scheme;

  } catch (err) {
    console.error("게임 실행 실패:", err);
    alert("게임 실행 중 오류가 발생했습니다.\n서버 상태를 확인해주세요.");
  } finally {
    // 1초 뒤 로딩 상태 해제 (바로 풀면 사용자가 실행 안 된 줄 알고 또 누름)
    setTimeout(() => {
      isLoading.value = false;
    }, 1000);
  }
};

// [기능 3] 마이페이지 이동
const goToMyPage = () => {
  router.push('/mypage');
};

// [기능 4] 초기 데이터 로드
onMounted(async () => {
  const token = localStorage.getItem('accessToken');
  if (!token) {
    alert("로그인이 필요합니다.");
    router.replace('/');
    return;
  }

  try {
    const res = await axios.get(`${API_BASE_URL}/users/me/profile`, {
      headers: { Authorization: `Bearer ${token}` }
    });
    userName.value = res.data.user_name || 'Player';
  } catch (e) {
    console.error("유저 정보 로드 실패", e);
  }
});
</script>

<style scoped>
/* 기존 스타일 그대로 유지 */
.lobby-page {
  min-height: 100vh;
  background: linear-gradient(135deg, #1e3c72 0%, #2a5298 50%, #667eea 100%);
  color: white;
  overflow-x: hidden;
}
.text-shadow { text-shadow: 0 2px 4px rgba(0,0,0,0.3); }
.profile-card {
  background: rgba(255, 255, 255, 0.1);
  backdrop-filter: blur(15px);
  border: 1px solid rgba(255,255,255,0.2);
  border-radius: 20px;
}
.avatar-circle {
  width: 120px; height: 120px; background: white;
  border-radius: 50%; padding: 5px; overflow: hidden;
  border: 4px solid #a1c4fd;
}
.stat-box { background: rgba(0,0,0,0.2); }
.game-mode-card {
  border-radius: 20px; cursor: pointer;
  transition: transform 0.3s ease, box-shadow 0.3s ease;
  overflow: hidden; position: relative;
}
.game-mode-card:hover {
  transform: translateY(-5px);
  box-shadow: 0 10px 20px rgba(0,0,0,0.3) !important;
}
.boss-mode { background: linear-gradient(45deg, #ff416c, #ff4b2b); }
.rank-mode { background: linear-gradient(45deg, #f7971e, #ffd200); }
.history-mode { background: linear-gradient(45deg, #00b09b, #96c93d); }
.animate-slide-right { animation: slideInRight 0.8s ease-out; }
.animate-slide-left { animation: slideInLeft 0.8s ease-out; }

@keyframes slideInRight {
  from { opacity: 0; transform: translateX(-30px); }
  to { opacity: 1; transform: translateX(0); }
}
@keyframes slideInLeft {
  from { opacity: 0; transform: translateX(30px); }
  to { opacity: 1; transform: translateX(0); }
}
</style>