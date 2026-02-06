<template>
  <div class="general-mode-container">
    <canvas
      ref="canvasElement"
      class="ai-canvas"
      :class="{ 'hidden': !hasAIFrame && !useRealData }"
    ></canvas>

    <video
      ref="videoElement"
      class="webcam-feed"
      :class="{ 'hidden': useRealData }"
      autoplay
      playsinline
      muted
    ></video>

    <div class="ai-loading" v-if="useRealData && !hasAIFrame">
      <div class="loading-spinner"></div>
      <div class="loading-text">AI 카메라 연결 중...</div>
      <div class="loading-sub">{{ exerciseConfig.name }} 모델 로딩</div>
    </div>

    <div class="overlay-dim"></div>

    <header class="top-status-bar">
      <div class="exercise-badge">
        <span class="badge-icon">{{ exerciseConfig.icon }}</span>
        <span class="badge-text">{{ exerciseConfig.name }}</span>
      </div>
      <div class="timer">
        {{ formattedTime }}
      </div>
      <button class="btn-close" @click="handleExit">EXIT</button>
    </header>

    <transition name="error-slide">
      <div class="error-alert-bar" v-if="errorDetected">
        <div class="error-alert-icon">&#9888;</div>
        <div class="error-alert-content">
          <div
            class="error-alert-item"
            v-for="err in errorList"
            :key="err.name"
          >
            <span class="error-label">{{ err.label }}</span>
            <span class="error-prob">{{ Math.round(err.prob * 100) }}%</span>
          </div>
        </div>
      </div>
    </transition>

    <footer class="bottom-status-panel glass-panel">
      <div class="counter-section">
        <div class="counter-label">REPS</div>
        <div class="counter-value">
          <span class="current">{{ repCount }}</span>
          <span class="total">/ {{ targetReps }}</span>
        </div>
        <div class="set-info">SET {{ setCheck }}</div>
      </div>

      <div class="panel-divider"></div>

      <div class="feedback-section">
        <div class="feedback-label">AI COACH</div>
        <div class="feedback-text" :class="{ 'text-warn': isWarn }">
          "{{ feedbackText }}"
        </div>
      </div>
    </footer>

    <div class="right-panel">
      <div class="reference-box glass-panel">
        <div class="panel-header">REFERENCE POSE</div>
        <div class="reference-content">
          <div class="model-display" v-if="exerciseConfig.image">
            <img
              :src="exerciseConfig.image"
              :alt="exerciseConfig.name"
              class="pose-img"
              :class="{ 'focus-upper': exerciseType === 'dumbbell_curl' }"
            />
            <div class="pose-label">{{ exerciseConfig.name }}</div>
          </div>
          <div class="model-placeholder" v-else>
            <span class="model-icon">{{ exerciseConfig.icon }}</span>
            <span>{{ exerciseConfig.name }}</span>
          </div>
        </div>
      </div>

      <div class="chart-box glass-panel">
        <div class="panel-header">REAL-TIME ANALYSIS</div>

        <div class="bar-graph-container">
          <div class="bar-item">
            <div class="bar-label">
              <span class="label-icon">💪</span>
              <span class="label-text">근활성도</span>
            </div>
            <div class="bar-wrapper">
              <div class="bar-track">
                <div
                  class="bar-fill bar-emg"
                  :style="{ height: `${currentEMG}%` }"
                ></div>
              </div>
              <div class="bar-value">{{ currentEMG }}%</div>
            </div>
          </div>

          <div class="bar-item">
            <div class="bar-label">
              <span class="label-icon">🎯</span>
              <span class="label-text">정확도</span>
            </div>
            <div class="bar-wrapper">
              <div class="bar-track">
                <div
                  class="bar-fill bar-acc"
                  :style="{ height: `${currentAccuracy}%` }"
                ></div>
              </div>
              <div class="bar-value text-mint">{{ currentAccuracy }}%</div>
            </div>
          </div>
        </div>

        <div class="chart-container">
          <Line :data="chartData" :options="chartOptions" />
        </div>

        <div class="metrics-summary">
          <div class="metric-item">
            <span class="label">L-EMG</span>
            <span class="value">{{ leftEMG }}%</span>
          </div>
          <div class="metric-item">
            <span class="label">R-EMG</span>
            <span class="value">{{ rightEMG }}%</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, shallowRef, markRaw, onMounted, onUnmounted, computed } from "vue";
import { useRouter, useRoute } from "vue-router";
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

// Import exercise images
import squatGif from "../../assets/squat_pose02.gif";
import curlGif from "../../assets/dumbell_curl_pose.gif";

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
const route = useRoute();
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;

// ============================================================
// Throttling 설정 (Vue 반응형 업데이트 최적화)
// ============================================================
const DATA_UPDATE_INTERVAL = 100;  // Vue 상태 업데이트 간격 (ms)
let lastDataUpdateTime = 0;
let pendingData = null;  // 대기 중인 데이터

// -- 운동 설정 데이터 --
const exerciseConfigs = {
  squat: {
    type: "squat",
    name: "스쿼트",
    icon: "🦵",
    image: squatGif,
    sportsId: 1,
    targetMuscle: "햄스트링",
  },
  dumbbell_curl: {
    type: "dumbbell_curl",
    name: "덤벨 컬",
    icon: "💪",
    image: curlGif,
    sportsId: 2,
    targetMuscle: "이두박근",
  },
  side_lunge: {
    type: "side_lunge",
    name: "사이드 런지",
    icon: "🏃",
    image: null,
    sportsId: 3,
    targetMuscle: "대퇴사두근",
  },
};

// -- 현재 운동 설정 --
const exerciseType = ref("squat");
const exerciseConfig = computed(() => {
  return exerciseConfigs[exerciseType.value] || exerciseConfigs.squat;
});

// -- 설정 변수 --
const useRealData = ref(true); // true: 백엔드 WebSocket 사용

// -- 상태 변수 (State Variables) --
const videoElement = ref(null);
const canvasElement = ref(null);    // AI 프레임 렌더링용 Canvas
const hasAIFrame = ref(false);      // AI 프레임 수신 여부
const stream = ref(null);
const intervalId = ref(null);
const timerInterval = ref(null);

// WebSocket - shallowRef 사용 (내부 프로퍼티는 반응형 추적 안함)
const socket = shallowRef(null);

// Canvas 렌더링용 Image 객체 - Vue 반응형에서 제외
let frameImage = null;  // onMounted에서 초기화
let canvasCtx = null;   // Canvas 2D context 캐싱

// ============================================================
// [Web Ver.] 프레임 전송을 위한 변수 (캡처용)
// ============================================================
let captureCanvas = null;
let captureCtx = null;
let sendInterval = null;

// ============================================================
// 렌더링 최적화 (requestAnimationFrame 기반 큐 관리)
// ============================================================
const FRAME_THROTTLE_INTERVAL = 50;  // 50ms 간격 (약 20fps 목표)
let lastFrameRenderTime = 0;         // 마지막 프레임 렌더링 시간
let isRendering = false;             // 현재 렌더링 중인지 플래그
let pendingFrame = null;             // 대기 중인 프레임 (최신 것만 유지)
let animationFrameId = null;         // requestAnimationFrame ID
let frameLoopActive = false;         // 프레임 루프 활성화 여부

// 세션 정보 (Session Info)
const sessionId = ref(null);
const userId = ref(null);

const repCount = ref(0);
const targetReps = ref(3);
const setCheck = ref(1);
const feedbackText = ref("준비 자세를 취해주세요.");
const isWarn = ref(false);
const startTime = ref(Date.now());
const elapsedTime = ref(0);

// EMG & Accuracy 데이터
const currentEMG = ref(0);
const currentAccuracy = ref(0);
const leftEMG = ref(0);
const rightEMG = ref(0);

// 오류 검출 데이터
const errorDetected = ref(false);
const errorList = ref([]);  // [{name, prob, label}, ...]

// 차트 데이터 설정 (Chart Data Config)
// shallowRef 사용: 배열 내부 변경은 추적하지 않고 배열 교체만 추적
const maxDataPoints = 20;
const chartLabels = shallowRef(Array(maxDataPoints).fill(""));
const emgDataPoints = shallowRef(Array(maxDataPoints).fill(0));
const accDataPoints = shallowRef(Array(maxDataPoints).fill(0));

const chartData = computed(() => ({
  labels: chartLabels.value,
  datasets: [
    {
      label: "EMG",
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
      ticks: { color: "#ccc", font: { size: 10 } },
    },
    x: {
      display: false,
    },
  },
  plugins: {
    legend: {
      display: false,
    },
  },
  animation: false,
};

// -- Functions --

const formattedTime = computed(() => {
  const totalSeconds = Math.floor(elapsedTime.value / 1000);
  const m = Math.floor(totalSeconds / 60).toString().padStart(2, "0");
  const s = (totalSeconds % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
});

// Query 파라미터에서 운동 타입 가져오기
const initExerciseType = () => {
  const typeParam = route.query.type;
  if (typeParam && exerciseConfigs[typeParam]) {
    exerciseType.value = typeParam;
  }
  console.log(`[Exercise] Type: ${exerciseType.value}, SportsId: ${exerciseConfig.value.sportsId}`);
};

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

// 웹캠 시작 (브라우저 권한 획득)
const startWebcam = async () => {
  try {
    // 배포 환경 호환성을 위해 facingMode 설정
    stream.value = await navigator.mediaDevices.getUserMedia({
      video: { width: 1280, height: 720, facingMode: "user" },
    });
    if (videoElement.value) {
      videoElement.value.srcObject = stream.value;
    }
  } catch (err) {
    console.error("Webcam Error:", err);
    Swal.fire("Camera Error", "카메라를 실행할 수 없습니다. 권한을 확인해주세요.", "error");
  }
};

// 세션 시작 (백엔드 연동)
const startSession = async () => {
  try {
    const res = await axios.post(
      `${API_BASE_URL}/realtime/session/start`,
      {
        user_id: userId.value,
        sports_id: exerciseConfig.value.sportsId,
      },
    );
    if (res.data.success) {
      sessionId.value = res.data.session_id;
      console.log("Session Started:", sessionId.value);
    }
  } catch (e) {
    console.error("Session Start Error:", e);
    sessionId.value = `fallback_${userId.value}_${Date.now()}`;
    console.warn("Using fallback session_id:", sessionId.value);
  }
};

// AI 추론 시작 (자동)
const startAIInference = async () => {
  try {
    console.log(`[AI] Starting inference for ${exerciseType.value}...`);
    const res = await axios.post(`${API_BASE_URL}/realtime/ai/start`, {
      user_id: userId.value,
      exercise_type: exerciseType.value,
      session_id: sessionId.value,
      camera_index: 0,
    });
    if (res.data.success) {
      console.log(`[AI] Inference started: PID=${res.data.pid}`);
    } else {
      console.error("[AI] Failed to start:", res.data.message);
    }
  } catch (e) {
    console.error("[AI] Start Error:", e);
  }
};

// AI 추론 종료
const stopAIInference = async () => {
  try {
    console.log("[AI] Stopping inference...");
    const res = await axios.post(`${API_BASE_URL}/realtime/ai/stop`, {
      user_id: userId.value,
    });
    console.log("[AI] Stop result:", res.data.message);
  } catch (e) {
    console.error("[AI] Stop Error:", e);
  }
};

// [WebSocket] 실제 데이터 수신 연결 및 프레임 전송
const connectWebSocket = () => {
  const wsProtocol = window.location.protocol === "https:" ? "wss" : "ws";

  // 배포 환경 호스트 주소 파싱
  let host = window.location.host; 

  const wsUrl = `${wsProtocol}://${host}/ws/exercise/${userId.value}`;
  console.log("Connecting to WebSocket:", wsUrl);

  const ws = markRaw(new WebSocket(wsUrl));
  socket.value = ws;

  ws.onopen = () => {
    console.log("WebSocket Connected");
    // [중요] 연결 성공 시 프레임 전송 시작 (웹 환경 필수)
    startSendingFrames();
  };

  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);

      if (data.type === "ping") return;

      // 1. FRAME 타입 메시지 처리
      if (data.type === "FRAME" && data.frame) {
        const now = performance.now();
        if (now - lastFrameRenderTime >= FRAME_THROTTLE_INTERVAL) {
          lastFrameRenderTime = now;
          renderAIFrame(data.frame);
        } else {
          pendingFrame = data.frame;
        }
        return; 
      }

      // 2. REALTIME_DATA 타입 메시지 처리
      if (data.type === "REALTIME_DATA") {
        processRealtimeData(data);
        return;
      }

      // 3. 레거시 통합 메시지 지원
      if (data.frame) {
        const now = performance.now();
        if (now - lastFrameRenderTime >= FRAME_THROTTLE_INTERVAL) {
          lastFrameRenderTime = now;
          renderAIFrame(data.frame);
        } else {
          pendingFrame = data.frame;
        }
      }

      if (data.left_emg !== undefined || data.accuracy !== undefined) {
        processRealtimeData(data);
      }
    } catch (e) {
      console.error("WS Message Parse Error:", e);
    }
  };

  ws.onclose = () => {
    console.log("WebSocket Disconnected. Reconnecting in 3s...");
    stopSendingFrames(); // 연결 끊김 -> 전송 중단
    setTimeout(() => {
      if (useRealData.value) connectWebSocket();
    }, 3000);
  };

  ws.onerror = (err) => {
    console.error("WebSocket Error:", err);
  };
};

// [신규] 프레임 전송 함수 (웹캠 영상을 서버로 쏨)
const startSendingFrames = () => {
  // 중복 실행 방지
  if (sendInterval) clearInterval(sendInterval);
  
  // 캡처용 캔버스 생성 (메모리상에만 존재)
  if (!captureCanvas) {
    captureCanvas = document.createElement('canvas');
    captureCanvas.width = 640;  // 전송 해상도 (적절한 크기로 조절)
    captureCanvas.height = 480;
    captureCtx = captureCanvas.getContext('2d');
  }

  // 약 15~20fps로 전송 (66ms 간격)
  // 너무 빠르면 네트워크/서버 부하 발생
  sendInterval = setInterval(() => {
    if (!socket.value || socket.value.readyState !== WebSocket.OPEN) return;
    if (!videoElement.value || videoElement.value.readyState < 2) return; // 비디오 준비 안됨

    // 1. 현재 비디오 프레임을 캔버스에 그림
    captureCtx.drawImage(videoElement.value, 0, 0, captureCanvas.width, captureCanvas.height);
    
    // 2. JPEG Base64 변환 (화질 0.5)
    const base64Data = captureCanvas.toDataURL('image/jpeg', 0.5);
    
    // 3. 데이터 전송 (헤더 제거 로직 포함)
    // 백엔드가 "data:image/jpeg;base64," 헤더를 처리하는지 확인 필요.
    // 보통은 헤더를 떼고 보내거나, JSON 전체를 보냄. 여기서는 JSON으로 보냄.
    const payload = JSON.stringify({
      type: "FRAME",
      // 헤더 제거가 필요하다면 .split(',')[1] 사용. 현재는 통째로 전송.
      image: base64Data 
    });
    
    socket.value.send(payload);
    
  }, 66);
};

// 프레임 전송 중단
const stopSendingFrames = () => {
  if (sendInterval) {
    clearInterval(sendInterval);
    sendInterval = null;
  }
};

// Throttled 데이터 처리
const processRealtimeData = (data) => {
  const now = performance.now();
  pendingData = data;
  if (now - lastDataUpdateTime < DATA_UPDATE_INTERVAL) {
    return;
  }
  lastDataUpdateTime = now;
  applyDataToVueState(pendingData);
  pendingData = null;
};

// 실제 Vue 상태 업데이트
const applyDataToVueState = (data) => {
  if (data.left_emg !== undefined) leftEMG.value = data.left_emg;
  if (data.right_emg !== undefined) rightEMG.value = data.right_emg;

  const avgEmg = data.avg_emg || Math.round((data.left_emg + data.right_emg) / 2);
  const accuracy = data.accuracy !== undefined ? data.accuracy : 0;

  currentEMG.value = avgEmg;
  currentAccuracy.value = accuracy;

  const newEmgData = [...emgDataPoints.value.slice(1), avgEmg];
  const newAccData = [...accDataPoints.value.slice(1), accuracy];
  emgDataPoints.value = newEmgData;
  accDataPoints.value = newAccData;

  if (data.rep_count !== undefined) repCount.value = data.rep_count;
  if (data.set_count !== undefined) setCheck.value = data.set_count;

  const errorLabels = {
    elbow_forward: "팔꿈치가 앞으로 나갑니다",
    body_swing: "몸 반동을 줄이세요",
    knee_valgus: "무릎이 안쪽으로 모입니다",
    depth_shallow: "더 깊이 앉으세요",
    weight_shift: "좌우 균형을 맞추세요",
  };

  const currentPhase = data.phase || "UNKNOWN";
  const isActivePhase = !["READY", "UNKNOWN"].includes(currentPhase);

  if (data.errors && isActivePhase) {
    const detected = [];
    const ERROR_THRESHOLD = 0.65;
    for (const [name, prob] of Object.entries(data.errors)) {
      if (prob > ERROR_THRESHOLD) {
        detected.push({ name, prob, label: errorLabels[name] || name });
      }
    }
    errorDetected.value = detected.length > 0;
    errorList.value = detected;

    if (detected.length > 0) {
      const top = detected.sort((a, b) => b.prob - a.prob)[0];
      feedbackText.value = top.label;
      isWarn.value = true;
      return;
    }
  } else if (!isActivePhase) {
    errorDetected.value = false;
    errorList.value = [];
  }

  if (data.phase && data.phase !== "UNKNOWN") {
    const phaseText = {
      "READY": "준비 자세입니다.",
      "DOWN": "내려가는 중...",
      "BOTTOM": "최저점! 힘을 주세요!",
      "UP": "올라오세요!",
    };
    feedbackText.value = phaseText[data.phase] || feedbackText.value;
  }

  if (accuracy < 50) {
    feedbackText.value = "자세를 조금 더 정확하게 잡아주세요!";
    isWarn.value = true;
  } else if (accuracy < 70) {
    feedbackText.value = "좋아요! 조금 더 자세에 집중하세요.";
    isWarn.value = false;
  } else {
    isWarn.value = false;
  }
};

// AI 프레임 렌더링 로직 (Canvas)
const drawFrameToCanvas = () => {
  if (!pendingFrame || !canvasElement.value || !frameImage) {
    isRendering = false;
    return;
  }

  if (!canvasCtx) {
    canvasCtx = canvasElement.value.getContext("2d", { alpha: false });
  }

  const canvas = canvasElement.value;
  const ctx = canvasCtx;

  frameImage.onload = () => {
    animationFrameId = requestAnimationFrame(() => {
      const containerWidth = window.innerWidth;
      const containerHeight = window.innerHeight;
      const imgRatio = frameImage.width / frameImage.height;
      const containerRatio = containerWidth / containerHeight;

      let drawWidth, drawHeight;
      if (imgRatio > containerRatio) {
        drawHeight = containerHeight;
        drawWidth = containerHeight * imgRatio;
      } else {
        drawWidth = containerWidth;
        drawHeight = containerWidth / imgRatio;
      }

      if (canvas.width !== containerWidth || canvas.height !== containerHeight) {
        canvas.width = containerWidth;
        canvas.height = containerHeight;
      }

      const offsetX = (containerWidth - drawWidth) / 2;
      const offsetY = (containerHeight - drawHeight) / 2;

      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(frameImage, offsetX, offsetY, drawWidth, drawHeight);

      if (!hasAIFrame.value) {
        hasAIFrame.value = true;
        console.log("[Canvas] AI frame rendering started (optimized)");
      }

      isRendering = false;

      if (pendingFrame) {
        const nextFrame = pendingFrame;
        pendingFrame = null;
        renderAIFrame(nextFrame);
      }
    });
  };

  frameImage.onerror = () => {
    isRendering = false;
    pendingFrame = null;
  };

  const currentFrame = pendingFrame;
  pendingFrame = null;
  frameImage.src = `data:image/jpeg;base64,${currentFrame}`;
};

const renderAIFrame = (base64Frame) => {
  if (!canvasElement.value || !frameImage) return;
  pendingFrame = base64Frame;
  if (!frameLoopActive) {
    frameLoopActive = true;
    frameRenderLoop();
  }
};

const frameRenderLoop = () => {
  if (!frameLoopActive) return;
  animationFrameId = requestAnimationFrame(() => {
    const now = performance.now();
    if (pendingFrame && !isRendering && (now - lastFrameRenderTime >= FRAME_THROTTLE_INTERVAL)) {
      lastFrameRenderTime = now;
      drawFrameToCanvas();
    }
    frameRenderLoop();
  });
};

const updateChartData = (emg, acc) => {
  currentEMG.value = emg;
  currentAccuracy.value = acc;
  const newEmgData = [...emgDataPoints.value.slice(1), emg];
  const newAccData = [...accDataPoints.value.slice(1), acc];
  emgDataPoints.value = newEmgData;
  accDataPoints.value = newAccData;
};

const simulateAIData = async () => {
  const emg = Math.floor(Math.random() * 40) + 30;
  const acc = Math.floor(Math.random() * 20) + 80;
  leftEMG.value = emg + Math.floor(Math.random() * 10 - 5);
  rightEMG.value = emg + Math.floor(Math.random() * 10 - 5);
  updateChartData(emg, acc);
  if (Math.random() > 0.95 && repCount.value < targetReps.value) {
    repCount.value++;
  }
};

const handleExit = async () => {
  if (useRealData.value && userId.value) {
    await stopAIInference();
  }
  if (stream.value) {
    stream.value.getTracks().forEach((track) => track.stop());
    stream.value = null;
  }
  if (intervalId.value) clearInterval(intervalId.value);
  if (timerInterval.value) clearInterval(timerInterval.value);
  
  stopSendingFrames(); // 프레임 전송 중단

  if (socket.value) {
    socket.value.onclose = null;
    socket.value.close();
  }

  if (sessionId.value && userId.value) {
    try {
      await axios.post(`${API_BASE_URL}/realtime/session/end`, {
        user_id: userId.value,
        session_id: sessionId.value,
      });
    } catch (e) {
      console.error("Session end error:", e);
    }
  }

  router.push("/lobby");
};

onMounted(async () => {
  initExerciseType();
  userId.value = await getUserId();
  await startSession();

  frameImage = markRaw(new Image());

  // [수정됨] 1. 무조건 카메라 먼저 켭니다 (브라우저 정책)
  console.log("[Mount] Requesting Camera Access...");
  await startWebcam();

  // [수정됨] 2. 그 다음 AI/소켓 연결
  if (useRealData.value) {
    console.log("[Mount] Starting AI mode (Web Ver.)");
    connectWebSocket();
    // AI 추론 시작
    setTimeout(async () => {
      await startAIInference();
    }, 500);
  } else {
    console.log("[Mount] Starting fallback mode");
    intervalId.value = setInterval(simulateAIData, 500);
  }

  timerInterval.value = setInterval(() => {
    elapsedTime.value = Date.now() - startTime.value;
  }, 1000);
});

onUnmounted(() => {
  if (useRealData.value && userId.value) {
    stopAIInference();
  }

  stopSendingFrames(); // 전송 타이머 정리

  if (stream.value) {
    stream.value.getTracks().forEach((track) => track.stop());
  }
  if (intervalId.value) clearInterval(intervalId.value);
  if (timerInterval.value) clearInterval(timerInterval.value);
  if (socket.value) {
    socket.value.onclose = null;
    socket.value.onerror = null;
    socket.value.onmessage = null;
    socket.value.close();
  }

  frameImage = null;
  canvasCtx = null;
  pendingData = null;
  captureCanvas = null; // 캡처 캔버스 정리
  captureCtx = null;

  frameLoopActive = false;
  if (animationFrameId) {
    cancelAnimationFrame(animationFrameId);
    animationFrameId = null;
  }
  isRendering = false;
  pendingFrame = null;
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

/* AI 처리 영상 Canvas */
.ai-canvas {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  z-index: 1;
  background-color: #000;
}

/* Webcam Background (폴백용) */
.webcam-feed {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  z-index: 0;
  transform: scaleX(-1);
}

/* Hidden 클래스 */
.hidden {
  display: none !important;
}

/* AI 로딩 상태 */
.ai-loading {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  z-index: 2;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
}

.loading-spinner {
  width: 60px;
  height: 60px;
  border: 4px solid rgba(255, 255, 255, 0.1);
  border-top-color: #a5b4fc;
  border-radius: 50%;
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.loading-text {
  margin-top: 20px;
  font-family: "Orbitron", sans-serif;
  font-size: 1.2rem;
  color: #fff;
  letter-spacing: 2px;
}

.loading-sub {
  margin-top: 8px;
  font-size: 0.9rem;
  color: rgba(255, 255, 255, 0.5);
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
  justify-content: space-between;
  align-items: center;
  padding: 20px 30px;
  gap: 20px;
}

.exercise-badge {
  display: flex;
  align-items: center;
  gap: 10px;
  background: rgba(0, 0, 0, 0.5);
  border: 1px solid rgba(255, 255, 255, 0.3);
  border-radius: 999px;
  padding: 8px 16px;
  backdrop-filter: blur(10px);
}

.badge-icon {
  font-size: 1.2rem;
}

.badge-text {
  font-family: "Orbitron", sans-serif;
  font-weight: 700;
  font-size: 0.9rem;
  letter-spacing: 1px;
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
  padding: 0;
  width: 100px;
  height: 40px;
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

/* Bottom Status Panel */
.bottom-status-panel {
  position: absolute;
  bottom: 30px;
  left: 30px;
  width: auto;
  min-width: 450px;
  max-width: 55vw;
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 30px;
  padding: 12px 30px;
}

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
  font-size: 2.2rem;
  font-weight: 900;
  line-height: 1;
  margin: 2px 0;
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

.panel-divider {
  width: 1px;
  height: 45px;
  background: rgba(255, 255, 255, 0.2);
}

.feedback-section {
  flex: 1;
  text-align: left;
  padding: 0 10px;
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
  line-height: 1.2;
}
.text-warn {
  color: #ffcc00;
}

/* Right Panel */
.right-panel {
  position: absolute;
  right: 30px;
  top: 55%;
  transform: translateY(-50%);
  width: 38%;
  min-width: 350px;
  max-width: 550px;
  height: 85%;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 15px;
  z-index: 10;
}

.glass-panel {
  background: rgba(20, 20, 30, 0.8);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 0.5px solid rgba(255, 255, 255, 0.15);
  border-radius: 16px;
  padding: 15px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
}

.panel-header {
  font-family: "Orbitron", sans-serif;
  font-size: 0.8rem;
  color: rgba(255, 255, 255, 0.6);
  margin-bottom: 8px;
  border-bottom: 0.5px solid rgba(255, 255, 255, 0.1);
  padding-bottom: 6px;
}

/* Reference Box */
.reference-box {
  flex: 1;
  display: flex;
  flex-direction: column;
  max-height: 45%;
}
.reference-content {
  flex: 1;
  background: rgba(0, 0, 0, 0.3);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  justify-content: center;
  align-items: flex-end;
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
  transform: scale(1.5) translateY(15px);
  transform-origin: center bottom;
  transition: transform 0.3s ease, object-position 0.3s ease;
}
.pose-img.focus-upper {
  transform: scale(1.25) translateY(0px);
  transform-origin: center top;
  object-position: center 30%;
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
.model-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  height: 100%;
}
.model-icon {
  font-size: 4rem;
}

/* Chart Box with Bar Graphs */
.chart-box {
  flex: 1.2;
  display: flex;
  flex-direction: column;
}

/* Bar Graph Container */
.bar-graph-container {
  display: flex;
  justify-content: center;
  gap: 40px;
  padding: 10px 20px;
  margin-bottom: 10px;
}

.bar-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 80px;
}

.bar-label {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin-bottom: 8px;
}

.label-icon {
  font-size: 1.5rem;
  margin-bottom: 2px;
}

.label-text {
  font-size: 0.75rem;
  font-weight: 700;
  color: rgba(255, 255, 255, 0.7);
  text-align: center;
}

.bar-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 100%;
}

.bar-track {
  width: 50px;
  height: 120px;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 25px;
  position: relative;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.2);
}

.bar-fill {
  position: absolute;
  bottom: 0;
  left: 0;
  width: 100%;
  border-radius: 25px;
  transition: height 0.3s ease-out;
}

.bar-emg {
  background: linear-gradient(to top, #ff6384, #ff9f40);
  box-shadow: 0 0 20px rgba(255, 99, 132, 0.5);
}

.bar-acc {
  background: linear-gradient(to top, #4bc0c0, #36a2eb);
  box-shadow: 0 0 20px rgba(75, 192, 192, 0.5);
}

.bar-value {
  margin-top: 8px;
  font-family: "Orbitron", sans-serif;
  font-size: 1.1rem;
  font-weight: 900;
  color: #fff;
}

.text-mint {
  color: #4bc0c0;
}

/* Chart Container */
.chart-container {
  flex: 1;
  min-height: 80px;
  max-height: 100px;
}

/* Metrics Summary */
.metrics-summary {
  display: flex;
  justify-content: center;
  gap: 30px;
  padding-top: 10px;
  border-top: 0.5px solid rgba(255, 255, 255, 0.1);
  margin-top: 10px;
}

.metric-item {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.metric-item .label {
  font-size: 0.7rem;
  color: rgba(255, 255, 255, 0.5);
  font-weight: 600;
}

.metric-item .value {
  font-family: "Orbitron", sans-serif;
  font-size: 1rem;
  font-weight: 700;
}

/* Responsive */
@media (max-width: 1100px) {
  .right-panel {
    width: 45%;
  }
}

@media (max-width: 768px) {
  .right-panel {
    display: none;
  }
  .bottom-status-panel {
    max-width: 90vw;
  }
}

/* ============================================================ */
/* 오류 경고 배너 */
/* ============================================================ */
.error-alert-bar {
  position: fixed;
  top: 80px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 100;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 24px;
  background: rgba(220, 38, 38, 0.85);
  border: 1px solid rgba(248, 113, 113, 0.6);
  border-radius: 12px;
  backdrop-filter: blur(12px);
  box-shadow: 0 4px 20px rgba(220, 38, 38, 0.4);
  min-width: 280px;
  max-width: 520px;
}

.error-alert-icon {
  font-size: 1.5rem;
  color: #fbbf24;
  flex-shrink: 0;
}

.error-alert-content {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.error-alert-item {
  display: flex;
  align-items: center;
  gap: 10px;
}

.error-alert-item .error-label {
  color: #fff;
  font-size: 0.95rem;
  font-weight: 600;
}

.error-alert-item .error-prob {
  color: #fca5a5;
  font-size: 0.8rem;
  font-weight: 500;
}

/* slide transition */
.error-slide-enter-active,
.error-slide-leave-active {
  transition: all 0.3s ease;
}
.error-slide-enter-from,
.error-slide-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(-20px);
}
</style>
