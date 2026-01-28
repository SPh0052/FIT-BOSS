<template>
  <div class="mypage-container">
    <div class="container py-5">
      <div class="d-flex align-items-center mb-4 text-white">
        <button @click="$router.push('/lobby')" class="btn btn-outline-light rounded-pill px-4 me-3">
          ← Lobby
        </button>
        <h2 class="mb-0 fw-bold">My Status</h2>
      </div>

      <div class="row g-4">
        <div class="col-lg-4">
          <div class="card glass-card text-center p-4 h-100">
            <div class="avatar-box mb-3 mx-auto">
              <img src="data:image/jpeg;base64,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" alt="Avatar" width="150">
            </div>
            <h3 class="fw-bold text-white mb-1">{{ profile.user_name }}</h3>
            <p class="text-white-50 mb-3">{{ profile.email }}</p>
            <div class="badge bg-warning text-dark px-3 py-2 rounded-pill fs-6 mb-4">LV. 1 Beginner</div>
            
            <button @click="showEditModal = true" class="btn btn-primary w-100 py-2 fw-bold action-btn">
              ⚙️ 스펙 수정하기
            </button>
          </div>
        </div>

        <div class="col-lg-8">
          <div class="card glass-card p-4 h-100">
            <h4 class="text-white fw-bold mb-4 border-bottom pb-2 border-white border-opacity-25">
              Physical Stats
            </h4>

            <div class="row g-3 mb-4">
              <div class="col-md-6">
                <div class="stat-item">
                  <small>Height</small>
                  <div class="value">{{ profile.height || '-' }} <span class="unit">cm</span></div>
                </div>
              </div>
              <div class="col-md-6">
                <div class="stat-item">
                  <small>Weight</small>
                  <div class="value">{{ profile.weight || '-' }} <span class="unit">kg</span></div>
                </div>
              </div>
            </div>

            <h5 class="text-white-50 mb-3 fs-6">Body Composition (AI 보정용)</h5>
            <div class="row g-3 mb-4">
              <div class="col-6 col-md-3">
                <div class="mini-stat">
                  <span>골격근량</span>
                  <strong>{{ profile.skeletal_muscle || '-' }} kg</strong>
                </div>
              </div>
              <div class="col-6 col-md-3">
                <div class="mini-stat">
                  <span>체지방률</span>
                  <strong>{{ profile.body_fat || '-' }} %</strong>
                </div>
              </div>
              <div class="col-6 col-md-3">
                <div class="mini-stat">
                  <span>인심(다리)</span>
                  <strong>{{ profile.inseam || '-' }} cm</strong>
                </div>
              </div>
              <div class="col-6 col-md-3">
                <div class="mini-stat">
                  <span>팔 길이</span>
                  <strong>{{ profile.arm_length_u || '-' }} cm</strong>
                </div>
              </div>
            </div>

            <div class="goal-box p-3 rounded mt-auto">
              <div class="d-flex justify-content-between align-items-center mb-2">
                <span class="fw-bold text-uppercase text-warning">Current Goal</span>
                <span class="badge bg-dark">
                  ⏱️ {{ formatDuration(profile.exercise_goal_time) }}
                </span>
              </div>
              <p class="mb-0 text-white fs-5">
                " {{ profile.exercise_goal || '목표를 설정해주세요!' }} "
              </p>
            </div>
            
            <div class="text-end mt-2">
              <small class="text-white-50">Last Update: {{ formatDate(profile.recorded_at) }}</small>
            </div>
          </div>
        </div>
      </div>
    </div>

    <ProfileEditModal 
      v-if="showEditModal" 
      :currentProfile="profile" 
      @close="showEditModal = false"
      @updated="fetchProfile"
    />
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue';
import axios from 'axios';
import { useRouter } from 'vue-router';
import ProfileEditModal from '../../components/ProfileEditModal.vue'; // 경로 확인 필요

const router = useRouter();
const profile = ref({});
const showEditModal = ref(false);

// [API] 프로필 데이터 조회
const fetchProfile = async () => {
  const token = localStorage.getItem('accessToken');
  if (!token) {
    alert("로그인이 필요합니다.");
    return router.replace('/');
  }

  try {
    const res = await axios.get(`${import.meta.env.VITE_API_BASE_URL}/users/me/profile`, {
      headers: { Authorization: `Bearer ${token}` }
    });
    // 백엔드에서 받은 { exercise_goal, exercise_goal_time, ... } 데이터가 매핑됨
    profile.value = res.data;
  } catch (err) {
    console.error("프로필 로드 실패", err);
  }
};

// [Helper] 날짜 포맷팅
const formatDate = (dateString) => {
  if (!dateString) return '기록 없음';
  return new Date(dateString).toLocaleDateString();
};

// [Helper] 시간 포맷팅 ("HH:MM" -> "X시간 Y분")
const formatDuration = (timeString) => {
  // 1. 값이 없거나 null인 경우
  if (!timeString) return '미설정';
  
  // 2. 문자열로 확실히 변환 (안전장치)
  const str = String(timeString);

  // 3. 콜론(:)이 포함된 시간 포맷인지 확인
  if (!str.includes(':')) return str; // 콜론이 없으면 그냥 텍스트로 출력

  // 4. 시간/분 파싱
  const parts = str.split(':');
  const hours = parseInt(parts[0]) || 0;
  const minutes = parseInt(parts[1]) || 0;

  if (hours > 0 && minutes > 0) {
    return `${hours}시간 ${minutes}분`;
  } else if (hours > 0) {
    return `${hours}시간`;
  } else if (minutes > 0) {
    return `${minutes}분`;
  } else {
    return '0분'; // 00:00 인 경우
  }
};

onMounted(() => {
  fetchProfile();
});
</script>

<style scoped>
/* 기존 스타일 유지 */
.mypage-container {
  min-height: 100vh;
  background: linear-gradient(135deg, #232526 0%, #414345 100%);
  color: white;
}

.glass-card {
  background: rgba(255, 255, 255, 0.1);
  backdrop-filter: blur(10px);
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 20px;
}

.avatar-box {
  width: 150px; height: 150px;
  background: white; border-radius: 50%;
  padding: 5px; border: 4px solid #ffd200;
  overflow: hidden;
}

.stat-item {
  background: rgba(0,0,0,0.3);
  padding: 1.5rem; border-radius: 15px;
  text-align: center;
}
.stat-item small { color: #aaa; text-transform: uppercase; letter-spacing: 1px; }
.stat-item .value { font-size: 2.5rem; font-weight: bold; color: #fff; }
.stat-item .unit { font-size: 1rem; color: #888; }

.mini-stat {
  background: rgba(255,255,255,0.05);
  padding: 1rem; border-radius: 10px;
  text-align: center;
  display: flex; flex-direction: column;
}
.mini-stat span { font-size: 0.8rem; color: #bbb; margin-bottom: 5px; }
.mini-stat strong { font-size: 1.1rem; color: #a1c4fd; }

.goal-box {
  background: linear-gradient(45deg, rgba(255,255,255,0.1), transparent);
  border-left: 5px solid #ffd200;
}

.action-btn {
  background: linear-gradient(to right, #00b09b, #96c93d);
  border: none;
}
</style>