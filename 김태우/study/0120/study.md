**바닥만들기**
**[Hierarchy]** 창 빈 공간 우클릭 -> **3D Object** -> **Plane**.

**색깔 입히기 (Material):**

- **[Project]** 창의 `Assets` 폴더 우클릭 -> **Create** -> **Material**.
- Inspector 창에서 **Albedo** 옆의 흰색 네모를 클릭 -> **검은색(또는 진한 회색)** 
- 만들어진 Material파일을 드래그해서, 화면 중앙의 바닥(`Ground`)에 던짐

플레이어, 보스 만들기(임시로 캡슐) - 나중에 모델 덮어씌울수있음
[Hierarchy] 우클릭 -> 3D Object -> Capsule.

HP바 만들기
[Hierarchy] 우클릭 -> UI -> Slider.
제일 앞 도형 삭제할려면 Handle Slide Area 삭제
위치 수정할려면 Inspector Rect Transform -> 앵커(과녁 모양) 클릭 -> Alt 키 누른 채 -> 맨 위 중앙(Top Center) 클릭.

만든것들 조립
빈 오브젝트 생성: [Hierarchy] 우클릭 -> Create Empty.
이름: GameManager(예시)

스크립트 장착: 방금 만든 BattleManager 스크립트를 드래그해서 GameManager에 넣음

HP바 연결 :  GameManager의 Inspector를 보면 Hp Slider라는 빈칸이 있음
아까 만든 UI BossHP 를 드래그해서 이 빈칸에 넣기

HP바가 빨간색으로 다 채워지지 않을때 
1.[Hierarchy] 창에서 BossHPBar의 화살표를 눌러 세부설정 보기.
2.Fill의 바로 위에 있는 Fill Area를 클릭
3.오른쪽 [Inspector] 창의 Rect Transform을 확인
4.Left: 5, Right: 15 같이 적혀있는 숫자를 모두 0으로 변경


오류
nvalidOperationException: You are trying to read Input using the UnityEngine.Input class, but you have switched active Input handling to Input System package in Player Settings.
해결방법
Edit -> Project pfofile -> player -> Active Input Handling -> Input System Package (New) 를 Both 로 변경

