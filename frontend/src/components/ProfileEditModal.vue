<template>
  <div class="modal-overlay" @click.self="$emit('close')">
    <div class="modal-content glass-panel p-4 animate-scale-up">
      <div class="d-flex justify-content-between align-items-center mb-4">
        <h4 class="fw-bold m-0 text-white">⚙️ 스펙 수정</h4>
        <button @click="$emit('close')" class="btn-close btn-close-white"></button>
      </div>

      <div class="modal-body scrollable-y">
        <form @submit.prevent="saveChanges">
          
          <h6 class="text-warning mb-3 border-bottom pb-2 border-secondary">기본 정보</h6>
          <div class="row g-3 mb-4">
            <div class="col-6">
              <label class="form-label text-white-50 small">신장 (cm)</label>
              <input type="number" step="0.1" class="form-control dark-input" v-model.number="form.height">
            </div>
            <div class="col-6">
              <label class="form-label text-white-50 small">체중 (kg)</label>
              <input type="number" step="0.1" class="form-control dark-input" v-model.number="form.weight">
            </div>
          </div>

          <h6 class="text-info mb-3 border-bottom pb-2 border-secondary">
            상세 체성분 <small class="text-muted">(AI 정확도 향상)</small>
          </h6>
          <div class="row g-3 mb-4">
            <div class="col-6">
              <label class="form-label text-white-50 small">골격근량 (kg)</label>
              <input type="number" step="0.1" class="form-control dark-input" v-model.number="form.skeletal_muscle">
            </div>
            <div class="col-6">
              <label class="form-label text-white-50 small">체지방률 (%)</label>
              <input type="number" step="0.1" class="form-control dark-input" v-model.number="form.body_fat">
            </div>
          </div>

          <h6 class="text-success mb-3 border-bottom pb-2 border-secondary">신체 치수 (cm)</h6>
          <div class="row g-3 mb-4">
            <div class="col-4">
              <label class="form-label text-white-50 small">인심</label>
              <input type="number" step="0.1" class="form-control dark-input" v-model.number="form.inseam">
            </div>
            <div class="col-4">
              <label class="form-label text-white-50 small">팔(상박)</label>
              <input type="number" step="0.1" class="form-control dark-input" v-model.number="form.arm_length_u">
            </div>
            <div class="col-4">
              <label class="form-label text-white-50 small">팔(하박)</label>
              <input type="number" step="0.1" class="form-control dark-input" v-model.number="form.arm_length_l">
            </div>
          </div>

          <h6 class="text-danger mb-3 border-bottom pb-2 border-secondary">목표 설정</h6>
          
          <div class="mb-3">
            <label class="form-label text-white-50 small">나의 각오 (목표)</label>
            <input type="text" class="form-control dark-input" v-model="form.exercise_goal" placeholder="예: 3대 500 달성">
          </div>

          <div class="mb-3">
            <label class="form-label text-white-50 small">목표 운동 시간</label>
            <div class="row g-2">
              <div class="col-6">
                <div class="input-group">
                  <input 
                    type="number" 
                    min="0" max="23" 
                    class="form-control dark-input text-end" 
                    v-model="duration.hours"
                    placeholder="0"
                  >
                  <span class="input-group-text bg-transparent border-secondary text-white-50">시간</span>
                </div>
              </div>
              <div class="col-6">
                <div class="input-group">
                  <input 
                    type="number" 
                    min="0" max="59" 
                    class="form-control dark-input text-end" 
                    v-model="duration.minutes"
                    placeholder="0"
                  >
                  <span class="input-group-text bg-transparent border-secondary text-white-50">분</span>
                </div>
              </div>
            </div>
          </div>

          <div class="mb-3">
            <div class="form-check form-switch">
              <input class="form-check-input" type="checkbox" id="diseaseCheck" v-model="form.has_disease">
              <label class="form-check-label text-white" for="diseaseCheck">운동에 주의가 필요한 질환이 있나요?</label>
            </div>
          </div>

          <div class="d-grid mt-4">
            <button type="submit" class="btn btn-primary fw-bold py-3 save-btn">
              저장하고 적용하기
            </button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, onMounted } from 'vue';
import axios from 'axios';

const props = defineProps(['currentProfile']);
const emit = defineEmits(['close', 'updated']);

// 1. 화면 표시용 시간/분 객체
const duration = reactive({
  hours: 0,
  minutes: 0
});

// 2. 백엔드 전송용 폼 데이터
const form = reactive({
  height: null,
  weight: null,
  skeletal_muscle: null,
  body_fat: null,
  inseam: null,
  arm_length_u: null,
  arm_length_l: null,
  exercise_goal: '',
  exercise_goal_time: null, // 저장 직전에 조합해서 넣음
  has_disease: false
});

// 모달 열릴 때 기존 데이터 채워넣기
onMounted(() => {
  if (props.currentProfile) {
    Object.assign(form, props.currentProfile);

    // [로직 추가] "HH:MM:SS" 문자열을 분해해서 시간/분 입력창에 채워넣기
    if (props.currentProfile.exercise_goal_time) {
      // 예: "01:30:00" -> ["01", "30", "00"]
      const [h, m] = props.currentProfile.exercise_goal_time.split(':');
      duration.hours = parseInt(h);   
      duration.minutes = parseInt(m); 
    }
  }
});

const saveChanges = async () => {
  const token = localStorage.getItem('accessToken');

  // [로직 추가] 시간과 분을 합쳐서 "HH:MM:00" 포맷으로 변환 (백엔드 전송용)
  const h = String(duration.hours || 0).padStart(2, '0');
  const m = String(duration.minutes || 0).padStart(2, '0');
  
  // 폼 데이터에 합친 시간 문자열 저장
  form.exercise_goal_time = `${h}:${m}:00`;

  try {
    // 백엔드 POST 요청 (수정)
    await axios.post(`${import.meta.env.VITE_API_BASE_URL}/users/me/profile`, form, {
      headers: { Authorization: `Bearer ${token}` }
    });
    
    alert("성공적으로 수정되었습니다!");
    emit('updated'); // 부모에게 데이터 갱신 요청
    emit('close');   // 모달 닫기
  } catch (error) {
    console.error(error);
    alert("저장 실패: " + (error.response?.data?.detail || "서버 오류"));
  }
};
</script>

<style scoped>
.modal-overlay {
  position: fixed; top: 0; left: 0;
  width: 100%; height: 100%;
  background: rgba(0, 0, 0, 0.7);
  display: flex; justify-content: center; align-items: center;
  z-index: 1000;
}

.glass-panel {
  background: #2b2d42;
  border: 1px solid rgba(255,255,255,0.1);
  border-radius: 20px;
  width: 90%; max-width: 500px;
  max-height: 90vh;
  display: flex; flex-direction: column;
  box-shadow: 0 20px 50px rgba(0,0,0,0.5);
}

.scrollable-y {
  overflow-y: auto;
  padding-right: 5px;
}

/* 스크롤바 커스텀 */
.scrollable-y::-webkit-scrollbar { width: 6px; }
.scrollable-y::-webkit-scrollbar-thumb { background: #555; border-radius: 3px; }

.dark-input {
  background-color: rgba(0,0,0,0.3);
  border: 1px solid rgba(255,255,255,0.1);
  color: white;
}
.dark-input:focus {
  background-color: rgba(0,0,0,0.5);
  border-color: #a1c4fd;
  color: white;
  box-shadow: none;
}

/* [추가] 입력창 옆 텍스트 스타일 */
.input-group-text {
  border-color: rgba(255, 255, 255, 0.1);
  color: #ccc;
}

.save-btn {
  background: linear-gradient(to right, #667eea, #764ba2);
  border: none;
}

.animate-scale-up {
  animation: scaleUp 0.3s ease-out;
}
@keyframes scaleUp {
  from { transform: scale(0.9); opacity: 0; }
  to { transform: scale(1); opacity: 1; }
}
</style>