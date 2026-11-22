# Scanner (Quest, Unity 6 + Meta XR SDK)

Още няма Unity проект. Тук идват: Passthrough Camera API, водене на потребителя при скана,
изпращане на кадри + пози към PC. Сега е само `Assets/Scripts/LogForwarder.cs`.

Деплой и логове:
```
wheelxr-logsink                       # на PC: слуша UDP 9777, пише logs/quest.log
wheelxr-deploy Builds/scanner.apk --quest-ip 192.168.1.50
```
Деплоят: adb connect, изключва заспиването, инсталира APK, стартира го с адреса на PC.
Едноредово по USB също работи (без --quest-ip).
