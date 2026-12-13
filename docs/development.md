# Разработка пакетов

## API AquaTune v1

Начните с [общего урока для Spotify и Spotifast](plugin-tutorial.md) или выполните `aquatune tutorial`. Команда `aquatune create extension ./rewind-ten` создаёт исполняемый пример с типами для редактора. Манифест нового расширения содержит поле `"aquatune": {"api": 1}`. Установка из каталога или репозитория отклоняет неизвестную версию. У отдельного JS-файла манифест отсутствует.

`AquaTune.register({id, setup})` вызывает синхронную функцию `setup(api)` и возвращает функцию выгрузки. Идентификатор имеет длину от 1 до 80 символов, начинается с латинской строчной буквы или цифры, допускает также точку, дефис и подчёркивание. Повторная регистрация того же идентификатора в одном контексте запрещена. Верните из `setup` функцию для освобождения собственных ресурсов, например таймеров. При вызове функции выгрузки подписки, страницы и кнопки, созданные через API, снимаются автоматически. При закрытии процесса выполнение завершающего кода не гарантируется.

| Свойство объекта `api` | Действие |
| --- | --- |
| `client`, `mode` | Клиент `spotify` или `spotifast` и среда `native`, `web` либо `panel`. |
| `supports(name)` | Проверяет функции `player`, `events`, `settings`, `notify`, `ui.button`, `dom`, `ui.page`. Страницы доступны в Spotify. Проверка сообщает о наличии интерфейса. У конкретного трека перемотка может быть недоступна. |
| `player.snapshot()` | Новая копия состояния с полями `track`, `positionMs`, `durationMs`, `playing`, `volume`. У трека есть `title`, `artist`, `album`, `uri`. Без выбранной песни `track` равен `null`. Неизвестные строки пустые. |
| `player` | `play()`, `pause()`, `toggle()`, `next()`, `previous()`, `seek(ms)`, `setVolume(level)`. Громкость от 0 до 1. |
| `on(event, fn)` | Подписка на `track`, `playback`, `progress` или `volume`. Обработчик получает состояние. Возвращается функция отписки. |
| `notify(message, error?, durationMs?)` | Короткое сообщение. В нативном клиенте оно отображается в описании плагина. |
| `ui.button({label, onClick})` | Возвращает кнопку с изменяемой подписью `label` и методом `remove()`. При нажатии приходит актуальное состояние. |
| `ui.page({label, render})` | Добавляет пункт в меню. `render(root)` получает элемент центральной области и может вернуть функцию очистки. Методы страницы включают `open()`, `close()` и `remove()`. |
| `settings` | `get(key, fallback)`, `set(key, value)`, `remove(key)` работают с JSON локально. Используется префикс идентификатора плагина. В браузере этот префикс не изолирует недоверенный код. |

В QuickJS настройки контекста сохраняются при размере до 128 КиБ. Нативный клиент принимает до 64 действий и до восьми команд за цикл опроса. Избегайте тяжёлой работы в обработчике. События приходят при изменении данных, частота опроса зависит от клиента.

## Классические расширения Spicetify

```sh
aquatune create extension ./track-time --api spicetify
aquatune check ./track-time
aquatune pack ./track-time
aquatune install ./track-time
aquatune enable track-time
```

Команда `create` создаёт `manifest.json`, сценарий, заготовку README и векторное превью. Команда `check` проверяет пути, формат и хеши локальных файлов. Команда `pack` собирает архив рядом с каталогом. Запуск кода и проверка поведения выполняются отдельно.

```js
const {Player, Playbar, showNotification} = Spicetify;
new Playbar.Button("Track time", "clock", () => {
  const track = Player.data?.item;
  if (track) showNotification(track.name + " · " + Player.formatTime(Player.getProgress()));
});
```

Для Spotify закройте клиент, выполните `aquatune apply spotify` и откройте его. Для Spotifast с адаптером перейдите в Marketplace → Installed. У простых расширений команды появляются в карточках. Сочетания клавиш представлены действиями. WebKit-модуль открывается по кнопке **Open extension**. У него отдельное хранилище и отдельное окно, а каталог остаётся в плеере.

## Совместимый интерфейс window.Spicetify

- `Player.data` равно `null` без трека. `getProgress()` и `getDuration()` возвращают миллисекунды. `seek(0.5)` перемещает в середину. CLI Spotifast округляет до секунд.
- Поддерживаются события `songchange`, `onplaypause`, `onprogress` и `onvolumechange`. Получение состояния основано на опросе. Выделяйте обработчики в именованные функции, чтобы можно было отписаться.
- Есть основные операции `Menu`, `ContextMenu`, `Topbar`, `Playbar`, `PopupModal`, `URI`, `LocalStorage` и `Keyboard`. Нативный контекст использует текущий трек. Доступные действия и DOM различаются.
- В браузерных средах доступны React 18, ReactDOM, ReactDOMServer и фабрики JSX. Поддерживаются однофайловые ES-модули. Для относительных импортов заранее собирайте пакет в один файл. Внешние импорты зависят от политик браузера и сервера.
- `CosmosAsync` ограничен общедоступными HTTPS-запросами. Авторизация, приватный GraphQL и полная маршрутизация Custom Apps не реализованы.
- Активная тема и названия расширений доступны в `Config`. CSS относится к веб-клиенту. Файлы `include` и произвольные ресурсы из манифеста автоматически не исполняются.

## Тема

```sh
aquatune create theme ./coral
aquatune check ./coral
aquatune install ./coral
aquatune theme coral --scheme lagoon
aquatune pack ./coral
```

Задайте именованные секции в `color.ini`. Поддерживаются значения `#abc`, `1D1D1D` и `12, 34, 56`. Веб-тема может использовать переменные `--spice-main` и `--spice-rgb-main`. Для обеих программ перед первым применением закройте клиенты и выполните `aquatune apply both`.

## Воспроизводимая проверка

```sh
python3 build.py
python3 -m unittest discover -s tests -v
python3 -m compileall -q aquatune
ruff check aquatune tests build.py vendor.py
python3 tests/browser.py dist/aquatune-0.1.0.pyz
```

Для полного набора нужны QuickJS-NG, Python Playwright и Chromium. Можно указать `CHROME_BIN`. Браузерный тест подменяет ответы сети локальными примерами и не использует аккаунт. Тест импорта React выполняется из собранного архива.
