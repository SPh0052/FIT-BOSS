<template>
  <div class="general-mode-container">
    <!-- 1. Background Webcam Feed -->
    <video
      ref="videoElement"
      class="webcam-feed"
      autoplay
      playsinline
      muted
    ></video>

    <!-- Dark overlay for better text visibility -->
    <div class="overlay-dim"></div>

    <!-- 2. Header / Top Bar -->
    <header class="top-status-bar">
      <!-- Badge Removed -->
      <div class="timer">
        {{ formattedTime }}
      </div>
      <button class="btn-close" @click="handleExit">EXIT</button>
    </header>

    <!-- 3. Bottom Area: Unified Reps & AI Coach -->
    <footer class="bottom-status-panel glass-panel">
      <!-- Repetition Counter -->
      <div class="counter-section">
        <div class="counter-label">REPS</div>
        <div class="counter-value">
          <span class="current">{{ repCount }}</span>
          <span class="total">/ {{ targetReps }}</span>
        </div>
        <div class="set-info">SET {{ setCheck }}</div>
      </div>

      <!-- Divider -->
      <div class="panel-divider"></div>

      <!-- AI Feedback -->
      <div class="feedback-section">
        <div class="feedback-label">AI COACH</div>
        <div class="feedback-text" :class="{ 'text-warn': isWarn }">
          "{{ feedbackText }}"
        </div>
      </div>
    </footer>

    <!-- 4. Right Area: Reference & Charts -->
    <div class="right-panel">
      <!-- Reference Pose (Top-Right) -->
      <div class="reference-box glass-panel">
        <div class="panel-header">REFERENCE POSE</div>
        <div class="reference-content">
          <!-- Image Display -->
          <div
            class="model-display"
            v-if="currentPoseName === 'Standard Squat'"
          >
            <img
              src="../../assets/squat_pose02.gif"
              alt="Squat Pose"
              class="pose-img"
            />
            <div class="pose-label">{{ currentPoseName }}</div>
          </div>
          <!-- Text Fallback for others -->
          <div class="model-placeholder" v-else>
            <span class="model-icon">🧘</span>
            <span>{{ currentPoseName }}</span>
          </div>
        </div>
      </div>

      <!-- Real-time Analysis Charts (Bottom-Right) -->
      <div class="chart-box glass-panel mt-4">
        <div class="panel-header">REAL-TIME ANALYSIS</div>
        <div class="chart-container">
          <Line :data="chartData" :options="chartOptions" />
        </div>
        <div class="metrics-summary">
          <div class="metric-item">
            <span class="label">근육 활성도</span>
            <span class="value">{{ currentEMG }}%</span>
          </div>
          <div class="metric-item">
            <span class="label">정확도</span>
            <span class="value text-mint">{{ currentAccuracy }}%</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed } from "vue";
import { useRouter } from "vue-router";
import axios from "axios";
import Swal from "sweetalert2";

// Chart.js Setup
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
} from "chart.js";
import { Line } from "vue-chartjs";

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
);

const router = useRouter();
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;

// -- 설정 변수 --
const useRealData = ref(true); // true: 백엔드 웹소켓 데이터 사용, false: 내부 시뮬레이션 데이터 사용

// -- 상태 변수 (State Variables) --
const videoElement = ref(null);
const stream = ref(null);
const intervalId = ref(null);
const timerInterval = ref(null);
const socket = ref(null);

// 세션 정보 (Session Info)
const sessionId = ref(null);
const userId = ref(null);

const repCount = ref(0);
const targetReps = ref(3); // 목표 횟수 넉넉하게 설정
const setCheck = ref(1);
const feedbackText = ref("준비 자세를 취해주세요.");
const isWarn = ref(false);
const startTime = ref(Date.now());
const elapsedTime = ref(0);

const currentPoseName = ref("Standard Squat"); // 동적 포즈 이름

const currentEMG = ref(0);
const currentAccuracy = ref(0);

// 차트 데이터 설정 (Chart Data Config)
const maxDataPoints = 20;
const chartLabels = ref(Array(maxDataPoints).fill(""));
const emgDataPoints = ref(Array(maxDataPoints).fill(0));
const accDataPoints = ref(Array(maxDataPoints).fill(0));

const chartData = computed(() => ({
  labels: chartLabels.value,
  datasets: [
    {
      label: "Muscle Activity",
      backgroundColor: "rgba(255, 99, 132, 0.2)",
      borderColor: "#ff6384",
      data: emgDataPoints.value,
      tension: 0.4,
      pointRadius: 0,
    },
    {
      label: "Accuracy",
      backgroundColor: "rgba(75, 192, 192, 0.2)",
      borderColor: "#4bc0c0",
      data: accDataPoints.value,
      tension: 0.4,
      pointRadius: 0,
    },
  ],
}));

const chartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  scales: {
    y: {
      beginAtZero: true,
      max: 100,
      min: 0,
      grid: { color: "rgba(255, 255, 255, 0.1)" },
      ticks: { color: "#ccc" },
    },
    x: {
      display: false,
    },
  },
  plugins: {
    legend: {
      labels: { color: "#fff" },
    },
  },
  animation: false,
};

// -- Functions --

const formattedTime = computed(() => {
  const totalSeconds = Math.floor(elapsedTime.value / 1000);
  const m = Math.floor(totalSeconds / 60)
    .toString()
    .padStart(2, "0");
  const s = (totalSeconds % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
});

// 사용자 ID 가져오기
const getUserId = async () => {
  const token = localStorage.getItem("accessToken");
  if (!token) return 1;
  try {
    const res = await axios.get(`${API_BASE_URL}/users/me/profile`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    return res.data.user_id;
  } catch (e) {
    console.error("User fetch failed", e);
    return 1;
  }
};

// 웹캠 시작
const startWebcam = async () => {
  try {
    stream.value = await navigator.mediaDevices.getUserMedia({
      video: { width: 1280, height: 720, facingMode: "user" },
    });
    if (videoElement.value) {
      videoElement.value.srcObject = stream.value;
    }
  } catch (err) {
    console.error("Webcam Error:", err);
    Swal.fire("Camera Error", "카메라를 실행할 수 없습니다.", "error");
  }
};

// 세션 시작 (백엔드 연동)
const startSession = async () => {
  try {
    const res = await axios.post(
      `${API_BASE_URL}/realtime/session/start`,
      {
        user_id: userId.value,
        sports_id: 1, // 1: SideLunge, 2: DumbbellCurl, 3: Squat
      },
    );
    if (res.data.success) {
      sessionId.value = res.data.session_id;
      console.log("Session Started:", sessionId.value);
    }
  } catch (e) {
    console.error("Session Start Error", e);
  }
};

// [WebSocket] 실제 데이터 수신 연결
const connectWebSocket = () => {
  const wsProtocol = window.location.protocol === "https:" ? "wss" : "ws";
  
  // API_BASE_URL에서 도메인(Host)만 추출
  // 예: https://i14e102.p.ssafy.io/api/v1 -> i14e102.p.ssafy.io
  let host = "";
  try {
      const urlObj = new URL(API_BASE_URL);
      host = urlObj.host;
  } catch (e) {
      // Fallback for relative URLs or errors
      host = window.location.host; 
  }

  const wsUrl = `${wsProtocol}://${host}/ws/exercise/${userId.value}`;

  console.log("Connecting to WebSocket:", wsUrl);
  socket.value = new WebSocket(wsUrl);

  socket.value.onopen = () => {
    console.log("WebSocket Connected");
  };

  socket.value.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      console.log("[WS Recv]", data);

      if (data) {
        // 1. 차트/메트릭 업데이트
        updateChartData(data.avg_emg || 0, data.accuracy || 0);

        // 2. 카운트 업데이트
        if (data.rep_count !== undefined) {
          repCount.value = data.rep_count;
        }

        // 3. 세트 업데이트
        if (data.set_count !== undefined) {
            setCheck.value = data.set_count;
        }

        // 4. 피드백 텍스트 (단순 예시)
        if (data.accuracy < 50) {
            feedbackText.value = "자세를 조금 더 정확하게 잡아주세요!";
            isWarn.value = true;
        } else {
            feedbackText.value = "아주 좋습니다! 계속하세요.";
            isWarn.value = false;
        }
      }
    } catch (e) {
      console.error("WS Message Parse Error:", e);
    }
  };

  socket.value.onclose = () => {
    console.log("WebSocket Disconnected. Reconnecting in 3s...");
    setTimeout(() => {
        if (useRealData.value) connectWebSocket();
    }, 3000);
  };
  
  socket.value.onerror = (err) => {
      console.error("WebSocket Error:", err);
  };
};

const updateChartData = (emg, acc) => {
    currentEMG.value = emg;
    currentAccuracy.value = acc;

    emgDataPoints.value.push(emg);
    emgDataPoints.value.shift();
    accDataPoints.value.push(acc);
    accDataPoints.value.shift();
};

// AI 데이터 시뮬레이션 (Fake AI) - Fallback
const simulateAIData = async () => {
  // 1. 랜덤 데이터 생성
  const emg = Math.floor(Math.random() * 40) + 30;
  const acc = Math.floor(Math.random() * 20) + 80;

  // 상태 업데이트
  updateChartData(emg, acc);

  // 횟수 카운팅 시뮬레이션
  if (Math.random() > 0.95 && repCount.value < targetReps.value) {
    repCount.value++;
    // 백엔드 전송 시뮬레이션은 생략 (실제 데이터 모드가 아니므로)
  }
};

// 나가기 처리 (Cleanup & Navigation)
const handleExit = async () => {
  // 1. 리소스 정리 (웹캠, 타이머, 소켓)
  if (stream.value) {
    stream.value.getTracks().forEach((track) => track.stop());
    stream.value = null;
  }
  if (intervalId.value) clearInterval(intervalId.value);
  if (timerInterval.value) clearInterval(timerInterval.value);
  if (socket.value) {
      socket.value.onclose = null; // 재연결 방지
      socket.value.close();
  }

  // 2. 세션 종료 요청
  if (sessionId.value && userId.value) {
    try {
      await axios.post(`${API_BASE_URL}/api/v1/realtime/session/end`, {
        user_id: userId.value,
        session_id: sessionId.value,
      });
    } catch (e) {
        console.error("Session end error:", e);
    }
  }

  // 3. 로비로 이동
  window.location.href = "/lobby";
};

onMounted(async () => {
  userId.value = await getUserId();
  await startWebcam();
  await startSession();

  if (useRealData.value) {
      connectWebSocket();
  } else {
      intervalId.value = setInterval(simulateAIData, 1000);
  }

  timerInterval.value = setInterval(() => {
    elapsedTime.value = Date.now() - startTime.value;
  }, 1000);
});

onUnmounted(() => {
  if (stream.value) {
    stream.value.getTracks().forEach((track) => track.stop());
  }
  if (intervalId.value) clearInterval(intervalId.value);
  if (timerInterval.value) clearInterval(timerInterval.value);
  if (socket.value) {
      socket.value.close();
  }
});
</script>

<style scoped>
/* Fonts */
@import url("https://fonts.googleapis.com/css2?family=Orbitron:wght@400;700;900&family=Pretendard:wght@300;400;700&display=swap");

.general-mode-container {
  position: relative;
  width: 100vw;
  height: 100vh;
  overflow: hidden;
  background-color: #000;
  font-family: "Pretendard", sans-serif;
  color: #fff;
}

/* Webcam Background */
.webcam-feed {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  z-index: 0;
  transform: scaleX(-1); /* Mirror effect */
}

.overlay-dim {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    to bottom,
    rgba(0, 0, 0, 0.4) 0%,
    transparent 30%,
    transparent 70%,
    rgba(0, 0, 0, 0.9) 100%
  );
  z-index: 1;
  pointer-events: none;
}

/* Top Bar */
.top-status-bar {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  z-index: 100;
  display: flex;
  justify-content: flex-end; /* right-align exit/timer */
  align-items: center;
  padding: 20px 30px;
  gap: 20px;
}

.timer {
  font-family: "Orbitron", sans-serif;
  font-size: 1.5rem;
  font-weight: 700;
}

.btn-close {
  background: transparent;
  border: 1px solid rgba(255, 255, 255, 0.5);
  color: #fff;
  padding: 8px 24px;
  border-radius: 30px;
  font-weight: 600;
  cursor: pointer;
  transition: 0.2s;
  display: flex;
  justify-content: center;
  align-items: center;
  line-height: 1;
}
.btn-close:hover {
  background: rgba(255, 255, 255, 0.2);
}

/* Bottom Status Panel (Unified) */
.bottom-status-panel {
  position: absolute;
  bottom: 30px;
  left: 30px; /* Moved to Left */
  transform: none; /* Removed Center Transform */
  width: auto;
  min-width: 450px;
  max-width: 55vw; /* Prevent overlap with right panel */
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: flex-start; /* Align content leftish or center */
  gap: 30px; /* Add gap between sections */
  padding: 12px 30px; /* Reduced vertical padding */
}

/* Counter Section */
.counter-section {
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 100px;
}
.counter-label {
  font-family: "Orbitron", sans-serif;
  color: #aaa;
  font-size: 0.8rem;
  letter-spacing: 2px;
}
.counter-value {
  font-family: "Orbitron", sans-serif;
  font-size: 2.2rem; /* Reduced for slimness */
  font-weight: 900;
  line-height: 1;
  margin: 2px 0; /* Tighten margin */
  background: linear-gradient(135deg, #fff 30%, #a5b4fc 100%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
.counter-value .total {
  font-size: 1.1rem;
  color: rgba(255, 255, 255, 0.4);
  -webkit-text-fill-color: rgba(255, 255, 255, 0.4);
}
.set-info {
  font-size: 0.85rem;
  font-weight: 700;
  color: #a5b4fc;
}

/* Divider */
.panel-divider {
  width: 1px;
  height: 45px; /* Reduced height */
  background: rgba(255, 255, 255, 0.2);
}

/* Feedback Section */
.feedback-section {
  flex: 1;
  text-align: left; /* Align text left for subtitle feel */
  padding: 0 10px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.feedback-label {
  font-size: 0.7rem;
  font-weight: 700;
  color: #00ff88;
  margin-bottom: 2px;
}
.feedback-text {
  font-size: 1.2rem;
  font-weight: 600;
  word-break: keep-all;
  line-height: 1.2;
}
.text-warn {
  color: #ffcc00;
}

/* Right Panel Components */
.right-panel {
  position: absolute;
  right: 30px; /* Give some margin */
  top: 55%;
  transform: translateY(-50%);
  width: 38%; /* Increased width */
  min-width: 350px;
  max-width: 600px; /* Increased max-width */
  height: 85%; /* Increased Height */
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 15px;
  z-index: 10;
}

.glass-panel {
  background: rgba(20, 20, 30, 0.75);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border: 0.5px solid rgba(255, 255, 255, 0.15); /* Thinner border */
  border-radius: 16px;
  padding: 15px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
}

.panel-header {
  font-family: "Orbitron", sans-serif;
  font-size: 0.8rem;
  color: rgba(255, 255, 255, 0.6);
  margin-bottom: 8px;
  border-bottom: 0.5px solid rgba(255, 255, 255, 0.1); /* Thinner border */
  padding-bottom: 6px;
}

.reference-box {
  flex: 1.2; /* Reduced flex to reduce vertical height relative to charts */
  display: flex;
  flex-direction: column;
}
.reference-content {
  flex: 1;
  background: rgba(0, 0, 0, 0.3);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  justify-content: center;
  align-items: flex-end; /* Align bottom to minimize gap with label */
  position: relative;
}
.model-display {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  position: relative;
}
.pose-img {
  width: 100%;
  height: 100%;
  max-height: 100%;
  object-fit: contain;
  padding: 0;
  transform: scale(1.6) translateY(20px); /* Zoom in more and push down */
  transform-origin: center bottom;
}
.pose-label {
  position: absolute;
  bottom: 0;
  left: 0;
  width: 100%;
  text-align: center;
  font-family: "Orbitron", sans-serif;
  color: rgba(255, 255, 255, 0.9);
  font-size: 1rem;
  padding: 6px 0;
  background: linear-gradient(to top, rgba(0, 0, 0, 0.8), transparent);
  z-index: 5;
}

.metric-item .value {
  font-family: "Orbitron", sans-serif;
  font-size: 1.1rem;
}
</style>
