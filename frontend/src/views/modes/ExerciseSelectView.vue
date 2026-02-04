<template>
  <div class="select-wrap">
    <!-- Background -->
    <div class="floating-particles">
      <span
        v-for="n in 14"
        :key="n"
        class="particle"
        :style="getParticleStyle(n)"
      ></span>
    </div>
    <div class="bright-background">
      <div class="mesh-gradient"></div>
    </div>

    <!-- Header -->
    <header class="topbar">
      <div class="brand">
        <img :src="brandLogo" alt="FIT-BOSS" class="brand-logo" />
      </div>
      <button class="btn-outline" @click="goBack">
        <span>← 뒤로가기</span>
      </button>
    </header>

    <!-- Main Content -->
    <main class="content">
      <section class="hero glass">
        <div class="hero-content">
          <div class="system-status">
            <span class="status-icon">🏋️</span>
            <span class="typing-text">SELECT YOUR EXERCISE</span>
          </div>

          <h1 class="hero-title">
            <span class="shimmer" data-text="운동 종목 선택">운동 종목 선택</span>
          </h1>

          <p class="hero-sub">
            수행할 운동을 선택하세요. AI가 실시간으로 자세를 분석하고 피드백을 제공합니다.
          </p>
        </div>
      </section>

      <!-- Exercise Cards -->
      <section class="exercise-grid">
        <article
          v-for="exercise in exercises"
          :key="exercise.type"
          class="exercise-card glass"
          :class="exercise.cardClass"
          @click="selectExercise(exercise.type)"
        >
          <div class="card-glow" :style="{ background: exercise.glowColor }"></div>

          <div class="card-head">
            <span class="badge" :class="exercise.badgeClass">{{ exercise.badge }}</span>
            <span class="card-icon">{{ exercise.icon }}</span>
          </div>

          <h2 class="card-title">{{ exercise.name }}</h2>
          <p class="card-desc">{{ exercise.description }}</p>

          <div class="card-info">
            <div class="info-item">
              <span class="info-label">타겟 근육</span>
              <span class="info-value">{{ exercise.targetMuscle }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">난이도</span>
              <span class="info-value">{{ exercise.difficulty }}</span>
            </div>
          </div>

          <div class="card-foot">
            <span class="start-text">클릭하여 시작</span>
            <span class="arrow">→</span>
          </div>
        </article>
      </section>

      <footer class="footer">
        <span class="footer-dot"></span>
        <span class="footer-text">AI COACH READY</span>
      </footer>
    </main>
  </div>
</template>

<script setup>
import { ref } from "vue";
import { useRouter } from "vue-router";
import brandLogo from "/src/assets/fit-boss-logo.png";

const router = useRouter();

// 운동 종목 데이터
const exercises = ref([
  {
    type: "squat",
    name: "스쿼트",
    badge: "SQUAT",
    icon: "🦵",
    description: "하체 전체를 강화하는 기본 운동입니다. 허벅지, 엉덩이, 코어를 동시에 단련합니다.",
    targetMuscle: "햄스트링, 대퇴사두근",
    difficulty: "초급",
    cardClass: "card-squat",
    badgeClass: "badge-squat",
    glowColor: "radial-gradient(circle, rgba(255, 99, 132, 0.4), transparent 70%)",
    sportsId: 1,
  },
  {
    type: "dumbbell_curl",
    name: "덤벨 컬",
    badge: "DUMBBELL CURL",
    icon: "💪",
    description: "이두박근을 집중적으로 단련하는 상체 운동입니다. 팔 근력을 효과적으로 강화합니다.",
    targetMuscle: "이두박근",
    difficulty: "초급",
    cardClass: "card-curl",
    badgeClass: "badge-curl",
    glowColor: "radial-gradient(circle, rgba(54, 162, 235, 0.4), transparent 70%)",
    sportsId: 2,
  },
  {
    type: "side_lunge",
    name: "사이드 런지",
    badge: "SIDE LUNGE",
    icon: "🏃",
    description: "내전근과 외전근을 강화하는 측면 이동 운동입니다. 균형감각과 유연성을 향상시킵니다.",
    targetMuscle: "대퇴사두근, 내전근",
    difficulty: "중급",
    cardClass: "card-lunge",
    badgeClass: "badge-lunge",
    glowColor: "radial-gradient(circle, rgba(75, 192, 192, 0.4), transparent 70%)",
    sportsId: 3,
  },
]);

// 파티클 스타일 생성
const getParticleStyle = () => {
  const size = Math.random() * 5 + 2;
  return {
    left: `${Math.random() * 100}%`,
    top: `${Math.random() * 100}%`,
    width: `${size}px`,
    height: `${size}px`,
    animationDelay: `${Math.random() * 5}s`,
    animationDuration: `${Math.random() * 10 + 10}s`,
    opacity: Math.random() * 0.5 + 0.15,
  };
};

// 운동 선택 및 이동
const selectExercise = (exerciseType) => {
  const selected = exercises.value.find((e) => e.type === exerciseType);
  router.push({
    path: "/general-mode",
    query: {
      type: exerciseType,
      sportsId: selected?.sportsId || 1,
    },
  });
};

// 뒤로가기
const goBack = () => {
  router.push("/lobby");
};
</script>

<style scoped>
@import url("https://fonts.googleapis.com/css2?family=Orbitron:wght@400;700;900&family=Pretendard:wght@300;400;600;700;800&display=swap");

:root {
  --primary-color: #6a11cb;
  --secondary-color: #2575fc;
  --accent-color: #ff0080;
  --text-color-dark: #151526;
  --text-color-light: #ffffff;
  --glass-bg: rgba(255, 255, 255, 0.22);
  --glass-border: rgba(255, 255, 255, 0.42);
}

.select-wrap {
  min-height: 100vh;
  width: 100%;
  position: relative;
  overflow-x: hidden;
  font-family: "Pretendard", sans-serif;
  color: var(--text-color-dark);
}

/* Background */
.bright-background {
  position: fixed;
  inset: 0;
  z-index: 0;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
}

.mesh-gradient {
  position: absolute;
  top: -50%;
  left: -50%;
  width: 200%;
  height: 200%;
  background-image:
    radial-gradient(at 40% 20%, hsla(280, 100%, 74%, 1) 0px, transparent 50%),
    radial-gradient(at 80% 0%, hsla(189, 100%, 56%, 1) 0px, transparent 50%),
    radial-gradient(at 0% 50%, hsla(355, 85%, 80%, 1) 0px, transparent 50%),
    radial-gradient(at 80% 50%, hsla(240, 100%, 76%, 1) 0px, transparent 50%),
    radial-gradient(at 0% 100%, hsla(22, 100%, 77%, 1) 0px, transparent 50%),
    radial-gradient(at 80% 100%, hsla(242, 100%, 70%, 1) 0px, transparent 50%);
  background-size: 150% 150%;
  animation: meshMove 18s ease infinite alternate;
  opacity: 0.75;
  filter: blur(90px);
}

@keyframes meshMove {
  0% { background-position: 0% 0%; }
  100% { background-position: 100% 100%; }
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
  from { transform: translateY(0) rotate(0deg); }
  to { transform: translateY(-110vh) rotate(360deg); }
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

.brand-logo {
  height: 50px;
  width: auto;
  display: block;
  object-fit: contain;
  filter: drop-shadow(0 2px 10px rgba(106, 17, 203, 0.35));
}

.btn-outline {
  padding: 9px 18px;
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
  max-width: 1400px;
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
  padding: 24px 30px;
  margin-top: 10px;
  text-align: center;
}

.system-status {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-family: "Orbitron", sans-serif;
  font-weight: 800;
  padding: 8px 16px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.28);
  border: 1px solid rgba(255, 255, 255, 0.4);
  color: var(--primary-color);
}

.hero-title {
  margin: 14px 0 6px;
  font-family: "Orbitron", sans-serif;
  font-size: 2.4rem;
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
  background: linear-gradient(90deg, transparent 0%, rgba(255, 255, 255, 0.85) 50%, transparent 100%);
  background-size: 200% auto;
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  animation: shimmer 2.6s linear infinite;
}

@keyframes shimmer {
  to { background-position: 200% center; }
}

.hero-sub {
  margin: 0;
  color: rgba(255, 255, 255, 0.85);
  font-weight: 600;
  font-size: 1.05rem;
}

/* Exercise Grid */
.exercise-grid {
  margin-top: 20px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 20px;
}

.exercise-card {
  position: relative;
  padding: 24px;
  border-radius: 26px;
  cursor: pointer;
  transition: 0.35s cubic-bezier(0.175, 0.885, 0.32, 1.275);
  overflow: hidden;
}

.exercise-card:hover {
  transform: translateY(-8px) scale(1.02);
  box-shadow: 0 30px 80px rgba(0, 0, 0, 0.15);
  border-color: rgba(255, 255, 255, 0.7);
}

.card-glow {
  position: absolute;
  inset: -40%;
  opacity: 0.3;
  filter: blur(40px);
  transform: rotate(12deg);
  pointer-events: none;
}

.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  position: relative;
  z-index: 2;
}

.card-icon {
  font-size: 2.5rem;
  filter: drop-shadow(0 6px 14px rgba(0, 0, 0, 0.15));
}

.card-title {
  margin: 0;
  font-family: "Orbitron", sans-serif;
  font-weight: 900;
  letter-spacing: 0.5px;
  font-size: 1.6rem;
  color: #111126;
  position: relative;
  z-index: 2;
}

.card-desc {
  margin: 10px 0 16px;
  color: rgba(21, 21, 38, 0.75);
  font-weight: 600;
  line-height: 1.45;
  font-size: 0.95rem;
  position: relative;
  z-index: 2;
}

.card-info {
  display: flex;
  gap: 16px;
  margin-bottom: 16px;
  position: relative;
  z-index: 2;
}

.info-item {
  flex: 1;
  background: rgba(255, 255, 255, 0.35);
  border-radius: 12px;
  padding: 10px 12px;
  text-align: center;
}

.info-label {
  display: block;
  font-size: 0.7rem;
  font-weight: 700;
  color: rgba(21, 21, 38, 0.6);
  letter-spacing: 0.5px;
  text-transform: uppercase;
}

.info-value {
  display: block;
  font-size: 0.9rem;
  font-weight: 800;
  color: #111126;
  margin-top: 2px;
}

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.3);
  position: relative;
  z-index: 2;
}

.start-text {
  font-weight: 700;
  color: rgba(21, 21, 38, 0.7);
  font-size: 0.9rem;
}

.arrow {
  font-weight: 900;
  font-size: 1.4rem;
  color: rgba(21, 21, 38, 0.7);
  transition: transform 0.3s;
}

.exercise-card:hover .arrow {
  transform: translateX(5px);
}

/* Badges */
.badge {
  font-family: "Orbitron", sans-serif;
  font-weight: 900;
  letter-spacing: 1px;
  font-size: 0.7rem;
  padding: 6px 12px;
  border-radius: 999px;
  color: #fff;
  border: 1px solid rgba(255, 255, 255, 0.35);
}

.badge-squat {
  background: linear-gradient(45deg, #ff6384, #ff416c);
}

.badge-curl {
  background: linear-gradient(45deg, #36a2eb, #4facfe);
}

.badge-lunge {
  background: linear-gradient(45deg, #4bc0c0, #00b09b);
}

/* Footer */
.footer {
  margin-top: 24px;
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: center;
  padding: 10px 0 0;
  color: rgba(255, 255, 255, 0.8);
  font-family: "Orbitron", sans-serif;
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
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.55; transform: scale(0.85); }
}

/* Responsive */
@media (max-width: 1100px) {
  .exercise-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

@media (max-width: 720px) {
  .exercise-grid {
    grid-template-columns: 1fr;
  }
  .hero-title {
    font-size: 1.8rem;
  }
}
</style>
