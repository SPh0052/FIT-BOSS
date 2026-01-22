import { createRouter, createWebHistory } from 'vue-router'
import LoginView from '../views/LoginView.vue'
import OnboardingView from '../views/OnboardingView.vue'
import AuthCallbackView from '../views/AuthCallbackView.vue'
import LobbyView from '../views/LobbyView.vue'


const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),
    routes: [
        {
            path: '/',
            name: 'login',
            component: LoginView
        },
        {
            path: '/auth/callback',
            name: 'callback',
            component: AuthCallbackView
        },
        {
            path: '/onboarding',
            name: 'onboarding',
            component: OnboardingView
            // 여기에 나중에 '로그인 안 했으면 접근 불가' 가드(Navigation Guard)를 추가하면 좋습니다.
        },
        {
            path: '/lobby',
            name: 'lobby',
            component: LobbyView
        }
    ]
})

export default router