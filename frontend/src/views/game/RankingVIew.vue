<template>
  <div class="ranking-page">
    <!-- Background (Login UI 톤에 맞춤) -->
    <div class="bright-background" aria-hidden="true">
      <div class="mesh-gradient"></div>
    </div>
    <div class="floating-particles" aria-hidden="true">
      <span
        v-for="n in 14"
        :key="n"
        class="particle"
        :style="getParticleStyle(n)"
      />
    </div>

    <!-- Top Nav -->
    <nav class="navbar px-3 px-sm-4 py-3">
      <div class="nav-inner d-flex align-items-center justify-content-between w-100">
        <button @click="router.back()" class="btn-back">
          <span class="icon">🏡</span>
          <span class="text">Home</span>
        </button>

        <div class="header-group text-center">
          <div class="header-title">
            <span class="emoji">🏆</span>
            <span class="title-text">Weekly Ranking</span>
          </div>

          <div class="timer-badge">
            <small class="me-2">다음 시즌까지</small>
            <span class="fw-bold">{{ timeString }}</span>
          </div>
        </div>

        <!-- right placeholder (균형) -->
        <div class="nav-spacer"></div>
      </div>
    </nav>

    <div class="container py-2 main-content">
      <div v-if="isLoading" class="loading-wrap text-center py-5">
        <div class="spinner-border" role="status"></div>
        <p class="mt-3 text-muted fw-bold">랭킹 불러오는 중...</p>
      </div>

      <div v-else class="content-wrapper">
        <!-- TOP 3 -->
        <div class="top-rank-container row g-3 mb-4 justify-content-center align-items-end">
          <div class="col-4 col-md-3 order-1" v-if="rankings.length > 1">
            <div class="rank-card glass silver">
              <div class="rank-badge">🥈</div>
              <div class="rank-name text-truncate">{{ rankings[1].user_name }}</div>
              <div class="rank-score">{{ formatScore(rankings[1].score) }} pts</div>
            </div>
          </div>

          <div class="col-4 col-md-4 order-2" v-if="rankings.length > 0">
            <div class="rank-card glass gold">
              <div class="rank-badge crown">👑</div>
              <div class="rank-name fw-bold text-truncate">{{ rankings[0].user_name }}</div>
              <div class="rank-score highlight">{{ formatScore(rankings[0].score) }} pts</div>
            </div>
          </div>

          <div class="col-4 col-md-3 order-3" v-if="rankings.length > 2">
            <div class="rank-card glass bronze">
              <div class="rank-badge">🥉</div>
              <div class="rank-name text-truncate">{{ rankings[2].user_name }}</div>
              <div class="rank-score">{{ formatScore(rankings[2].score) }} pts</div>
            </div>
          </div>
        </div>

        <!-- LIST -->
        <div class="ranking-list-card glass p-4">
          <div class="d-flex justify-content-between align-items-center mb-3 flex-wrap gap-2">
            <h5 class="fw-bold m-0 section-title">Runner-ups</h5>
            <small class="text-muted" style="font-size: 0.85rem">매주 월요일 09:00 KST 초기화</small>
          </div>

          <div class="list-scroll-area">
            <div
              v-for="(ranker, index) in rankings.slice(3)"
              :key="ranker.user_id"
              class="rank-row d-flex align-items-center justify-content-between px-4 py-3 mb-2"
              :class="{ 'my-rank-row': ranker.user_id === myUserId }"
            >
              <div class="d-flex align-items-center gap-3">
                <div class="rank-circle">{{ index + 4 }}</div>
                <span class="name fw-bold text-truncate">{{ ranker.user_name }}</span>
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

      <!-- Empty -->
      <div v-if="!isLoading && rankings.length === 0" class="empty-state glass text-center mt-5">
        <h3 class="text-muted mb-2">아직 랭킹 기록이 없어요 😢</h3>
        <p class="mb-0">게임을 플레이하고 첫 번째 랭커가 되어보세요!</p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue';
import { useRouter } from 'vue-router';
import axios from 'axios';
import Swal from 'sweetalert2';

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
  if(typeof val === 'number'){
    return val.toLocaleString();
  }
  return Number(val).toLocaleString();
};

// ✅ 파티클 스타일 (결정론적: index 기반)
const getParticleStyle = (n) => {
  const left = (n * 7) % 100;
  const top = (n * 11) % 100;
  const size = 6 + (n % 6) * 3;         // 6~21
  const dur = 14 + (n % 7) * 3;         // 14~32
  const delay = (n % 8) * 0.6;          // 0~4.2
  const blur = 6 + (n % 5) * 2;         // 6~14
  const opacity = 0.08 + (n % 6) * 0.02; // 0.08~0.18

  return {
    left: `${left}%`,
    top: `${top}%`,
    width: `${size}px`,
    height: `${size}px`,
    animationDuration: `${dur}s`,
    animationDelay: `${delay}s`,
    filter: `blur(${blur}px)`,
    opacity
  };
};

// ♻️ 랭킹 로드
const fetchRankings = async () => {
  const token = localStorage.getItem('accessToken');
  if (!token) return;

  try {
    isLoading.value = true;

    const rankRes = await axios.get(`${API_BASE_URL}/game/weekly`, {
      headers: { Authorization: `Bearer ${token}` }
    });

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
    await Swal.fire({
      icon: 'warning',
      title: '로그인 필요',
      text: '로그인 후 이용해주세요!'
    });
    router.replace('/');
    return;
  }

  try {
    const meRes = await axios.get(`${API_BASE_URL}/users/me/profile`, {
      headers: { Authorization: `Bearer ${token}` }
    });
    myUserId.value = meRes.data.user_id;
  } catch (e) {}

  await fetchRankings();

  updateTimer();
  timerInterval = setInterval(updateTimer, 1000);
});

onUnmounted(() => {
  if (timerInterval) clearInterval(timerInterval);
});
</script>

<style scoped>
/* ✅ (추가) 흰 여백 원인(부모 container/wrapper) 무시하고 "뷰 전체"를 화면 끝까지 꽉 채움 */
:global(html, body) {
  width: 100%;
  height: 100%;
  margin: 0;
}
:global(body) {
  overflow-x: hidden;
}

/* ===== Base ===== */
.ranking-page {
  /* 🔥 핵심: 부모가 max-width여도 이 뷰는 100vw로 풀블리드 */
  width: 100vw;
  min-height: 100vh;
  position: relative;
  left: 50%;
  right: 50%;
  margin-left: -50vw;
  margin-right: -50vw;

  font-family: Pretendard, system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans KR", sans-serif;
  color: #0f172a;

  overflow-x: clip;   /* 100vw + 스크롤바 이슈 방지 */
  overflow-y: visible;
}

/* ===== Background (Login UI 톤) ===== */
.bright-background {
  position: absolute;
  inset: 0;
  z-index: 0;
  background: radial-gradient(circle at 20% 20%, rgba(255, 255, 255, 0.95) 0%, rgba(245, 247, 255, 0.7) 45%, rgba(255, 255, 255, 0.85) 100%);
}

.mesh-gradient {
  position: absolute;
  inset: -20%;
  background:
    radial-gradient(circle at 20% 30%, rgba(255, 122, 182, 0.35) 0%, transparent 45%),
    radial-gradient(circle at 75% 25%, rgba(129, 236, 236, 0.30) 0%, transparent 45%),
    radial-gradient(circle at 70% 80%, rgba(166, 255, 131, 0.22) 0%, transparent 55%),
    radial-gradient(circle at 25% 80%, rgba(108, 99, 255, 0.22) 0%, transparent 55%);
  filter: blur(35px);
  opacity: 0.9;
}

/* Particles */
.floating-particles {
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
}
.particle {
  position: absolute;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.25);
  animation-name: floaty;
  animation-timing-function: ease-in-out;
  animation-iteration-count: infinite;
}
@keyframes floaty {
  0%   { transform: translate3d(0, 0, 0) scale(1); }
  50%  { transform: translate3d(0, -18px, 0) scale(1.15); }
  100% { transform: translate3d(0, 0, 0) scale(1); }
}

/* ===== Nav ===== */
.navbar {
  position: relative;
  z-index: 5;
}
.nav-inner {
  background: rgba(255, 255, 255, 0.55);
  border: 1px solid rgba(15, 23, 42, 0.10);
  backdrop-filter: blur(16px);
  border-radius: 22px;
  padding: 12px 14px; /* 🔎 살짝 키움 */
  box-shadow: 0 14px 40px rgba(15, 23, 42, 0.08);

  /* ✅ 너무 넓게 퍼지지 않게(가운데 집중) */
  max-width: 1180px;
  margin: 0 auto;
}
.nav-spacer { width: 88px; }

/* Back button */
.btn-back {
  border: 1px solid rgba(15, 23, 42, 0.12);
  background: rgba(255, 255, 255, 0.7);
  border-radius: 999px;
  padding: 11px 16px; /* 🔎 살짝 키움 */
  font-weight: 800;
  color: rgba(15, 23, 42, 0.82);
  display: inline-flex;
  align-items: center;
  gap: 10px;
  transition: transform 0.15s ease, box-shadow 0.15s ease, background 0.15s ease;
}
.btn-back:hover {
  transform: translateY(-1px);
  box-shadow: 0 10px 22px rgba(15, 23, 42, 0.10);
  background: rgba(255, 255, 255, 0.85);
}
.btn-back .icon { font-size: 1.1rem; line-height: 1; }
.btn-back .text { font-size: 1rem; }

/* Header */
.header-group {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px; /* 🔎 살짝 키움 */
}
.header-title {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 10px 20px; /* 🔎 살짝 키움 */
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.65);
  border: 1px solid rgba(15, 23, 42, 0.10);
  backdrop-filter: blur(10px);
}
.header-title .emoji { font-size: 1.15rem; }
.title-text {
  font-family: Orbitron, Pretendard, sans-serif;
  font-weight: 900;
  letter-spacing: 0.6px;
  background: linear-gradient(90deg, rgba(15,23,42,0.95), rgba(108,99,255,0.95), rgba(15,23,42,0.95));
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  font-size: 1.05rem; /* 🔎 살짝 키움 */
}

/* Timer badge */
.timer-badge {
  display: inline-flex;
  align-items: center;
  padding: 10px 16px; /* 🔎 살짝 키움 */
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.70);
  color: rgba(255, 255, 255, 0.92);
  border: 1px solid rgba(255, 255, 255, 0.18);
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.18);
  font-size: 0.9rem;
}

/* ===== Main content ===== */
.main-content {
  position: relative;
  z-index: 4;

  /* ✅ 가운데 요소 "확대" 핵심: max-width 증가 */
  max-width: 980px;

  /* ✅ 상단/하단 여백 조금 더 */
  padding-bottom: 26px;
}

/* Loading */
.loading-wrap .spinner-border {
  color: rgba(15, 23, 42, 0.65);
}

/* ===== Glass base ===== */
.glass {
  background: rgba(255, 255, 255, 0.55);
  border: 1px solid rgba(15, 23, 42, 0.10);
  backdrop-filter: blur(16px);
  box-shadow: 0 18px 50px rgba(15, 23, 42, 0.08);
}

/* ===== TOP 3 cards ===== */
.rank-card {
  border-radius: 30px;         /* 🔎 조금 더 둥글게 */
  padding: 26px 14px;          /* 🔎 카드 자체 확대 */
  text-align: center;
  position: relative;
  overflow: hidden;
  transition: transform 0.18s ease, box-shadow 0.18s ease;
}
.rank-card:hover {
  transform: translateY(-3px);
  box-shadow: 0 20px 60px rgba(15, 23, 42, 0.12);
}

.rank-card::before {
  content: "";
  position: absolute;
  inset: -2px;
  border-radius: 32px;
  padding: 2px;
  background: linear-gradient(135deg,
    rgba(255, 122, 182, 0.55),
    rgba(108, 99, 255, 0.45),
    rgba(129, 236, 236, 0.45)
  );
  -webkit-mask:
    linear-gradient(#000 0 0) content-box,
    linear-gradient(#000 0 0);
  -webkit-mask-composite: xor;
  mask-composite: exclude;
  opacity: 0.6;
  pointer-events: none;
}

.rank-badge {
  font-size: 2.05rem;          /* 🔎 뱃지 확대 */
  margin-bottom: 10px;
  filter: drop-shadow(0 8px 18px rgba(15, 23, 42, 0.10));
}
.rank-badge.crown {
  font-size: 2.7rem;           /* 🔎 왕관 확대 */
  margin-bottom: 8px;
}

.rank-name {
  font-size: 1.08rem;          /* 🔎 텍스트 확대 */
  color: rgba(15, 23, 42, 0.88);
  margin-bottom: 6px;
}
.rank-score {
  font-weight: 800;
  color: rgba(15, 23, 42, 0.55);
  font-size: 1rem;
}
.rank-score.highlight {
  color: rgba(15, 23, 42, 0.88);
  font-size: 1.15rem;          /* 🔎 1등 점수 강조 확대 */
}

/* rank accents */
.rank-card.gold {
  transform: scale(1.08);      /* 🔎 1등 카드 더 키움 */
  z-index: 3;
}
.rank-card.gold::before {
  opacity: 0.85;
  background: linear-gradient(135deg,
    rgba(255, 215, 0, 0.70),
    rgba(255, 122, 182, 0.55),
    rgba(108, 99, 255, 0.55)
  );
}
.rank-card.silver::before {
  background: linear-gradient(135deg,
    rgba(200, 220, 255, 0.70),
    rgba(185, 185, 185, 0.45),
    rgba(129, 236, 236, 0.45)
  );
}
.rank-card.bronze::before {
  background: linear-gradient(135deg,
    rgba(205, 127, 50, 0.65),
    rgba(255, 122, 182, 0.40),
    rgba(108, 99, 255, 0.40)
  );
}

/* ===== List card ===== */
.ranking-list-card {
  border-radius: 30px;
}
.section-title {
  font-family: Orbitron, Pretendard, sans-serif;
  letter-spacing: 0.4px;
  color: rgba(15, 23, 42, 0.80);
  font-size: 1.15rem; /* 🔎 섹션 타이틀 확대 */
}

/* Scroll area */
.list-scroll-area {
  max-height: 520px;           /* 🔎 리스트 영역도 조금 확대 */
  overflow-y: auto;
  padding-right: 6px;
}
.list-scroll-area::-webkit-scrollbar { width: 7px; }
.list-scroll-area::-webkit-scrollbar-thumb {
  background: rgba(15, 23, 42, 0.18);
  border-radius: 999px;
}
.list-scroll-area::-webkit-scrollbar-track {
  background: transparent;
}

/* Rows */
.rank-row {
  background: rgba(255, 255, 255, 0.72);
  border-radius: 18px;         /* 🔎 조금 더 둥글게 */
  border: 1px solid rgba(15, 23, 42, 0.08);
  box-shadow: 0 8px 22px rgba(15, 23, 42, 0.06);
  transition: transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease;
}
.rank-row:hover {
  transform: translateY(-1px);
  box-shadow: 0 14px 32px rgba(15, 23, 42, 0.09);
  border-color: rgba(108, 99, 255, 0.18);
}
.rank-row .name {
  color: rgba(15, 23, 42, 0.82);
  max-width: 320px;            /* 🔎 넓혀서 더 시원하게 */
  font-size: 1.02rem;          /* 🔎 이름 확대 */
}

/* My row highlight */
.rank-row.my-rank-row {
  border: 1px solid rgba(108, 99, 255, 0.35);
  box-shadow: 0 18px 50px rgba(108, 99, 255, 0.14);
  background: rgba(108, 99, 255, 0.08);
}

.rank-circle {
  width: 38px;                 /* 🔎 랭크 동그라미 확대 */
  height: 38px;
  border-radius: 999px;
  display: grid;
  place-items: center;
  font-weight: 900;
  color: rgba(15, 23, 42, 0.70);
  background: rgba(15, 23, 42, 0.06);
  border: 1px solid rgba(15, 23, 42, 0.08);
  font-size: 0.95rem;
}

.score-pill {
  background: rgba(15, 23, 42, 0.08);
  border: 1px solid rgba(15, 23, 42, 0.10);
  color: rgba(15, 23, 42, 0.74);
  padding: 8px 14px;           /* 🔎 pill 확대 */
  border-radius: 999px;
  font-size: 0.95rem;
  font-weight: 900;
}

/* Empty state */
.empty-state {
  border-radius: 28px;
  padding: 38px 22px;
}

/* Responsive small tweaks */
@media (max-width: 576px) {
  .nav-spacer { width: 56px; }
  .btn-back { padding: 10px 12px; }
  .title-text { font-size: 0.98rem; }
  .rank-row .name { max-width: 180px; }
  .main-content { max-width: 92vw; } /* 모바일에서는 자연스럽게 */
}
</style>
