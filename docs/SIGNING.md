# Подпис на Windows файловете (SignPath Foundation)

Решено 09.12: безплатен подпис през SignPath Foundation (отворен код, GPLv3). Подготвено 12.12.
**24.12: засега не ни одобриха: проектът трябва първо да набере популярност.** Пускаме без подпис: стъпките в `release.yml`
остават изключени, README и сайтът казват, че файловете не са подписани. Ще кандидатстваме пак, когато има повече
потребители и споменавания; тогава README и страницата за сваляне трябва отново да споменат SignPath Foundation.
Публичната политика е в `README.md` („Code signing policy“), билдът е в `.github/workflows/release.yml`.

## Какво се подписва
- `PRacingStudio.exe` и `layer/XR_APILAYER_PRACINGLAB.dll` (преди да влязат в инсталатора и zip-а);
- инсталаторът `PRacingStudio-<версия>-setup.exe`.
Деинсталаторът на Inno Setup (`unins000.exe`) се прави от инсталатора при инсталиране и остава неподписан
(за него Inno иска SignTool по време на компилиране; с SignPath това е отделна задача).
Чуждите файлове (Python, Qt, Nuitka) не се подписват (правило на SignPath Foundation).

## Поверителност при инсталация (20.12)
Условие на SignPath: ако програмата праща данни, които човекът не е поискал изрично, политиката за поверителност се
показва при инсталацията и там има опции това да се изключи. Инсталаторът има страница Privacy (`studio.iss`,
`CreatePrivacyPage`): текстът + отметки за анонимните данни (никога сложена предварително) и за проверката за
обновления при старт. Изборът отива в `install_choices.ini` до exe-то; Studio го прилага веднъж
(`install_choices.py`). Политиката е в `README.md`, раздел Privacy.

## Какво остава (по ред)
1. ~~Хранилището да стане публично.~~ Готово (23.12 проверено: публично, GPLv3, 10 издания).
   23.12 още: DLL-ът има име и версия; exe, DLL и инсталаторът са с еднакви ProductName („PRacing MR“) и ProductVersion
   (x.y.z.0), `build_studio.ps1` спира, ако се разминат; README има Uninstall; изданията сочат политиката.
2. Ново кандидатстване (първото, 24.12: още е рано): https://signpath.org/apply (форма). Страницата за сваляне в нея трябва да споменава SignPath
   Foundation: https://pracinglab.com/en/pracing-mr/ (раздел Code signing policy).
   Акаунтът в SignPath и GitHub да са с 2FA.
3. След одобрението в SignPath: проект `PRacing-MR`, политика `release-signing`, връзка с GitHub (trusted build
   system: GitHub.com) и две artifact configurations:
   - `app` (артефактът е zip на папката на Studio):
     ```xml
     <?xml version="1.0" encoding="utf-8"?>
     <artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
       <zip-file>
         <!-- да се добавят и file metadata restrictions: product-name="PRacing MR", еднаква product-version -->
         <pe-file path="PRacingStudio.exe"><authenticode-sign/></pe-file>
         <pe-file path="layer/XR_APILAYER_PRACINGLAB.dll"><authenticode-sign/></pe-file>
       </zip-file>
     </artifact-configuration>
     ```
   - `installer`:
     ```xml
     <?xml version="1.0" encoding="utf-8"?>
     <artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
       <zip-file>
         <pe-file path="PRacingStudio-*-setup.exe"><authenticode-sign/></pe-file>
       </zip-file>
     </artifact-configuration>
     ```
4. В GitHub (Settings -> Secrets and variables -> Actions): secret `SIGNPATH_API_TOKEN`, променлива
   `SIGNPATH_ORGANIZATION_ID`; ако имената в SignPath са други: `SIGNPATH_PROJECT_SLUG`, `SIGNPATH_POLICY_SLUG`.
   Щом има `SIGNPATH_ORGANIZATION_ID`, релийзът подписва (само при публикуване, не на всеки PR) и чака одобрението.
5. Проверка: свален инсталатор -> Свойства -> Digital Signatures; UAC показва издател „SignPath Foundation“.

Да се провери при включването: версията на `signpath/github-action-submit-signing-request` (в release.yml е `@v1`)
и дали пътят със звездичка в `installer` се приема (иначе пълното име на файла от CI).

## Преглед на историята преди публикуване (12.12)
Виж PR описанието на клона `installer-signing`; там е какво е намерено.
