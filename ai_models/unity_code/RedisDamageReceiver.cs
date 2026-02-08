using UnityEngine;
using StackExchange.Redis;
using System;

public class RedisDamageReceiver : MonoBehaviour
{
    private ConnectionMultiplexer redis;
    private ISubscriber sub;

    [Header("🔗 Redis 설정")]
    public string redisAddress = "127.0.0.1:6379"; // 기본값
    public string channelName = "exercise:session:1"; // 기본값

    [Header("⚔️ 참조 객체")]
    public MagicTester magicTester;

    // [수정] 외부(NetworkManager)에서 주소와 채널을 넣어주면 연결을 시작함
    public void InitializeAndConnect(string address, string channel)
    {
        this.redisAddress = address;
        this.channelName = channel;
        
        Debug.Log($"[Redis] 설정 로드: {redisAddress}, 채널: {channelName}");
        
        if (redis != null) redis.Close(); // 기존 연결이 있다면 정리
        ConnectToRedis();
    }

    void Start()
    {
        // 배포 버전에서는 NetworkManager가 호출해주므로 여기서는 아무것도 하지 않거나, 
        // 로컬 테스트용으로만 남겨둡니다.
    }

    void ConnectToRedis()
    {
        try
        {
            // abortConnect=false: 서버가 당장 꺼져있어도 클라이언트가 오류로 멈추지 않게 함
            redis = ConnectionMultiplexer.Connect(redisAddress + ",abortConnect=false");
            sub = redis.GetSubscriber();

            sub.Subscribe(RedisChannel.Literal(channelName), (channel, message) => {
                string msgStr = message.ToString();
                int damage = 0;
                string msgType = "UNKNOWN";

                try {
                    var baseMsg = JsonUtility.FromJson<BaseMessage>(msgStr);
                    msgType = baseMsg.type ?? "UNKNOWN";

                    if (msgType == "REP_COMPLETE")
                    {
                        var repData = JsonUtility.FromJson<RepCompleteData>(msgStr);
                        damage = repData.rep_damage;
                    }
                    else if (msgType == "SET_COMPLETE")
                    {
                        damage = 0; // 세트 완료 시에는 중복 공격 방지
                    }
                    else
                    {
                        int.TryParse(msgStr, out damage);
                    }
                } catch {
                    int.TryParse(msgStr, out damage);
                }

                if (UnityMainThreadDispatcher.Instance() != null && damage > 0)
                {
                    UnityMainThreadDispatcher.Instance().Enqueue(() => {
                        if (magicTester != null) magicTester.ProcessAIDamage(damage);
                    });
                }
            });

            Debug.Log($"✅ Redis 구독 성공! 채널: {channelName}");
        }
        catch (Exception e)
        {
            Debug.LogError($"❌ Redis 연결 실패: {e.Message}");
        }
    }

    private void OnApplicationQuit()
    {
        if (redis != null) redis.Close();
    }
}