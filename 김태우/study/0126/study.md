# Fit-Boss 프로젝트 노트: 메인 시작 화면 구현

## 1. 핵심 기능 (Key Features)

- **UI 패널 시스템**: 하나의 씬(Scene) 안에서 여러 화면(시작 화면, 모드 선택창)을 오브젝트 활성화/비활성화(`SetActive`) 방식으로 전환.
- **TextMesh Pro (TMP) 기반 텍스트**: 고해상도 및 한글 폰트(메이플스토리체) 적용을 위한 SDF 에셋 생성 및 활용.
- **씬 전환 (Scene Management)**: 버튼 클릭 시 메인 화면에서 실제 게임 화면(`BattleScene`)으로 데이터 흐름 연결.
- **이벤트 시스템**: 버튼 컴포넌트의 `On Click()` 이벤트를 통해 C# 스크립트의 함수를 호출하는 구조.

---

## 2. 유니티 조작 및 설정 중요 포인트

- **Font Asset Creator**:
    - 한글 폰트 적용 시 **Character Set**을 `Custom Range`로 설정하고 한글 범위(`3130-318F, AC00-D7A3, 0020-007E`)를 반드시 입력해야 글자가 깨지지 않음.
    - `Atlas Resolution`을 높게(2048~4096) 잡아야 많은 양의 한글 글자를 선명하게 담을 수 있음.
- **Build Settings**:
    - `File > Build Settings`에서 사용할 모든 씬을 등록해야 `LoadScene` 함수가 작동함. 등록되지 않은 씬은 로드 시 에러 발생.
- **Hierarchy 구조화**:
    - 배경(Background)과 로고(Logo)는 최상위에 두어 화면 전환 시에도 고정되게 함.
    - 화면별로 `Panel` 역할을 하는 빈 오브젝트(GameObject)를 만들어 버튼들을 그룹화 관리.
    - 

## 3. 최종 완성 코드 (C# Script)

**파일명: `MainMenuHandler.cs`**

```jsx
using UnityEngine;
using UnityEngine.SceneManagement; // 씬 전환 기능을 위한 네임스페이스

public class MainMenuHandler : MonoBehaviour
{
    [Header("UI Panels")]
    // 유니티 인스펙터에서 드래그 앤 드롭으로 연결
    public GameObject startPanel;           // 게임 시작/종료 버튼 그룹
    public GameObject modeSelectionPopup;   // 솔로/팀 모드 선택 버튼 그룹 

    // 1. 초기화: 게임 시작 시 시작 화면만 켜고 팝업은 숨김
    private void Start()
    {
        if (startPanel != null) startPanel.SetActive(true);
        if (modeSelectionPopup != null) modeSelectionPopup.SetActive(false);
    }

    // 2. 모드 선택창 열기: [StartButton]에 연결
    public void OpenModeSelection()
    {
        if (startPanel != null) startPanel.SetActive(false);
        if (modeSelectionPopup != null) modeSelectionPopup.SetActive(true);
    }

    // 3. 게임 시작: [SoloButton] 또는 [TeamButton]에 연결
    public void StartGame()
    {
        // 실제 씬 파일명과 대소문자까지 일치해야 함
        SceneManager.LoadScene("BattleScene"); 
    }

    // 4. 게임 종료: [ExitButton]에 연결
    public void QuitGame()
    {
        Debug.Log("게임 종료");
        Application.Quit(); // 빌드된 게임 종료 (에디터에선 로그만 출력)
    } 
}
```

# 🛠️ Fit-Boss 프로젝트: 주요 오류 및 해결 방법 리포트

## 1. TextMesh Pro(TMP) 관련 오류

### ❌ 현상: 한글 글자가 사각형(□)으로 나오거나 안 보임

- **원인**: TMP의 기본 폰트(LiberationSans)는 영문 전용이라 한글 유니코드 데이터를 가지고 있지 않음.
- **해결**:
    1. 한글 폰트(`.ttf`) 파일을 유니티에 넣음.
    2. `Font Asset Creator` 실행.
    3. **Character Set**을 `Custom Range`로 설정하고 한글 범위 코드(`3130-318F, AC00-D7A3, 0020-007E`) 입력 후 `Generate`.

### ❌ 현상: `NullReferenceException` / `UnassignedReferenceException`

- **원인**: 폰트 에셋을 생성하는 과정에서 데이터(Material) 연결이 끊겼거나, 유니티가 삭제된 옛날 폰트 정보를 계속 참조하려고 함.
- **해결**:
    1. 생성된 SDF 폰트 파일의 `Inspector`에서 `Material` 슬롯이 비어있으면 직접 드래그해서 넣어줌.
    2. 해결 안 될 시 씬 안의 깨진 텍스트를 지우고 새로 생성하거나, 유니티 재실행 및 `Library` 폴더 삭제 후 재빌드.

---

## 2. 씬 전환(Scene Management) 오류

### ❌ 현상: `Scene '2.BattleScene' couldn't be loaded...`

- **원인 1 (등록 문제)**: 유니티의 빌드 목록에 이동할 씬이 등록되지 않음.
- **원인 2 (이름 불일치)**: 코드에 적은 이름(`"2.BattleScene"`)과 실제 파일 이름(`"BattleScene"`)이 다름.
- **해결**:
    1. `File > Build Settings`를 열고 모든 씬 파일을 **Scenes In Build** 창으로 드래그하여 등록.
    2. 스크립트의 `SceneManager.LoadScene("이름")` 안의 텍스트를 실제 파일명과 대소문자까지 똑같이 맞춤.

---

## 3. 스크립트 및 컴포넌트 오류

### ❌ 현상: `The referenced script (Unknown) on this Behaviour is missing!`

- **원인**: 유니티 에디터 외부에서 스크립트 파일명을 바꿨거나, 클래스 이름과 파일 이름이 달라서 연결이 끊김.
- **해결**:
    1. `Inspector` 창에서 노란색 경고가 뜬 `Missing (Mono Behaviour)` 컴포넌트를 제거(`Remove`).
    2. 올바른 스크립트 파일을 다시 해당 오브젝트(Canvas 등)에 드래그 앤 드롭으로 연결.

---

## 4. UI 및 Rect Transform 설정

### ❌ 현상: 배경 이미지가 화면에 꽉 차지 않거나 비율이 깨짐

- **원인**: 앵커(Anchor) 설정이 제대로 안 되어 있거나 이미지 비율 유지(Preserve Aspect) 옵션 때문임.
- **해결**:
    1. `Rect Transform`의 왼쪽 상단 **Anchor Presets** 아이콘 클릭.
    2. **`Alt` 키**를 누른 상태에서 오른쪽 하단의 **Stretch** 아이콘을 선택하여 캔버스에 강제 밀착.
    3. 비율이 중요하다면 `Image` 컴포넌트의 `Preserve Aspect`를 체크하고 `Scale`로 조절.