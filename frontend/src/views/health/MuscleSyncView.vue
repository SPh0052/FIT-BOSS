<template>
    <div class="sync-page-light">
        <div class="floating-particles">
            <span v-for="n in 15" :key="n" class="particle" :style="getParticleStyle(n)"></span>
        </div>

        <div class="bright-background">
            <div class="mesh-gradient"></div>
        </div>
        <nav class="navbar navbar-light bg-transparent px-4 py-3">
            <div class="container-fluid">

                <a class="navbar-brand" href="#" @click="router.back()">
                    <img :src="brandLogo" alt="FIT-BOSS" class="nav-logo" />
                </a>

                <button @click="router.back()" class="btn btn-sm btn-outline-dark rounded-pill px-3 fw-bold">
                    EXIT
                </button>
            </div>
        </nav>

        <div class="container main-container d-flex align-items-center justify-content-center">
            <div class="card guide-card-light border-0 shadow-xl mx-auto animate-pop-in">
                <div class="card-header text-center border-0 pt-4 pb-0 bg-transparent">
                    <div class="step-indicator-light mb-3">
                        <span :class="{ active: currentStep >= 1 }">STEP 1</span>
                        <span class="dash"></span>
                        <span :class="{ active: currentStep >= 2 }">STEP 2</span>
                        <span class="dash"></span>
                        <span :class="{ active: currentStep >= 3 }">STEP 3</span>
                        <span class="dash"></span>
                        <span :class="{ active: currentStep >= 4 }">STEP 4</span>
                    </div>
                </div>

                <div class="card-body p-4 p-md-5 text-dark-blue">

                    <div v-if="currentStep === 1" class="step-content text-center animate-fade">
                        <div class="ai-avatar mb-4">
                            <div class="avatar-bounce">🤖</div>
                        </div>
                        <h2 class="fw-bold mb-3 gradient-text-blue">SYSTEM INITIALIZED.</h2>
                        <p class="fs-5 mb-5 leading-relaxed fw-medium">
                            "안녕, 챌린저! <strong class="text-primary-dark">당신의 고유한 근육 신호</strong>를 학습하면,<br>
                            장비 없이도 더 정확한 데미지 연산이 가능해집니다.<br>
                            지금 바로 <span class="gradient-text-pink fw-bold">신경 동기화(Neural Sync)</span>를 시작할까요?"
                        </p>
                        <button @click="nextStep"
                            class="btn btn-lg btn-gradient-blue rounded-pill px-5 fw-bold shadow-sm transition-all">
                            AI 개인화 훈련 시작
                        </button>
                    </div>

                    <div v-if="currentStep === 2" class="step-content animate-fade">
                        <h2 class="fw-bold mb-2 gradient-text-blue text-center">HARDWARE SETUP</h2>
                        <p class="text-center opacity-75 mb-4 fw-medium">이미지의 지점을 참고하여 센서를 정확히 부착하세요.</p>

                        <div class="row align-items-center">
                            <div class="col-md-5 mb-4 mb-md-0">
                                <div
                                    class="real-image-container mx-auto position-relative shadow-lg rounded-4 overflow-hidden border-light-blue bg-white">
                                    <img src="./img/image.png" alt="보디빌더 팔 가이드" class="img-fluid">
                                    <div class="sensor-marker-light marker-1" style="top: 47%; left: 45%;">
                                        <span>1</span>
                                        <div class="ripple-light"></div>
                                    </div>
                                    <div class="sensor-marker-light marker-2" style="top: 49%; left: 60%;">
                                        <span>2</span>
                                        <div class="ripple-light"></div>
                                    </div>
                                    <div class="sensor-marker-light marker-g" style="top: 82%; left: 95%;">
                                        <span>G</span>
                                        <div class="ripple-light"></div>
                                    </div>
                                </div>
                            </div>

                            <div class="col-md-7 text-start ps-md-4">
                                <div class="instruction-box-light mb-3 p-3 rounded-4 shadow-sm border">
                                    <div class="d-flex align-items-center mb-2">
                                        <span class="badge bg-danger bg-gradient me-2 fs-6">1</span>
                                        <strong class="text-dark-blue fs-5">Active (+) 센서</strong>
                                    </div>
                                    <p class="mb-0 opacity-90 fw-medium">팔을 90도로 구부렸을 때 <strong
                                            class="text-pink fw-bold">가장 높게 튀어나오는 중앙</strong>에 부착하세요.</p>
                                </div>
                                <div class="instruction-box-light mb-3 p-3 rounded-4 shadow-sm border">
                                    <div class="d-flex align-items-center mb-2">
                                        <span class="badge bg-primary bg-gradient me-2 fs-6">2</span>
                                        <strong class="text-dark-blue fs-5">Active (-) 센서</strong>
                                    </div>
                                    <p class="mb-0 opacity-90 fw-medium">1번에서 <strong class="text-blue fw-bold">바로 옆
                                            지점</strong>, 근육 결을 따라 부착하세요.</p>
                                </div>
                                <div class="instruction-box-light mb-4 p-3 rounded-4 shadow-sm border">
                                    <div class="d-flex align-items-center mb-2">
                                        <span class="badge bg-warning bg-gradient text-dark me-2 fs-6">G</span>
                                        <strong class="text-dark-blue fs-5">Ground (기준) 센서</strong>
                                    </div>
                                    <p class="mb-0 opacity-90 fw-medium">근육이 없는 <strong class="text-orange fw-bold">팔꿈치
                                            바깥쪽 뼈</strong> 부분에 부착하세요.</p>
                                </div>
                                <button @click="nextStep"
                                    class="btn btn-lg btn-gradient-blue rounded-pill px-5 fw-bold w-100 shadow-sm transition-all">
                                    부착 완료 (신호 확인)
                                </button>
                            </div>
                        </div>
                    </div>

                    <div v-if="currentStep === 3" class="step-content animate-fade text-center">
                        <h2 class="fw-bold mb-3 gradient-text-blue">SIGNAL & MOTION CALIBRATION</h2>
                        <p class="opacity-75 mb-4 fs-5 fw-medium">AI가 신경 신호와 모션을 동기화하고 있습니다.</p>

                        <div class="row justify-content-center mb-4">

                            <div class="col-lg-6 mb-3 mb-lg-0">
                                <div
                                    class="signal-monitor-light h-100 p-3 rounded-4 shadow-sm border-light-blue bg-white-50 d-flex flex-column">
                                    <div class="d-flex justify-content-between align-items-center mb-3 px-2">
                                        <span class="text-uppercase ls-2 small opacity-75 fw-bold">Motion View</span>
                                        <span class="badge bg-dark text-white"><i
                                                class="bi bi-camera-video-fill me-1"></i> CAM ON</span>
                                    </div>

                                    <div
                                        class="camera-placeholder flex-grow-1 rounded-3 mb-3 d-flex align-items-center justify-content-center position-relative overflow-hidden">
                                        <video id="depth-camera" autoplay playsinline muted
                                            class="w-100 h-100 object-fit-cover position-absolute top-0 start-0"></video>

                                        <div class="z-1 text-white-50 text-center">
                                            <!-- <div style="font-size: 3rem;">📷</div>
                                            <small>Depth Camera Feed</small> -->
                                        </div>

                                        <div v-if="!cameraStream" class="z-1 text-white-50 text-center">
                                            <div style="font-size: 3rem;">📷</div>
                                            <small>Depth Camera Feed</small>
                                        </div>

                                    </div>

                                    <div class="camera-guide-text p-2 rounded-3 bg-white border border-light-blue">
                                        <p class="mb-1 fw-bold text-dark-blue small">상체가 전부 화면에 나오게 위치해주시고</p>
                                        <p class="mb-0 fw-bold text-pink small">상체가 화면 중앙에 나오게 위치해주세요</p>
                                    </div>
                                </div>
                            </div>

                            <div class="col-lg-6">
                                <div
                                    class="signal-monitor-light h-100 p-4 rounded-4 shadow-sm border-light-blue bg-white-50 d-flex flex-column justify-content-center">

                                    <div class="mb-3 text-center">
                                        <span class="opacity-75 fw-medium d-block mb-1">현재 수신 감도</span>
                                        <strong class="fs-2" :class="isConnected ? 'text-success' : 'text-danger'">
                                            {{ emgValue }} <span class="fs-6 text-muted">mV</span>
                                        </strong>
                                    </div>

                                    <div class="d-flex justify-content-between align-items-end mb-3 px-2">
                                        <span class="text-uppercase ls-2 small opacity-75 fw-bold">EMG Graph</span>
                                        <span :class="isConnected ? 'text-success' : 'text-danger'"
                                            class="fw-bold fs-5">
                                            {{ isConnected ? 'CONNECTED' : 'DISCONNECTED' }}
                                            <i :class="isConnected ? 'bi-wifi' : 'bi-wifi-off'" class="bi ms-1"></i>
                                        </span>
                                    </div>

                                    <div class="emg-wave-display-light rounded-3 overflow-hidden mb-3"
                                        style="height: 150px;">
                                        <div
                                            class="wave-container d-flex align-items-center justify-content-center h-100 w-100 gap-1">
                                            <div v-for="(val, index) in emgHistory" :key="index"
                                                class="wave-bar-realtime"
                                                :style="{ height: Math.min(val / 40, 100) + '%' }">
                                            </div>
                                        </div>
                                    </div>

                                </div>
                            </div>
                        </div>

                        <button @click="nextStep"
                            class="btn btn-lg btn-gradient-green rounded-pill px-5 fw-bold shadow-sm transition-all">
                            신호 및 모션 확인 완료
                        </button>
                    </div>

                    <div v-if="currentStep === 4" class="step-content animate-fade text-center pt-4">
                        <div class="quest-badge-light mb-4 shadow-sm fw-bold">🎯 TRAINING QUEST STARTED</div>
                        <h2 class="display-4 fw-bold mb-3 text-dark-blue">덤벨 컬 <span
                                class="gradient-text-pink">10회</span> 수행</h2>

                        <p class="fs-5 mb-5 fw-medium transition-all"
                            :class="isFlexing ? 'text-pink fw-bold' : 'opacity-75'">
                            {{ isFlexing ? "🔥 힘이 들어오고 있습니다!" : "근육을 수축하여 그래프를 올리세요." }}
                        </p>

                        <div
                            class="counter-container-light mb-5 position-relative mx-auto bg-white-50 shadow-sm rounded-circle">
                            <svg class="circular-progress" viewBox="0 0 100 100">
                                <defs>
                                    <linearGradient id="gauge-gradient" x1="0%" y1="0%" x2="100%" y2="100%">
                                        <stop offset="0%" stop-color="#2575fc" />
                                        <stop offset="100%" stop-color="#ff0080" />
                                    </linearGradient>
                                </defs>
                                <circle class="bg-ring" cx="50" cy="50" r="45" stroke="#f0f0f0" stroke-width="8"
                                    fill="none"></circle>

                                <circle class="progress-ring" cx="50" cy="50" r="45" stroke="url(#gauge-gradient)"
                                    stroke-width="8" fill="none" stroke-linecap="round"
                                    style="transition: stroke-dashoffset 0.4s ease;" :style="{
                                        strokeDasharray: '283',
                                        strokeDashoffset: 283 - (283 * currentReps / 10)
                                    }"></circle>
                            </svg>
                            <div class="counter-content">
                                <span class="count gradient-text-blue">{{ currentReps }}</span>
                                <span class="total">/ 10</span>
                                <div class="mt-2 small opacity-75 fw-bold">REPS</div>
                            </div>
                        </div>

                        <div
                            class="learning-status-light mb-5 p-3 rounded-pill bg-white shadow-sm d-inline-flex align-items-center gap-3 border-light-blue mx-auto">
                            <div v-if="currentReps < 10" class="spinner-border text-primary spinner-sm" role="status">
                            </div>
                            <span class="ls-2 fw-bold text-primary">
                                {{ currentReps >= 10 ? "TRAINING COMPLETE!" : "AI LEARNING IN PROGRESS..." }}
                            </span>
                        </div>

                        <div>
                            <button v-if="currentReps >= 10" @click="goToLobby"
                                class="btn btn-lg btn-gradient-blue rounded-pill px-5 fw-bold mt-3 animate-bounce shadow-sm">
                                학습 완료 (데이터 저장)
                            </button>
                            <button v-else disabled
                                class="btn btn-lg btn-secondary rounded-pill px-5 fw-bold mt-3 opacity-50">
                                10회를 채워주세요
                            </button>
                        </div>
                    </div>

                    <div v-if="currentStep === 5" class="step-content animate-fade text-center py-5">
                        <div class="success-icon-light mb-4">🧬</div>
                        <h2 class="fw-bold mb-3 display-5 gradient-text-blue">SYNC COMPLETE!</h2>
                        <p class="fs-4 mb-5 opacity-90 leading-relaxed fw-medium">
                            "축하합니다! <strong class="gradient-text-pink">개인화된 근육 프로필</strong>이 생성되었습니다.<br />
                            이제 당신의 물리적 한계를 뛰어넘는 <br />정확한 데미지가 전장에 적용됩니다."
                        </p>
                        <button @click="goToLobby"
                            class="btn btn-lg btn-outline-dark rounded-pill px-5 fw-bold fs-5 shadow-sm transition-all hover-bg-light">
                            전장으로 복귀 (RETURN TO LOBBY)
                        </button>
                    </div>

                </div>
            </div>
        </div>
    </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, watch } from 'vue';
import { useRouter } from 'vue-router';

const router = useRouter();
const currentStep = ref(1);
const currentReps = ref(0);

// ===== [추가됨] 웹소켓 및 센서 로직 변수 =====
const socket = ref(null);
const isConnected = ref(false);
const emgValue = ref(0);
const emgHistory = ref(new Array(30).fill(5)); // 초기 그래프 바닥값
const isFlexing = ref(false);
import brandLogo from '/src/assets/fit-boss-logo.png';


// 1. 카메라 스트림 제어 변수
const cameraStream = ref(null);

// 2. 카메라 켜기 함수 (STEP 3 진입 시 호출)
const startCamera = async () => {
    try {
        // 브라우저에게 카메라 권한 요청
        const stream = await navigator.mediaDevices.getUserMedia({
            video: {
                width: { ideal: 640 },
                height: { ideal: 480 },
                facingMode: "user" // 전면 카메라
            }
        });

        cameraStream.value = stream;

        // DOM이 렌더링된 후 video 태그에 연결
        setTimeout(() => {
            const videoElement = document.getElementById('depth-camera');
            if (videoElement) {
                videoElement.srcObject = stream;
            }
        }, 100); // 약간의 딜레이(DOM 생성 대기)

    } catch (err) {
        console.error("카메라 접근 실패:", err);
        alert("카메라를 찾을 수 없거나 권한이 거부되었습니다.");
    }
};

// 3. 카메라 끄기 함수 (STEP 3 벗어날 때 호출)
const stopCamera = () => {
    if (cameraStream.value) {
        const tracks = cameraStream.value.getTracks();
        tracks.forEach(track => track.stop()); // 모든 트랙 중지
        cameraStream.value = null;
    }
};

// 4. STEP 변경 감지 (3번일 때 켜고, 아니면 끄기)

watch(currentStep, (newStep) => {
    if (newStep === 3) {
        // Step 3에 들어오면 카메라 시작
        startCamera();
    } else {
        // 다른 Step으로 가면 카메라 종료 (리소스 절약)
        stopCamera();
    }
});

// 컴포넌트가 아예 꺼질 때도 카메라 종료
onUnmounted(() => {
    stopCamera();
    if (socket.value) socket.value.close();
});
// 임계값 설정 (환경에 따라 2000~3000 사이 조절 권장)
const thresholdUp = 2000;
const thresholdDown = 1000;

// 웹소켓 연결
const connectWebSocket = () => {
    // 배포 환경 주소 (wss)
    const wsUrl = "wss://i14e102.p.ssafy.io/ws/sensor";
    socket.value = new WebSocket(wsUrl);

    socket.value.onopen = () => {
        console.log("WebSocket Connected!");
        isConnected.value = true;
    };

    socket.value.onmessage = (event) => {
        try {
            // ESP32 -> Backend -> Frontend로 온 데이터 파싱
            const data = JSON.parse(event.data);

            if (data.emg && Array.isArray(data.emg)) {
                // 평균값 계산
                const sum = data.emg.reduce((a, b) => a + b, 0);
                const avg = Math.floor(sum / data.emg.length);

                emgValue.value = avg;

                // Step 3용 그래프 데이터 업데이트 (큐 방식)
                emgHistory.value.push(avg);
                if (emgHistory.value.length > 30) {
                    emgHistory.value.shift();
                }

                // Step 4용 카운팅 로직
                if (currentStep.value === 4) {
                    checkRepetition(avg);
                }
            }
        } catch (e) {
            console.error("Data parse error:", e);
        }
    };

    socket.value.onclose = () => {
        console.log("WS Disconnected");
        isConnected.value = false;
        // 끊기면 3초 뒤 재연결 시도
        setTimeout(connectWebSocket, 3000);
    };
};

const checkRepetition = (val) => {
    if (currentReps.value >= 10) return;

    if (!isFlexing.value && val > thresholdUp) {
        // 힘을 줌
        isFlexing.value = true;
    } else if (isFlexing.value && val < thresholdDown) {
        // 힘을 뺌 (1회 인정)
        isFlexing.value = false;
        currentReps.value++;
    }
};

onMounted(() => {
    connectWebSocket();
});

onUnmounted(() => {
    if (socket.value) socket.value.close();
});

const nextStep = () => { currentStep.value++; };
const goToLobby = () => { router.push('/lobby'); };

const getParticleStyle = (n) => {
    const size = Math.random() * 8 + 4;
    return {
        left: `${Math.random() * 100}%`,
        top: `${Math.random() * 100}%`,
        width: `${size}px`,
        height: `${size}px`,
        animationDelay: `${Math.random() * 5}s`,
        animationDuration: `${Math.random() * 15 + 15}s`,
        opacity: Math.random() * 0.4 + 0.1,
        background: `rgba(255, 255, 255, ${Math.random() * 0.5 + 0.5})`,
        boxShadow: `0 0 ${size * 2}px rgba(255, 255, 255, 0.4)`
    };
};
</script>

<style scoped>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@400;700;900&family=Pretendard:wght@300;400;600;700;800&display=swap');

.wave-bar-realtime {
    width: 8px;
    background: linear-gradient(to top, #2575fc, #6a11cb);
    border-radius: 4px;
    transition: height 0.05s linear;
    /* 부드럽지만 빠른 반응 */
    min-height: 2%;
}

:root {
    --primary-blue: #2575fc;
    --secondary-purple: #6a11cb;
    --accent-pink: #ff0080;
    --text-dark: #1a1a2e;
    --bg-light: #f8f9fa;
}

.sync-page-light {
    min-height: 100vh;
    background: var(--bg-light);
    color: var(--text-dark);
    font-family: 'Pretendard', sans-serif;
    position: relative;
    overflow-x: hidden;
}

.bright-background {
    position: fixed;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    z-index: 0;
    background: linear-gradient(135deg, #a8edea 0%, #fed6e3 100%);
}

.mesh-gradient {
    position: absolute;
    top: -50%;
    left: -50%;
    width: 200%;
    height: 200%;
    background-image: radial-gradient(at 20% 30%, hsla(210, 100%, 80%, 0.7) 0px, transparent 50%),
        radial-gradient(at 80% 10%, hsla(280, 100%, 85%, 0.7) 0px, transparent 50%),
        radial-gradient(at 40% 70%, hsla(340, 100%, 85%, 0.7) 0px, transparent 50%),
        radial-gradient(at 70% 60%, hsla(40, 100%, 80%, 0.7) 0px, transparent 50%);
    background-size: 150% 150%;
    animation: meshMove 25s ease infinite alternate;
    filter: blur(80px);
    opacity: 0.9;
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
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    z-index: 1;
    pointer-events: none;
}

.particle {
    position: absolute;
    border-radius: 50%;
    animation: floatParticle linear infinite;
}

@keyframes floatParticle {
    from {
        transform: translateY(0) rotate(0deg);
    }

    to {
        transform: translateY(-100vh) rotate(360deg);
    }
}

.text-dark-blue {
    color: #1a1a2e;
}

.text-primary-dark {
    color: #2575fc !important;
}

.text-pink {
    color: #ff0080;
}

.text-blue {
    color: #2575fc;
}

.text-orange {
    color: #fd7e14;
}

.ls-2 {
    letter-spacing: 2px;
}

.leading-relaxed {
    line-height: 1.8;
}
/* [추가] 네비게이션 로고 이미지 스타일 */
.nav-logo {
    height: 40px; /* 네비게이션 높이에 맞춰 적절히 조절 */
    width: auto;
    object-fit: contain;
}

/* (참고) 만약 스크롤 고정을 풀었을 때 상단 여백이 너무 넓어 보인다면 
   기존 .main-container의 padding-top: 80px; 을 줄이시면 됩니다. */

.gradient-text-blue {
    background: linear-gradient(45deg, #2575fc, #6a11cb);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
    display: inline;
}

.gradient-text-pink {
    background: linear-gradient(45deg, #ff0080, #6a11cb);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
    display: inline;
}

.main-container {
    min-height: 100vh;
    padding-top: 80px;
    padding-bottom: 40px;
    position: relative;
    z-index: 10;
}

.guide-card-light {
    max-width: 900px;
    width: 95%;
    background: rgba(255, 255, 255, 0.75);
    backdrop-filter: blur(30px);
    border: 2px solid rgba(255, 255, 255, 0.8);
    border-radius: 35px;
    overflow: hidden;
}

.step-indicator-light {
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 10px;
    font-family: 'Orbitron', sans-serif;
    font-size: 0.85rem;
    color: #999;
    font-weight: 600;
}

.step-indicator-light span.active {
    color: #2575fc;
    background: linear-gradient(45deg, #2575fc, #6a11cb);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
    font-weight: 800;
}

.step-indicator-light .dash {
    display: inline-block;
    width: 20px;
    height: 3px;
    background: #ddd;
    border-radius: 2px;
}

.step-indicator-light span.active+.dash {
    background: #2575fc;
}

.ai-avatar {
    font-size: 5rem;
    display: inline-block;
}

.avatar-bounce {
    animation: bounce 2s infinite ease-in-out;
}

@keyframes bounce {

    0%,
    100% {
        transform: translateY(0);
    }

    50% {
        transform: translateY(-15px);
    }
}

.sensor-marker-light {
    position: absolute;
    width: 40px;
    height: 40px;
    background: white;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: bold;
    font-family: 'Orbitron';
    color: #1a1a2e;
    transform: translate(-50%, -50%);
    z-index: 5;
    box-shadow: 0 5px 15px rgba(0, 0, 0, 0.15);
    border: 3px solid transparent;
}

.marker-1 {
    border-color: #ff416c;
    color: #ff416c;
}

.marker-2 {
    border-color: #4facfe;
    color: #4facfe;
}

.marker-g {
    border-color: #ffd700;
    color: #e6c200;
}

.ripple-light {
    position: absolute;
    top: 50%;
    left: 50%;
    width: 100%;
    height: 100%;
    border: 3px solid inherit;
    border-radius: 50%;
    transform: translate(-50%, -50%);
    animation: ripple-anim-light 2s infinite;
}

@keyframes ripple-anim-light {
    0% {
        transform: translate(-50%, -50%) scale(1);
        opacity: 0.6;
    }

    100% {
        transform: translate(-50%, -50%) scale(2.5);
        opacity: 0;
    }
}

.emg-wave-display-light {
    height: 120px;
    background: white;
    border-radius: 15px;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    border: 1px solid #e0e0e0;
}

.wave-bar-light {
    width: 10px;
    background: #2575fc;
    border-radius: 5px;
    animation: wave-reading 1s infinite ease-in-out;
}

@keyframes wave-reading {

    0%,
    100% {
        height: 15%;
        opacity: 0.5;
    }

    50% {
        height: 75%;
        opacity: 1;
    }
}

/* 카메라 영역 스타일 추가 */
.camera-placeholder {
    background-color: #1a1a2e;
    /* 카메라 꺼졌을 때 어두운 배경 */
    min-height: 520px;
    /* 최소 높이 확보 */
    border: 2px dashed rgba(37, 117, 252, 0.3);
}

.camera-guide-text {
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.05);
}

/* 화면 중앙 십자선 가이드 (선택사항) */
.guide-line-center {
    position: absolute;
    top: 50%;
    left: 50%;
    width: 20px;
    height: 20px;
    border-top: 2px solid rgba(255, 255, 255, 0.5);
    border-bottom: 2px solid rgba(255, 255, 255, 0.5);
    border-left: 2px solid rgba(255, 255, 255, 0.5);
    border-right: 2px solid rgba(255, 255, 255, 0.5);
    transform: translate(-50%, -50%);
    z-index: 2;
}

.counter-container-light {
    width: 220px;
    height: 220px;
    position: relative;
    display: flex;
    justify-content: center;
    align-items: center;
    border-radius: 50%;
    background: white;
}

.circular-progress {
    position: absolute;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    transform: rotate(-90deg);
}

.counter-content {
    text-align: center;
    z-index: 2;
}

.counter-content .count {
    font-size: 6rem;
    font-weight: 900;
    line-height: 1;
    font-family: 'Orbitron';
}

.counter-content .total {
    font-size: 2rem;
    color: #999;
    font-family: 'Orbitron';
    font-weight: 600;
}

/* 🧬 아이콘 크기 대폭 확대 수정 */
.success-icon-light {
    font-size: 12rem;
    /* 기존 7rem에서 확대 */
    animation: pulse-soft 2s infinite;
    filter: drop-shadow(0 15px 30px rgba(37, 117, 252, 0.4));
    display: inline-block;
}

@keyframes pulse-soft {

    0%,
    100% {
        transform: scale(1);
    }

    50% {
        transform: scale(1.05);
    }
}

.animate-pop-in {
    animation: popIn 0.6s cubic-bezier(0.34, 1.56, 0.64, 1);
}

@keyframes popIn {
    from {
        opacity: 0;
        transform: scale(0.95) translateY(20px);
    }

    to {
        opacity: 1;
        transform: scale(1) translateY(0);
    }
}

.animate-fade {
    animation: fadeIn 0.5s ease-out;
}

@keyframes fadeIn {
    from {
        opacity: 0;
    }

    to {
        opacity: 1;
    }
}

@media (max-width: 768px) {
    .guide-card-light {
        width: 100%;
        border-radius: 0;
        border: none;
        background: rgba(255, 255, 255, 0.9);
    }

    .main-container {
        padding-top: 60px;
    }

    .success-icon-light {
        font-size: 8rem;
    }
}
</style>