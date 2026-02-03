<template>
  <div class="lobby-wrap">
    <!-- Background -->
    <div class="floating-particles">
      <span v-for="n in 14" :key="n" class="particle" :style="getParticleStyle(n)"></span>
    </div>
    <div class="bright-background">
      <div class="mesh-gradient"></div>
    </div>

    <!-- Top Nav -->
    <header class="topbar">
      <div class="brand">
        <img :src="brandLogo" alt="FIT-BOSS" class="brand-logo" />
      </div>

      <div class="topbar-right">
        <div class="user-pill">
          <span class="user-icon">👤</span>
          <span class="user-name">{{ userName }}</span>
          <span class="user-suffix">님</span>
        </div>

        <button class="btn-outline" @click="handleLogout">로그아웃</button>
      </div>
    </header>

    <!-- Main -->
    <main class="content">
      <!-- Hero -->
      <section class="hero glass">
        <div class="hero-left">
          <div class="system-status">
            <span class="status-icon">✨</span>
            <span class="typing-text">{{ typingText }}</span>
          </div>

          <h1 class="hero-title">
            <span class="shimmer" data-text="READY TO PLAY?">READY TO PLAY?</span>
          </h1>

          <p class="hero-sub">
            오늘도 현실 운동으로 보스를 무너뜨릴 준비가 되셨나요?
          </p>

          <div class="hero-meta">
            <div class="meta-card">
              <small>Total Kcal</small>
              <strong>0</strong>
            </div>
            <div class="meta-card">
              <small>Battles</small>
              <strong>0</strong>
            </div>
          </div>
        </div>

        <div class="hero-right">
          <div class="hero-tip">
            <div class="tip-icon">🧭</div>
            <div class="tip-text">
              <div class="tip-title">빠른 시작 안내</div>
              <div class="tip-desc">
                <b>게임모드</b>는 PC 클라이언트로 실행됩니다.<br />
                <b>Muscle Sync</b>로 정확도를 먼저 올려보세요.
              </div>
            </div>
          </div>

          <div class="hero-actions">
            <button class="btn-primary" @click="router.push('/muscle-sync')">
              <span class="btn-ico">🧠</span>
              <span>Muscle Sync</span>
            </button>
            <button class="btn-secondary" @click="router.push('/mypage')">
              <span class="btn-ico">📊</span>
              <span>My Log / Status</span>
            </button>
          </div>
        </div>
      </section>

      <!-- Mode Cards -->
      <section class="grid">
        <!-- Game Mode (기존 Boss Raid) -->
        <article class="mode-card glass card-danger" @click="startGame">
          <div class="card-head">
            <span class="badge badge-danger">GAME MODE</span>
            <span class="card-icon">
              <span v-if="isLoading" class="spinner" aria-label="loading"></span>
              <span v-else>⚔️</span>
            </span>
          </div>
          <h2 class="card-title">게임모드</h2>
          <p class="card-desc">
            {{ isLoading ? '게임 실행 준비 중...' : '클릭하여 게임 시작 (PC 클라이언트)' }}
          </p>
          <div class="card-foot">
            <span class="pill">fitboss://start</span>
            <span class="arrow">→</span>
          </div>
        </article>

        <!-- Personal Fitness Mode (더미) -->
        <article class="mode-card glass card-mint" @click="startPersonalFitness">
          <div class="card-head">
            <span class="badge badge-mint">SOLO TRAINING</span>
            <span class="card-icon">🏋️</span>
          </div>
          <h2 class="card-title">개인 피트니스 모드</h2>
          <p class="card-desc">
            혼자 운동 루틴을 수행하고 기록을 쌓아보세요. (더미 버튼)
          </p>
          <div class="card-foot">
            <span class="pill">Coming soon</span>
            <span class="arrow">→</span>
          </div>
        </article>

        <!-- Ranking -->
        <article class="mode-card glass card-gold" @click="router.push('/rank')">
          <div class="card-head">
            <span class="badge badge-gold">RANKING</span>
            <span class="card-icon">🏆</span>
          </div>
          <h2 class="card-title">Ranking</h2>
          <p class="card-desc">전체 랭킹을 확인하고 상위권에 도전해 보세요.</p>
          <div class="card-foot">
            <span class="pill">Leaderboard</span>
            <span class="arrow">→</span>
          </div>
        </article>

        <!-- My Log -->
        <article class="mode-card glass card-green" @click="goToMyPage">
          <div class="card-head">
            <span class="badge badge-green">MY PAGE</span>
            <span class="card-icon">📈</span>
          </div>
          <h2 class="card-title">My Log / Status</h2>
          <p class="card-desc">내 기록 및 상태를 확인하고 변화 추이를 살펴보세요.</p>
          <div class="card-foot">
            <span class="pill">Profile & Logs</span>
            <span class="arrow">→</span>
          </div>
        </article>
      </section>

      <footer class="footer">
        <span class="footer-dot"></span>
        <span class="footer-text">SYSTEM ONLINE · READY</span>
      </footer>
    </main>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import axios from 'axios';
import brandLogo from '/src/assets/fit-boss-logo.png';
import Swal from 'sweetalert2';

const router = useRouter();

const userName = ref('Player');
const myUserId = ref(null);
const isLoading = ref(false);

// 로컬/배포
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;

// 타이핑 텍스트
const typingText = ref('');
const fullText = "SYSTEM READY! WELCOME BACK, CHALLENGER!";
let i = 0;

const typeWriter = () => {
  if (i < fullText.length) {
    typingText.value += fullText.charAt(i);
    i++;
    setTimeout(typeWriter, 35);
  }
};

// 파티클 스타일
const getParticleStyle = () => {
  const size = Math.random() * 5 + 2;
  return {
    left: `${Math.random() * 100}%`,
    top: `${Math.random() * 100}%`,
    width: `${size}px`,
    height: `${size}px`,
    animationDelay: `${Math.random() * 5}s`,
    animationDuration: `${Math.random() * 10 + 10}s`,
    opacity: Math.random() * 0.5 + 0.15
  };
};

// 로그아웃
const handleLogout = () => {
  localStorage.removeItem('accessToken');
  localStorage.removeItem('refreshToken');
  router.replace('/');
};

// =================================================================
// 🚀 [핵심 수정] 게임 시작 함수 (PC 딥링크 실행 방식)
// =================================================================
const startGame = async () => {
  console.log('%c[GameStart] 함수 시작', 'color: lime; font-weight: bold;');

  if (isLoading.value) return;
  isLoading.value = true;

  // 1. 토큰 확인
  const token = localStorage.getItem('accessToken');
  if (!token) {
    Swal.fire({ icon: 'warning', title: '로그인 필요', text: '로그인 후 이용해주세요!' });
    isLoading.value = false;
    return;
  }

  // 2. 유저 ID 확인
  if (!myUserId.value) {
    console.warn('[GameStart] 유저 ID가 아직 로드되지 않았습니다.');
    Swal.fire({ icon: 'error', title: '오류', text: '유저 정보를 불러오는 중입니다. 잠시 후 다시 시도해주세요.' });
    isLoading.value = false;
    return;
  }

  try {
    // -------------------------------------------------------------
    // [변경 사항]
    // 기존의 axios.post('/game/start') 호출은 제거했습니다.
    // 이유: 유니티(exe)가 켜지면서 스스로 '/start' API를 호출하여 세션을 생성하기 때문입니다.
    // 여기서 또 호출하면 세션이 2개(Ghost Session) 생기는 문제가 발생합니다.
    // -------------------------------------------------------------

    // 3. 딥링크 생성 (PC 앱이 인식할 수 있는 프로토콜)
    // 형식: fitboss://start?token=토큰값&userId=유저ID
    const deepLink = `fitboss://start?token=${token}&userId=${myUserId.value}`;
    
    console.log(`[DeepLink] 실행 시도: ${deepLink}`);

    // 4. PC 프로그램 실행 시도
    // 브라우저가 'fitboss' 프로토콜을 사용하는 앱을 찾아서 실행합니다.
    window.location.href = deepLink;

    // 5. [중요] 앱 미설치 감지 및 다운로드 유도
    // 딥링크 실행 후 2.5초가 지났는데도 사용자가 여전히 이 페이지에 머물고 있다면(화면이 안 가려졌다면),
    // 게임이 설치되지 않은 것으로 간주하고 다운로드 팝업을 띄웁니다.
    setTimeout(() => {
        // document.hidden이 false면 브라우저가 여전히 활성 상태임 (즉, 게임창이 안 떴음)
        if (!document.hidden) {
            Swal.fire({
                title: '게임이 실행되지 않나요?',
                text: 'FitBoss 런처 설치가 필요합니다.',
                icon: 'question',
                showCancelButton: true,
                confirmButtonText: '설치파일 다운로드',
                cancelButtonText: '이미 설치했습니다'
            }).then((result) => {
                if (result.isConfirmed) {
                    // 6. 인스톨러(.exe) 다운로드 경로로 이동
                    // public/download 폴더에 넣어둔 파일을 다운로드합니다.
                    window.location.href = 'https://i14e102.p.ssafy.io/download/FitBoss.exe'; 
                }
            });
        }
        isLoading.value = false;
    }, 2500); // 2.5초 대기

  } catch (error) {
    console.error('[GameStart] 실행 중 오류:', error);
    Swal.fire({
      icon: 'error',
      title: '실행 실패',
      text: '알 수 없는 오류가 발생했습니다.'
    });
    isLoading.value = false;
  }
};

// 더미: 개인 피트니스 모드
const startPersonalFitness = () => {
  alert("개인 피트니스 모드는 현재 더미 버튼입니다. (추후 연결 예정)");
};

// 마이페이지
const goToMyPage = () => {
  router.push('/mypage');
};

// 초기 유저 정보 로드
onMounted(async () => {
  typeWriter();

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
    const res = await axios.get(`${API_BASE_URL}/users/me/profile`, {
      headers: { Authorization: `Bearer ${token}` }
    });
    userName.value = res.data.user_name || 'Player';
    myUserId.value = res.data.user_id;
  } catch (e) {
    console.error("유저 정보 로드 실패", e);
  }
});
</script>
<style scoped>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@400;700;900&family=Pretendard:wght@300;400;600;700;800&display=swap');

:global(:root) {
  --primary-color: #6a11cb;
  --secondary-color: #2575fc;
  --accent-color: #ff0080;
  --text-color-dark: #151526;
  --text-color-light: #ffffff;
  --glass-bg: rgba(255, 255, 255, 0.22);
  --glass-border: rgba(255, 255, 255, 0.42);
}

.lobby-wrap {
  min-height: 100vh;
  width: 100%;
  position: relative;
  overflow-x: hidden;
  font-family: 'Pretendard', sans-serif;
  color: var(--text-color-dark);
}

/* Background */
.bright-background {
  position: fixed;
  inset: 0;
  z-index: 0;
  background: linear-gradient(135deg, #f6d365 0%, #fda085 100%);
}

.mesh-gradient {
  position: absolute;
  top: -50%;
  left: -50%;
  width: 200%;
  height: 200%;
  background-image:
    radial-gradient(at 40% 20%, hsla(28, 100%, 74%, 1) 0px, transparent 50%),
    radial-gradient(at 80% 0%, hsla(189, 100%, 56%, 1) 0px, transparent 50%),
    radial-gradient(at 0% 50%, hsla(355, 100%, 93%, 1) 0px, transparent 50%),
    radial-gradient(at 80% 50%, hsla(340, 100%, 76%, 1) 0px, transparent 50%),
    radial-gradient(at 0% 100%, hsla(22, 100%, 77%, 1) 0px, transparent 50%),
    radial-gradient(at 80% 100%, hsla(242, 100%, 70%, 1) 0px, transparent 50%),
    radial-gradient(at 0% 0%, hsla(343, 100%, 76%, 1) 0px, transparent 50%);
  background-size: 150% 150%;
  animation: meshMove 18s ease infinite alternate;
  opacity: 0.85;
  filter: blur(90px);
}

@keyframes meshMove {
  0% {
    background-position: 0% 0%;
  }

  100% {
    background-position: 100% 100%;
  }
}

.floating-particles {
  position: fixed;
  inset: 0;
  z-index: 1;
  pointer-events: none;
}

.particle {
  position: absolute;
  background: white;
  border-radius: 50%;
  box-shadow: 0 0 10px 2px rgba(255, 255, 255, 0.35);
  animation: floatParticle linear infinite;
}

@keyframes floatParticle {
  from {
    transform: translateY(0) rotate(0deg);
  }

  to {
    transform: translateY(-110vh) rotate(360deg);
  }
}

/* Topbar */
.topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 18px 22px;
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
  background: rgba(255, 255, 255, 0.18);
  border-bottom: 1px solid rgba(255, 255, 255, 0.35);
}

.brand {
  display: flex;
  align-items: baseline;
  gap: 10px;
  cursor: pointer;
  user-select: none;
}

.brand-icon {
  font-size: 1.4rem;
}

.brand-text {
  font-family: 'Orbitron', sans-serif;
  font-weight: 900;
  letter-spacing: 1px;
  font-size: 1.2rem;
  color: #ffffff;
  text-shadow: 0 2px 10px rgba(106, 17, 203, 0.35);
}

.topbar-right {
  display: flex;
  gap: 10px;
  align-items: center;
}

.user-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.22);
  border: 1px solid rgba(255, 255, 255, 0.35);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  color: #1b1b2e;
  font-weight: 700;
}

.user-name {
  font-weight: 900;
}

.user-suffix {
  opacity: 0.8;
  font-weight: 700;
}

.btn-outline {
  padding: 9px 14px;
  border-radius: 999px;
  border: 2px solid rgba(255, 255, 255, 0.55);
  background: rgba(255, 255, 255, 0.12);
  color: #ffffff;
  font-weight: 800;
  cursor: pointer;
  transition: 0.25s ease;
}

.btn-outline:hover {
  transform: translateY(-2px);
  background: rgba(255, 255, 255, 0.2);
}

/* Content */
.content {
  position: relative;
  z-index: 10;
  padding: 18px 18px 28px;
  max-width: 1200px;
  margin: 0 auto;
}

.glass {
  background: var(--glass-bg);
  border: 2px solid var(--glass-border);
  border-radius: 28px;
  backdrop-filter: blur(28px);
  -webkit-backdrop-filter: blur(28px);
  box-shadow: 0 22px 60px rgba(0, 0, 0, 0.08);
}

/* Hero */
.hero {
  display: grid;
  grid-template-columns: 1.25fr 0.75fr;
  gap: 18px;
  padding: 22px;
  margin-top: 10px;
}

.system-status {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-family: 'Orbitron', sans-serif;
  font-weight: 800;
  padding: 8px 16px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.28);
  border: 1px solid rgba(255, 255, 255, 0.4);
  color: var(--primary-color);
}

.status-icon {
  display: inline-block;
  animation: spin 3s linear infinite;
}

@keyframes spin {
  100% {
    transform: rotate(360deg);
  }
}

.hero-title {
  margin: 14px 0 6px;
  font-family: 'Orbitron', sans-serif;
  font-size: 2.6rem;
  line-height: 1.08;
  color: #fff;
  text-shadow: 0 6px 18px rgba(106, 17, 203, 0.25);
}

.shimmer {
  position: relative;
  display: inline-block;
  color: #ffffff;
  letter-spacing: -1px;
}

.shimmer::after {
  content: attr(data-text);
  position: absolute;
  inset: 0;
  background: linear-gradient(90deg,
      transparent 0%,
      rgba(255, 255, 255, 0.85) 50%,
      transparent 100%);
  background-size: 200% auto;
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  animation: shimmer 2.6s linear infinite;
}

@keyframes shimmer {
  to {
    background-position: 200% center;
  }
}

.hero-sub {
  margin: 0;
  color: rgba(21, 21, 38, 0.72);
  font-weight: 700;
  font-size: 1.05rem;
}

.hero-meta {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-top: 14px;
}

.meta-card {
  background: rgba(255, 255, 255, 0.28);
  border: 1px solid rgba(255, 255, 255, 0.35);
  border-radius: 18px;
  padding: 12px 14px;
}

.meta-card small {
  display: block;
  font-family: 'Orbitron', sans-serif;
  letter-spacing: 1px;
  opacity: 0.7;
  font-weight: 800;
}

.meta-card strong {
  display: block;
  margin-top: 2px;
  font-size: 1.6rem;
  font-weight: 900;
  color: #1b1b2e;
}

.hero-right {
  display: flex;
  flex-direction: column;
  gap: 12px;
  justify-content: space-between;
}

.hero-tip {
  display: flex;
  gap: 12px;
  padding: 14px 14px;
  border-radius: 22px;
  background: rgba(255, 255, 255, 0.26);
  border: 1px solid rgba(255, 255, 255, 0.35);
}

.tip-icon {
  width: 44px;
  height: 44px;
  border-radius: 14px;
  display: grid;
  place-items: center;
  background: rgba(255, 255, 255, 0.35);
  font-size: 1.2rem;
}

.tip-title {
  font-family: 'Orbitron', sans-serif;
  font-weight: 900;
  letter-spacing: 0.5px;
}

.tip-desc {
  margin-top: 4px;
  color: rgba(21, 21, 38, 0.75);
  font-weight: 650;
  line-height: 1.35;
}

.hero-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

.btn-primary,
.btn-secondary {
  border-radius: 18px;
  padding: 12px 12px;
  border: 2px solid rgba(255, 255, 255, 0.35);
  cursor: pointer;
  font-weight: 900;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  transition: 0.25s ease;
}

.btn-primary {
  background: linear-gradient(45deg, var(--secondary-color), var(--primary-color));
  color: #fff;
}

.btn-secondary {
  background: rgba(255, 255, 255, 0.28);
  color: #1b1b2e;
}

.btn-primary:hover,
.btn-secondary:hover {
  transform: translateY(-2px) scale(1.01);
}

.btn-ico {
  font-size: 1.1rem;
}

/* Grid cards */
.grid {
  margin-top: 16px;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.mode-card {
  padding: 18px 18px 16px;
  border-radius: 26px;
  cursor: pointer;
  transition: 0.28s cubic-bezier(0.175, 0.885, 0.32, 1.275);
  overflow: hidden;
  position: relative;
}

.mode-card:hover {
  transform: translateY(-6px) scale(1.01);
  box-shadow: 0 26px 70px rgba(0, 0, 0, 0.12);
  border-color: rgba(255, 255, 255, 0.6);
}

.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}

.card-icon {
  font-size: 1.8rem;
  filter: drop-shadow(0 6px 14px rgba(0, 0, 0, 0.12));
}

.card-title {
  margin: 0;
  font-family: 'Orbitron', sans-serif;
  font-weight: 900;
  letter-spacing: 0.5px;
  font-size: 1.5rem;
  color: #111126;
}

.card-desc {
  margin: 6px 0 12px;
  color: rgba(21, 21, 38, 0.72);
  font-weight: 650;
  line-height: 1.35;
}

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  opacity: 0.9;
}

.pill {
  font-family: 'Orbitron', sans-serif;
  font-size: 0.78rem;
  letter-spacing: 0.8px;
  padding: 6px 10px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.28);
  border: 1px solid rgba(255, 255, 255, 0.35);
  color: rgba(21, 21, 38, 0.8);
}

.arrow {
  font-weight: 900;
  font-size: 1.2rem;
  color: rgba(21, 21, 38, 0.7);
}

/* Badges */
.badge {
  font-family: 'Orbitron', sans-serif;
  font-weight: 900;
  letter-spacing: 1px;
  font-size: 0.75rem;
  padding: 6px 10px;
  border-radius: 999px;
  color: #fff;
  border: 1px solid rgba(255, 255, 255, 0.35);
}

.badge-danger {
  background: linear-gradient(45deg, #ff416c, #ff4b2b);
}

.badge-mint {
  background: linear-gradient(45deg, #00b09b, #96c93d);
}

.badge-gold {
  background: linear-gradient(45deg, #f7971e, #ffd200);
  color: #1b1b2e;
}

.badge-green {
  background: linear-gradient(45deg, #4facfe, #00f2fe);
  color: #1b1b2e;
}

.card-danger::before,
.card-mint::before,
.card-gold::before,
.card-green::before {
  content: '';
  position: absolute;
  inset: -40%;
  opacity: 0.25;
  filter: blur(40px);
  transform: rotate(12deg);
}

.card-danger::before {
  background: radial-gradient(circle, rgba(255, 65, 108, 0.8), transparent 60%);
}

.card-mint::before {
  background: radial-gradient(circle, rgba(0, 176, 155, 0.75), transparent 60%);
}

.card-gold::before {
  background: radial-gradient(circle, rgba(255, 210, 0, 0.65), transparent 60%);
}

.card-green::before {
  background: radial-gradient(circle, rgba(79, 172, 254, 0.75), transparent 60%);
}

/* Spinner */
.spinner {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 3px solid rgba(255, 255, 255, 0.55);
  border-top-color: rgba(255, 255, 255, 0.15);
  display: inline-block;
  animation: spin2 0.9s linear infinite;
}

@keyframes spin2 {
  to {
    transform: rotate(360deg);
  }
}

/* Footer */
.footer {
  margin-top: 16px;
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: center;
  padding: 10px 0 0;
  color: rgba(21, 21, 38, 0.62);
  font-family: 'Orbitron', sans-serif;
  font-weight: 800;
  letter-spacing: 1px;
  font-size: 0.85rem;
}

.footer-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #28a745;
  box-shadow: 0 0 12px rgba(40, 167, 69, 0.7);
  animation: blink 1.5s infinite;
}

@keyframes blink {

  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }

  50% {
    opacity: 0.55;
    transform: scale(0.85);
  }
}

/* Responsive */
@media (max-width: 980px) {
  .hero {
    grid-template-columns: 1fr;
  }

  .hero-actions {
    grid-template-columns: 1fr;
  }

  .grid {
    grid-template-columns: 1fr;
  }

  .hero-title {
    font-size: 2.2rem;
  }
}

@media (max-width: 520px) {
  .topbar {
    padding: 14px 14px;
  }

  .brand-text {
    font-size: 1.05rem;
  }

  .user-pill {
    display: none;
  }
}

.brand {
  display: flex;
  align-items: center;
  /* baseline -> center */
  gap: 20px;
  cursor: pointer;
  user-select: none;
}

/* ✅ 추가 */
.brand-logo {
  height: 50px;
  /* 기존 텍스트 로고 높이감에 맞춤 */
  width: auto;
  display: block;
  object-fit: contain;
  filter: drop-shadow(0 2px 10px rgba(106, 17, 203, 0.35));
}

@media (max-width: 520px) {
  .brand-logo {
    height: 22px;
  }
}
</style>