# Разработка пакетов

## Минимальный проект

```sh
aquatune create extension ./track-time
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

## Контракт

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
