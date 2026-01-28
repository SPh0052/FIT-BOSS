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
              <img src="https://api.dicebear.com/7.x/adventurer/svg?seed=Felix" alt="Avatar" width="150">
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