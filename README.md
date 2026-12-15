# Artikel-Trainer — тренировка немецких артиклей (der/die/das)

Реализация по архитектурному документу `../german-articles-trainer-architecture.md`.
MVP: M0 (данные) + M1 (ядро) + часть M2 (объяснения по правилам, адаптивный band,
sentence-промпты для многоартикльных слов).

## Запуск

```bash
cd artikel-trainer
python3 server.py --port 8096 --host 0.0.0.0   # Live: LaunchAgent com.artikel.trainer
# пересобрать датасет из источников:
python3 pipeline/build_dataset.py     # -> data/app.db
```

Зависимостей нет: Python 3.9+ stdlib (sqlite3, http.server) + статический клиент
(`web/`, vanilla JS). Для удалённого доступа — `python3 server.py --host 0.0.0.0`
или tailscale serve.

## Структура

```
pipeline/
  build_dataset.py   # импорт: wordhoard.db + german-nouns CSV -> data/app.db
  rules.json         # 20 правил (suffix + lemma_list), исключения из данных
  amb_words.json     # курируемые многоартикльные слова (Band, See) с примерами
server.py            # REST API + статика (stdlib)
web/                 # PWA-клиент: Trainer / Folders / Stats / Settings
data/
  sources/           # wordhoard.db (88MB), nouns.csv (20MB)
  app.db             # рабочая БД (генерируется)
```

## Что реализовано

- **Банк слов**: 7 558 существительных из top-20k по частотности (wordhoard),
  род — Wiktionary (при единственном варианте) иначе wordhoard; 103 pluralia tantum
  отсеяны (die Eltern, die Ferien…), 4 конфликтных слова помечены и исключены из автосессий.
- **Уровни A1–C1**: cefr_estimate wordhoard (C2 свернута в C1); A1–B1 kotированы
  по спискам Goethe (внутри датасета, не редистрибутируются).
- **Правила**: 20 правил, `verified` проставляется офлайн (род слова совпадает с родом
  правила + слово не в исключениях). Объяснение показывается только при ошибке
  и только если правило вообще применимо — нет правила, нет подсказки; противоречия
  базе не показываются никогда (der Knochen не попадёт под «-chen = das»).
- **Формат ответа**: всегда три кнопки der/die/das (горячие клавиши 1-2-3); поле ввода
  и умлаут-панель убраны — для артиклей умлауты не нужны.
- **Интерфейс на немецком** (Training / Ordner / Statistik / Einstellungen); уровень
  в UI называется **Niveau** (внутреннее имя поля в БД/API — `band`: «полоса» шкалы
  уровней, как в frequency band).
- **Адаптивный band**: окно последних 30 ответов; ≥85% на ≥2 сессиях → вверх,
  ≤60% → вниз; гистерезис.
- **SRS**: SM-2 (карточка: интервал/ease/due/lapses).
- **Многоартикльные слова**: Band (das лента / der том / die группа), See (der озеро /
  die море) — тип промпта `sentence_cloze`: короткое предложение с пропуском артикля,
  значение определяется контекстом; пример не выдаёт род окончаниями прилагательных
  (датив: «mit einem roten Band»). Ещё ~190 слов-кандидатов помечены `amb_candidate`
  (мультивариативный род в CSV) —READY для курации.
- **Папки**: CRUD, m2m, поиск по банку, drill-режим («тренировать папку»),
  пользовательские слова обходят частотный фильтр (поле `user_added`).
- **Ошибки**: неверный ответ автоматически попадает в системную папку «Fehler»
  (`folders.system=1`, создаётся при первом промахе) и возвращается в начало очереди,
  пока не будет дан верный ответ («искупление»). После верного ответа включается
  интервальное повторение: через **2 сессии**, затем **4**, **8** и **16** сессий
  после предыдущей проверки; ошибка на любом шаге сбрасывает цикл в начало
  («искупление» заново); после 4-й успешной проверки слово выпускается из папки.
  Счётчик сессий — `user_state.session_count` (растёт при создании сессии).
  После завершения сессии показывается сводка «X von Y richtig» + число ошибок.
- **Статистика**: точность (общая/окно 30), матрица путаницы der/die/das,
  прогресс по правилам, выученные карточки.

## API (кратко)

```
GET  /api/meta                       полосы, band, prefs, инфо о датасете
GET/PUT /api/user/state              band, session_size
POST /api/sessions                   {mode: mixed|drill, size?, folder_id?, seed?}
GET  /api/sessions/:id/next          карточка: choice|sentence_cloze
POST /api/sessions/:id/answer        {word_id, given, ms} -> feedback + explanation
POST /api/sessions/:id/finish        закрыть сессию, пересчитать band
GET  /api/words?q=&folder_id=&limit= поиск по банку
GET/POST /api/folders, DELETE /api/folders/:id
POST /api/folders/:id/words, DELETE /api/folders/:id/words/:word_id
GET  /api/stats/summary|confusion|rules
```

## Источники и лицензии

| Слой | Источник | Лицензия |
|---|---|---|
| Частоты | OpenSubtitles-2018 через hermitdave/FrequencyWords (в составе wordhoard) | MIT |
| Род + флексия | German Wiktionary через gambolputty/german-nouns | CC-BY-SA-4.0 |
| Готовая сборка | natema/wordhoard v0.1.0 (Releases) | CC-BY-SA-4.0 |
| CEFR A1–B1 | Goethe-Institut Wortlisten (калибровка, не редистрибутируется) | © Goethe |

## Известные ограничения (MVP)

- 4 слова с конфликтом рода (Sekretärin, Schülerin, Pin, Aa) исключены из автосессий —
  нужны ручные правки; находятся через поиск (`конфликт рода` в папках).
- Примеры предложений для обычных слов не подтягиваются (Tatoeba — план v2);
  fallback-объяснение «запомни: der/die/das …».
- Папки не подмешиваются в mixed-сессию автоматически (только drill-режим) —
  в плане было «опционально».
- Band-промос требует ≥2 сессий в окне 30 ответов (иначе гонка на одной сессии).