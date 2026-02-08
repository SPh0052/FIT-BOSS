using UnityEngine;
using UnityEngine.Networking;
using System.Collections;
using System.Text;
using UnityEngine.SceneManagement;

public class FitBossNetworkManager : MonoBehaviour { 
    public static FitBossNetworkManager Instance;

    public bool isLocalTest = false;
    private string baseUrl => isLocalTest 
        ? "http://localhost:8000/api/v1/game" 
        : "https://i14e102.p.ssafy.io/api/v1/game";

    public int currentUserId = 0;
    public string currentUserToken = "";
    public int currentLogId = 0;

    void Awake() { 
        if (Instance == null) { 
            Instance = this; 
            DontDestroyOnLoad(gameObject); 
        } else { 
            Destroy(gameObject); 
            return; 
        }

        ParseCommandLineArgs(); // 실행 시 인자 분석
    }

    private void ParseCommandLineArgs() {
        string[] args = System.Environment.GetCommandLineArgs();
        
        string webRedisAddr = "";
        string webChannel = "";

        foreach (string arg in args) { 
            if (arg.Contains("fitboss://")) { 
                string[] splitUrl = arg.Split('?'); 
                if (splitUrl.Length > 1) { 
                    string[] paramsPairs = splitUrl[1].Split('&'); 
                    foreach (string pair in paramsPairs) { 
                        // 기존 로직
                        if (pair.StartsWith("token=")) { 
                            currentUserToken = UnityWebRequest.UnEscapeURL(pair.Substring("token=".Length)).TrimEnd('/');
                            PlayerPrefs.SetString("UserToken", currentUserToken); 
                        }
                        else if (pair.StartsWith("userId=")) { 
                            if (int.TryParse(pair.Substring("userId=".Length).TrimEnd('/'), out int id)) { 
                                currentUserId = id; 
                            }
                        }
                        // [추가] Redis 정보 파싱
                        else if (pair.StartsWith("redisAddr=")) {
                            webRedisAddr = UnityWebRequest.UnEscapeURL(pair.Substring("redisAddr=".Length)).TrimEnd('/');
                        }
                        else if (pair.StartsWith("channel=")) {
                            webChannel = UnityWebRequest.UnEscapeURL(pair.Substring("channel=".Length)).TrimEnd('/');
                        }
                    }
                }
            }
        }

        // [추가] 추출된 정보가 있다면 Redis 리시버 초기화
        if (!string.IsNullOrEmpty(webRedisAddr) && !string.IsNullOrEmpty(webChannel)) {
            var receiver = FindObjectOfType<RedisDamageReceiver>();
            if (receiver != null) {
                receiver.InitializeAndConnect(webRedisAddr, webChannel);
            }
        }
    }

    // ... 기존 CallGameStart, CallGameEnd 로직 유지
}