## 스프린트

- 각 스프린트는 `1주일`을 기준으로 진행한다.
- 각 스프린트 기준으로 1인당 40 Story Points의 스토리 포인트가 부여된다.
    - → 1인당 하루 8 Story Points의 이슈 추천

## Story Points

- Story Points : 0, 1, 2, 3, 5, 8, 13
- 하나의 이슈는 Story Points가 4를 넘지 않도록 주의
- 어떻게 작업 진행해야하는지 생각

| Story Points | 난이도 |
| --- | --- |
| 1 | 거의 생각 없이 바로 가능 |
| 3 | 평범한 작업 |
| 5 | 고민 필요, 약간의 리스크 |
| 8 | 크거나 불확실 → 쪼개야 할 수도 |
| 13 | 스토리 아님, 에픽 수준 |

## 이슈관리

- 최초 이슈를 할당받으면 담당자는 `Story Points`를 부여한다.
- 또한 해당 이슈의 `우선 순위`를 설정한다.
- 작업 들어가기전 상태 :  `해야 할 일 -> 진행중` 상태 최신화
- 완료 후 : `진행중 -> 완료`  상태 최신화
- `설명`란에 담당자가 최대한 자세히 해당 이슈의 내용을 작성한다.
- 모든 이슈 관련 문의는 `댓글` 기능을 통해 이뤄지며 SNS는 지양한다.

[사진 첨부해서 설명하기]

### 이슈 제목(Title) 규칙

- `[파트] 동사 + 대상 + 목적`

<aside>
💡

**예시**

- [AI] 위험 객체 충돌 판단 로직 구현
- [FE] 지도 화면 UI 개선
- [BE] 사용자 이동 로그 API 구현
- [IoT] 진동 모터 제어 테스트
</aside>

### Epic 제목 규칙

- `기능명` 또는 `목표`
- Epic Description 필수 요소 : 🎯 목적, 📌 포함 기능, 🚫 제외 범위

---

## 4️⃣ Story 컨벤션

- `[도메인] 사용자로서 ~할 수 있다`

<aside>
💡

### Description

As a [사용자]
I want to[행동]
So that[이유/가치]

As a 시각장애인
I want 다가오는 
So that 안전하게 회피할 수 있다

</aside>

---

## 5️⃣ Task 컨벤션

- `[기술/영역] 구체적 작업 내용`

<aside>
💡

### 예시

- [CV] 객체 속도 계산 로직 구현
- [Sensor] 초음파 거리 데이터 필터링
- [API] 위험 알림 이벤트 전송
</aside>

## 6️⃣ Bug 컨벤션

- `[Bug][영역] 문제 요약`

<aside>
💡

### Description 템플릿

```jsx
📌 발생 위치:
📌 문제 설명(+정상동작과의 차이):
📌 기대 결과:
📌 실제 결과:
📌 우선순위:
```

</aside>

## 8️⃣ 우선순위(Priority) 기준

| 우선순위 | 기준 |
| --- | --- |
| Highest | 데모/안전/차단 이슈 |
| High | 핵심 기능 |
| Medium | 일반 기능 |
| Low | 개선/리팩토링 |

---

## 📌 Git 연동 3대 컨벤션

### 1️⃣ 브랜치 이름

```
feature/JIRA-123-risk-detection

```

의미:

- `feature` : 작업 타입
- `JIRA-123` : 이슈 번호
- `risk-detection` : 작업 요약

### 📌 라벨 사용 예시

이슈:

```
[AI] 위험 객체 접근 판단 로직

```

라벨:

- `ai`
- `cv`
- `urgent`

➡ 의미:

- AI 작업
- 컴퓨터 비전 관련
- 우선 처리 필요

---

### 설명

> 에픽(Epic), 스토리(Story), 작업(Task), 버그(Bug)
> 

![](https://blog.kakaocdn.net/dna/buiFfJ/btsCOzEWtUA/AAAAAAAAAAAAAAAAAAAAABIX_XMjaD7gSfI3QscTGhP5xACw95RDesMQuAUwRg2d/img.png?credential=yqXZFxpELC7KVnFOS48ylbz2pIh7yKj8&expires=1769871599&allow_ip=&allow_referer=&signature=g65aW%2FcEbBnqWYGznnWNZ8gli1k%3D)

Jira 프로젝트 유형의 구분(출처: Atlassian 공식 페이지, https://www.atlassian.com/agile/project-management/epics-stories-themes)

### **(2) 스토리(Story) & 작업(Task)**

### **스토리와 작업의 차이점(요약)**

|  | 스토리(Story) | 작업(Task) |
| --- | --- | --- |
| **목표** | 문제에 대한 사용자 관점 표시 | 문제 해결 프로세스의 단계를 나타냄 |
| **범위** | 프로젝트의 비전, 목표, 이점을 명시 | 스프린트 또는 스크럼의 개별 조각 |
| **지속** | 스토리를 구성하는 모든 작업이 완료어야 종료되며 때로는 여러 스프린트를 거쳐 완료됨 | 하루 안에 완료됨 |
| **책임자** | 프로젝트 리더에게 할당리더가 완료하거나 작업으로 나눌 수 있음 | 특정 팀 구성원에게 할당됨 |