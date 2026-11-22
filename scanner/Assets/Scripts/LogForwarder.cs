// Пренасочва Unity логовете към PC (UDP). Адресът идва от intent extras,
// които задава studio/wheelxr/deploy.py: -e pc_host <ip> -e pc_port <port>.
// Не е тестван в Unity (няма Unity среда в CI); ръчна проверка: wheelxr-logsink.
using System;
using System.Net.Sockets;
using System.Text;
using UnityEngine;

public class LogForwarder : MonoBehaviour
{
    UdpClient _udp;
    string _host;
    int _port = 9777;

    void Awake()
    {
        DontDestroyOnLoad(gameObject);
        ReadIntentExtras();
        if (string.IsNullOrEmpty(_host)) { return; }  // без адрес: само локални логове
        _udp = new UdpClient();
        Application.logMessageReceivedThreaded += OnLog;
        Send("LogForwarder started, app " + Application.version);
    }

    void ReadIntentExtras()
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        try
        {
            using var player = new AndroidJavaClass("com.unity3d.player.UnityPlayer");
            using var activity = player.GetStatic<AndroidJavaObject>("currentActivity");
            using var intent = activity.Call<AndroidJavaObject>("getIntent");
            if (intent.Call<bool>("hasExtra", "pc_host")) _host = intent.Call<string>("getStringExtra", "pc_host");
            if (intent.Call<bool>("hasExtra", "pc_port")) int.TryParse(intent.Call<string>("getStringExtra", "pc_port"), out _port);
        }
        catch (Exception e) { Debug.LogWarning("intent extras: " + e.Message); }
#endif
    }

    void OnLog(string condition, string stackTrace, LogType type)
    {
        var line = "[" + type + "] " + condition;
        if (type == LogType.Exception || type == LogType.Error) line += "\n" + stackTrace;
        Send(line);
    }

    void Send(string text)
    {
        try
        {
            var bytes = Encoding.UTF8.GetBytes(text);
            _udp.Send(bytes, Math.Min(bytes.Length, 60000), _host, _port);
        }
        catch (Exception) { /* логването не бива да чупи приложението */ }
    }

    void OnDestroy()
    {
        Application.logMessageReceivedThreaded -= OnLog;
        _udp?.Close();
    }
}
