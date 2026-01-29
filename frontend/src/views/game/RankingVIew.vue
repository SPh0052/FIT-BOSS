<template>
  <div class="ranking-page">
    <nav class="navbar px-4 py-3 d-flex align-items-center justify-content-between">
      <button @click="router.back()" class="btn-back">
        <span class="fs-5">🏡</span> Home
      </button>
      
      <div class="header-group text-center">
        <div class="header-title shadow-sm mb-2">
          <span class="emoji">🏆</span> Weekly Ranking
        </div>
        <div class="timer-badge shadow-sm">
          <small class="me-2">다음 시즌까지</small>
          <span class="fw-bold">{{ timeString }}</span>
        </div>
      </div>


    </nav>

    <div class="container py-2 main-content">
      
      <div v-if="isLoading" class="text-center py-5">
        <div class="spinner-border text-primary" role="status"></div>
        <p class="mt-3 text-muted fw-bold">랭킹 불러오는 중...</p>
      </div>

      <div v-else class="content-wrapper">
        
        <div class="top-rank-container row g-3 mb-4 justify-content-center align-items-end">
          
          <div class="col-4 col-md-3 order-1" v-if="rankings.length > 1">
            <div class="rank-card silver">
              <div class="medal-badge">🥈</div>
              <div class="rank-name text-truncate">{{ rankings[1].user_name }}</div>
              <div class="rank-score">{{ formatScore(rankings[1].score) }} pts</div>
            </div>
          </div>

          <div class="col-4 col-md-4 order-2" v-if="rankings.length > 0">
            <div class="rank-card gold">
              <div class="crown-icon">👑</div>
              <div class="rank-name fw-bold text-truncate">{{ rankings[0].user_name }}</div>
              <div class="rank-score highlight">{{ formatScore(rankings[0].score) }} pts</div>
            </div>
          </div>

          <div class="col-4 col-md-3 order-3" v-if="rankings.length > 2">
            <div class="rank-card bronze">
              <div class="medal-badge">🥉</div>
              <div class="rank-name text-truncate">{{ rankings[2].user_name }}</div>
              <div class="rank-score">{{ formatScore(rankings[2].score) }} pts</div>
            </div>
          </div>
        </div>

        <div class="ranking-list-card p-4 shadow-sm">
          <div class="d-flex justify-content-between align-items-center mb-3">
             <h5 class="fw-bold text-secondary m-0">Runner-ups</h5>
             <small class="text-muted" style="font-size: 0.8rem">매주 월요일 09:00 KST 초기화</small>
          </div>
          
          <div class="list-scroll-area">
            <div 
              v-for="(ranker, index) in rankings.slice(3)" 
              :key="ranker.user_id"
              class="rank-row d-flex align-items-center justify-content-between px-4 py-3 mb-2"
              :class="{'my-rank-row': ranker.user_id === myUserId}"
            >
              <div class="d-flex align-items-center gap-3">
                <div class="rank-circle">{{ index + 4 }}</div>
                <span class="name fw-bold text-dark">{{ ranker.user_name }}</span>
              </div>

              <div class="score-pill">
                {{ formatScore(ranker.score) }} pts
              </div>
            </div>

            <div v-if="rankings.length <= 3 && rankings.length > 0" class="text-center text-muted py-3">
              4위 이하 기록이 없습니다.
            </div>
          </div>
        </div>

      </div>

      <div v-if="!isLoading && rankings.length === 0" class="empty-state text-center mt-5">
        <h3 class="text-muted">아직 랭킹 기록이 없어요 😢</h3>
        <p>게임을 플레이하고 첫 번째 랭커가 되어보세요!</p>
      </div>

    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue';
import { useRouter } from 'vue-router';
import axios from 'axios';

const router = useRouter();
const rankings = ref([]);
const isLoading = ref(true);
const myUserId = ref(null);
const timeString = ref("계산 중...");
let timerInterval = null;

const isLocalTest = true; 
const API_BASE_URL = isLocalTest 
    ? "http://localhost:8000/api/v1" 
    : "https://i14e102.p.ssafy.io/api/v1";

const formatScore = (val) => {
  if (val === undefined || val === null) return 0;
  return Number(val).toLocaleString();
};

// ♻️ [함수 분리] 랭킹 데이터를 서버에서 가져오는 함수 (재사용 목적)
const fetchRankings = async () => {
  const token = localStorage.getItem('accessToken');
  if (!token) return;

  try {
    // 로딩바 잠깐 표시 (데이터 갱신 느낌)
    isLoading.value = true;
    
    const rankRes = await axios.get(`${API_BASE_URL}/game/weekly`, {
        headers: { Authorization: `Bearer ${token}` }
    });
    
    // 데이터 구조 파싱 로직
    let rankData = [];
    if (rankRes.data.leaderboard && Array.isArray(rankRes.data.leaderboard)) {
        rankData = rankRes.data.leaderboard;
    } else if (Array.isArray(rankRes.data)) {
        rankData = rankRes.data;
    } else if (rankRes.data.ranks && Array.isArray(rankRes.data.ranks)) {
        rankData = rankRes.data.ranks;
    } else {
        console.error("❌ 랭킹 데이터 형식을 찾을 수 없습니다.", rankRes.data);
    }
    rankings.value = rankData;

  } catch (error) {
    console.error("🚨 랭킹 로드 에러:", error);
    rankings.value = [];
  } finally {
    isLoading.value = false;
  }
};


// 한국 시간(KST) 기준 월요일 오전 9시 타이머
const updateTimer = () => {
  const now = new Date();
  const utc = now.getTime() + (now.getTimezoneOffset() * 60000);
  const kstNow = new Date(utc + (9 * 60 * 60 * 1000));

  let target = new Date(kstNow);
  target.setHours(9, 0, 0, 0);

  const currentDay = kstNow.getDay();
  let daysToAdd = 0;
  
  if (currentDay === 1 && kstNow.getHours() < 9) {
     daysToAdd = 0;
  } else {
     let dist = (1 + 7 - currentDay) % 7;
     if (dist === 0) dist = 7;
     daysToAdd = dist;
  }

  target.setDate(kstNow.getDate() + daysToAdd);
  const diff = target - kstNow;

  if (diff <= 0) {
    timeString.value = "초기화 중...";
    return;
  }

  const d = Math.floor(diff / (1000 * 60 * 60 * 24));
  const h = Math.floor((diff / (1000 * 60 * 60)) % 24);
  const m = Math.floor((diff / (1000 * 60)) % 60);
  const s = Math.floor((diff / 1000) % 60);

  timeString.value = `${d}일 ${h}시간 ${m}분 ${s}초`;
};

onMounted(async () => {
  const token = localStorage.getItem('accessToken');
  if (!token) {
    alert("로그인이 필요합니다.");
    router.replace('/');
    return;
  }

  // 내 정보 로드
  try {
    const meRes = await axios.get(`${API_BASE_URL}/users/me/profile`, {
      headers: { Authorization: `Bearer ${token}` }
    });
    myUserId.value = meRes.data.user_id;
  } catch (e) {}

  // [수정] 분리해둔 함수 호출
  await fetchRankings();

  // 타이머 시작
  updateTimer();
  timerInterval = setInterval(updateTimer, 1000);
});

onUnmounted(() => {
  if (timerInterval) clearInterval(timerInterval);
});
</script>

<style scoped>
/* ✨ 전체 배경 */
.ranking-page {
  min-height: 100vh;
  background: linear-gradient(135deg, #FF9A9E 0%, #FECFEF 99%, #FECFEF 100%);
  font-family: 'Pretendard', sans-serif;
  color: #333;
}

/* 상단 버튼 */
.btn-back {
  background: white;
  border: none;
  border-radius: 20px;
  padding: 8px 20px;
  font-weight: bold;
  color: #FF6B6B;
  box-shadow: 0 4px 6px rgba(0,0,0,0.05);
  transition: transform 0.2s;
}
.btn-back:hover { transform: scale(1.05); }

/* 중앙 헤더 그룹 */
.header-group {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.header-title {
  background: rgba(255, 255, 255, 0.6);
  backdrop-filter: blur(5px);
  padding: 6px 25px;
  border-radius: 30px;
  font-weight: 800;
  color: #555;
  font-size: 1.2rem;
  display: inline-block;
}

/* ⏳ 타이머 배지 스타일 */
.timer-badge {
  background: linear-gradient(90deg, #6a11cb 0%, #2575fc 100%);
  color: white;
  padding: 5px 15px;
  border-radius: 20px;
  font-size: 0.85rem;
  display: inline-flex;
  align-items: center;
  animation: pulse 2s infinite;
}

@keyframes pulse {
  0% { box-shadow: 0 0 0 0 rgba(106, 17, 203, 0.4); }
  70% { box-shadow: 0 0 0 10px rgba(106, 17, 203, 0); }
  100% { box-shadow: 0 0 0 0 rgba(106, 17, 203, 0); }
}

.main-content { max-width: 600px; }

/* 👑 TOP 3 카드 */
.rank-card {
  background: #ffffff;
  border-radius: 25px;
  padding: 20px 10px;
  text-align: center;
  box-shadow: 0 10px 25px rgba(255, 107, 107, 0.15);
  transition: transform 0.3s ease;
  border: 4px solid white;
}
.rank-card:hover { transform: translateY(-5px); }

/* 1등 전용 */
.rank-card.gold {
  background: linear-gradient(180deg, #FFF9C4 0%, #FFFFFF 100%);
  border: 4px solid #FFD700;
  transform: scale(1.1);
  z-index: 10;
}
.crown-icon { font-size: 3rem; margin-bottom: 5px; }
.medal-badge { font-size: 2rem; margin-bottom: 5px; }

.rank-name { font-size: 1rem; color: #444; margin-bottom: 4px; }
.rank-score { font-weight: bold; color: #888; font-size: 0.9rem; }
.rank-score.highlight { color: #FF6B6B; font-size: 1.1rem; }

/* 📜 4위 이하 리스트 */
.ranking-list-card {
  background: rgba(255, 255, 255, 0.85);
  border-radius: 30px;
  backdrop-filter: blur(10px);
}

.list-scroll-area {
  max-height: 400px;
  overflow-y: auto;
  padding-right: 5px;
}
.list-scroll-area::-webkit-scrollbar { width: 6px; }
.list-scroll-area::-webkit-scrollbar-thumb {
  background-color: #FFB5B5;
  border-radius: 10px;
}

.rank-row {
  background: white;
  border-radius: 15px;
  box-shadow: 0 2px 5px rgba(0,0,0,0.03);
  transition: all 0.2s;
  border: 1px solid transparent;
}
.rank-row:hover {
  transform: scale(1.02);
  box-shadow: 0 5px 10px rgba(0,0,0,0.05);
}

.rank-row.my-rank-row {
  border: 2px solid #FF6B6B;
  background-color: #FFF0F0;
}

.rank-circle {
  width: 30px;
  height: 30px;
  background: #EEE;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: bold;
  color: #777;
  font-size: 0.9rem;
}

.score-pill {
  background: #F3F4F6;
  padding: 5px 12px;
  border-radius: 20px;
  font-size: 0.85rem;
  font-weight: bold;
  color: #555;
}

.empty-state {
  background: rgba(255,255,255,0.5);
  padding: 40px;
  border-radius: 30px;
}
</style>