# Патч OpenMW: українські літери в журналі

`ukrainian-journal-index.patch` виправляє дві вади рушія, через які частина
українського перекладу працює гірше, ніж має (звернення #4 на GitHub).

1. **Покажчик тем у журналі** малює зашиту російську абетку (`Ы`, `Э`, без
   `І`, `Ї`, `Є`, `Ґ`). 48 наших тем через це не відкриваються з покажчика.
   Патч бере літери з l10n, ключ `Interface: JournalIndexLetters`. Наш
   `l10n/Interface/uk.yaml` його вже задає.
2. **`Utf8Stream::toLowerUtf8`** знає лише російські великі літери, тож «І»
   і «і» для рушія різні. Ця функція порівнює й назви тем без огляду на
   регістр. Патч додає діапазон U+0400…U+040F і `Ґ` (U+0490).

## Сумісність

- Якщо мова не задає `JournalIndexLetters`, працює старий код без змін:
  латиниця або російська абетка за кодуванням. Для англійської, російської
  й решти мов поведінка та сама.
- Логіку винесено в заголовок `components/misc/journalindex.hpp` (чисті
  функції), тож її можна тестувати без графіки.
- Патч зроблено на гілці `master` OpenMW (грудень 2026); `git apply --check`
  на ній проходить чисто.

## Тести

`apps/components_tests/misc/testjournalindex.cpp`, 9 тестів GoogleTest:
- розбір абетки з l10n;
- відсутній ключ лишає старий покажчик;
- кодування UTF-8 туди й назад;
- розкладка у стовпці (латинська 2×13, російська 2×15 / 3×10, українська 3×11);
- `toLowerUtf8` для українських літер і незмінність старої поведінки;
- `lowerCaseUtf8` на назвах тем;
- `toLowerUtf8` проти ICU (`u_tolower`) на всіх символах, які функція має
  знати: друкований ASCII, німецькі літери, кирилиця U+0400…U+045F, Ґ/ґ.
  Цей тест попросив супровідник OpenMW (AnyOldName3) у MR. Він знайшов
  давню ваду: латинський діапазон ішов до U+005F, і `[ \ ] ^ _` ставали
  `{ | } ~` і DEL. Виправлено (лише A..Z). На наш переклад вада не впливала.

Перевірено MSVC 2022 (`/std:c++17 /W4`, без попереджень) із мінімальною
заміною GoogleTest:
- на виправлених заголовках - 9 тестів, 0 падінь (порівняння з ICU - на
  ICU з Windows SDK, `icu.h`);
- на незміненому `utf8stream.hpp` - 7 падінь із 8, тобто тести справді ловлять ваду.

Повністю OpenMW тут не збирали: `journalbooks.cpp` і `journalwindow.cpp`
звірено з API за кодом (`L10n::Manager::getMessage`, `Settings::gui()`,
типи членів), але скомпілює їх лише CI OpenMW.

## Подано

24 грудня 2026: чернетка merge request
https://gitlab.com/OpenMW/openmw/-/merge_requests/5934, гілка
`ukrainian-journal-index` у форку https://gitlab.com/zhukotanskiyphilip/openmw.
Опис MR написав сам користувач (OpenMW не приймає описів, написаних ШІ).
Перший CI на форку: гілка `ukrainian-journal-index-ci`, той самий коміт.
26 грудня 2026: другий коміт у MR (cca88b2) - тест проти ICU і виправлення
діапазону латиниці. Локальна копія гілки: `E:\Morrowind\OpenMW\openmw-src`
(неглибокий клон, `--depth 5`).

1 січня 2027: на прохання рецензентів три коміти (контролер у покажчику
на наявних літерах, українські літери в DejaVu, контролер у російському
покажчику). CI на них упав 12 збірками, але не через нас: помилка в
`components/myguiplatform/myguidatamanager.hpp` (новіший MyGUI в образі CI).
Upstream це вже виправив, тож у гілку злито `upstream/master` (e34dfab4,
злиття, не rebase, бо force push заборонено). Після цього всі Linux-збірки
й тести пройшли (22 успішні). Упали лише дві, і теж не через нас:
`TriggerNinja` хоче секрет `GITLAB_ACCESS_TOKEN`, якого у форку нема, а
`Fedora_GCC_Ninja` не може завантажити bullet 3.25 з GitHub (404).
Windows-збірки на момент запису ще йшли.

## Як подати в OpenMW

OpenMW приймає звернення й зміни на GitLab: https://gitlab.com/OpenMW/openmw
(потрібен обліковий запис). Текст звернення нижче, патч додається як merge
request або файлом.

---

**Title:** Journal topic index and toLowerUtf8 ignore Ukrainian letters (І, Ї, Є, Ґ)

**Description:**

The journal's topic index uses a hard-coded Russian alphabet whenever the
encoding is win1251 (`createCyrillicJournalIndex` in
`apps/openmw/mwgui/journalbooks.cpp`). Ukrainian has І, Ї, Є and Ґ and has no
Ы, Э or Ё, so in a Ukrainian translation every topic starting with those
letters cannot be reached from the index. In our translation that is 48
topics. The controller navigation in `journalwindow.cpp` assumes the same
fixed alphabet.

`Utf8Stream::toLowerUtf8` also only lowers the Russian range and Ё, so
case-insensitive comparisons treat "І" and "і" as different letters.

Proposed change (patch attached):
- a new l10n message `Interface: JournalIndexLetters`. When a locale defines
  it, the index and the controller navigation use those letters; when it is
  missing (the l10n manager returns the key), the existing Latin/Russian code
  runs unchanged;
- `toLowerUtf8` lowers U+0400..U+040F (Є, І, Ї, Ў, Serbian/Macedonian
  letters; Ё stays as before) and U+0490 Ґ;
- the pure logic lives in `components/misc/journalindex.hpp` with GoogleTest
  coverage in `apps/components_tests/misc/testjournalindex.cpp`.

1 січня 2027: відповідь на коментарі psi29a від 31.12.2026 - три коміти в
гілці форку (ще не запушено, чекають дозволу користувача):
- 2b9b2dc8 - геймпад: рух угору/вниз у покажчику не виходить за останню
  літеру (виправлення psi29a). Перевірено симуляцією всіх натискань: до
  виправлення порожні місця були при 26 літерах у 3 стовпці, 31, 32, 33;
  після - ніде, усі літери досяжні;
- 93b6f25e - DejaVuLGCSansMono.omwfont: Є І Ї є і ї Ґ ґ (у TTF вони є,
  діапазони їх ховали). У MysticCards.ttf українських літер нема зовсім -
  тому переклад ставить власні шрифти з дорисованими літерами;
- 0e727484 - російський покажчик з геймпада (вада вже в master, виправлення
  psi29a): рядків 30 / стовпці замість кількості стовпців, код U+0410
  замість байтів UTF-8. Окремим комітом, щоб його можна було прийняти чи
  винести в окремий MR.
Відповіді в MR пише сам користувач.
