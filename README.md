<p align="center"><img src="packaging/aquatune.svg" width="96" alt="AquaTune"></p>

# AquaTune

Локальная тестовая версия 0.1.0 для Linux. AquaTune добавляет страницу Marketplace в Spotify Desktop и в сборку [Spotifast](https://spotifast.rocks/) с нативным адаптером. Отдельная установка [Spicetify](https://spicetify.app/) не требуется. В проекте собственная реализация части интерфейсов для расширений.

| Возможность | Spotify Desktop | Spotifast 0.18.0 |
| --- | --- | --- |
| Marketplace | Центральная область рядом с библиотекой | Центральная область под штатной панелью |
| Установка | Подтверждение и перезагрузка интерфейса | Подтверждение и перезапуск процесса |
| Расширения | Скрипты и браузерные модули | QuickJS для простых расширений, WebKitGTK для веб-модулей |
| Темы | Палитра, CSS и собственные CSS-фрагменты | Нативная палитра |
| Spicy Lyrics | Загрузчик 6.6.10 и кнопка проверены. Получение текста не подтверждено | Сервер не разрешает запросы из Spotifast. Доступна отдельная встроенная панель текстов |

В каталоге нажмите **Download**. Можно подтвердить установку или выбрать **Continue browsing** и позже вернуться в **Installed**. В Spotify временные загрузки и изменения из самого приложения сохраняются в профиле клиента. Команда `aquatune apply spotify` переносит в него снимок профиля CLI. Изменения из Spotify автоматически в Spotifast не переносятся.

Расширения выполняют сторонний код. В Spotify он работает в контексте страницы клиента. Проверяйте автора и происхождение файлов. Хеш загрузчика не охватывает код, скачиваемый им позднее. AquaTune не передаёт плагинам сессионные токены через совместимый API. Некоторые расширения зависят от этого, внутренних сервисов, React-компонентов Spotify или конкретной разметки.

## Первый плагин для двух плееров

[Общий туториал](docs/plugin-tutorial.md) проведёт от пустой папки до работающей кнопки перемотки. Команда `aquatune tutorial` показывает его без интернета. Шаблон содержит подсказки типов для редактора. Для локальной симуляции нужен QuickJS-NG.

```sh
aquatune create extension ./rewind-ten
aquatune check ./rewind-ten
aquatune test ./rewind-ten --press 1
```

Для нового кода есть `AquaTune.register` и API v1. Команда `aquatune create extension ./track-time --api spicetify` создаёт пример для классического `window.Spicetify`.

## Сборка

Для AquaTune нужен Python 3.10 или новее. Первая сборка скачивает из npm архивы React и React DOM 18.3.1, сверяет SHA-256 и сохраняет их в `build/vendor`. Требуются только стандартные модули Python. Архив `.pyz` содержит зависимости веб-интерфейса и их лицензии.

```sh
python3 build.py
./dist/aquatune-0.1.0.pyz --version
packaging/install.sh
```

Установщик размещает команду в `~/.local/bin`. Откройте Spotify хотя бы один раз. Закройте его перед применением изменений. Проверена установка Linux с правами записи в `Apps` пользователя.

```sh
aquatune status
aquatune apply spotify
```

Для Spotifast нужна сборка с нативным адаптером. Подготовьте инструменты сборки [Spotifast v0.18.0](https://github.com/crmne/spotifast/tree/v0.18.0) и pip. При необходимости установите системные PyGObject, GTK 4, WebKitGTK 6 и playerctl. Последний помогает определить URI трека. Один из способов собрать оба компонента на чистой машине приведён ниже.

```sh
git clone --depth 1 --branch v0.18.0 https://github.com/crmne/spotifast.git ../spotifast-0.18.0
packaging/install.sh --spotifast ../spotifast-0.18.0
```

Скрипт проверяет ревизию, собирает в отдельном каталоге и оставляет отличающийся существующий `~/.local/bin/spotifast` нетронутым. В этом случае подготовленная программа будет в `dist/spotifast`. Для движка локальных расширений используется `quickjs-ng==0.18.0.2`. Запустите Spotifast, затем полностью закройте его и выполните `aquatune apply spotifast` для первой установки палитры. Войдите в аккаунт самостоятельно. Без системной связки ключей после перезапуска может потребоваться повторный вход.

## Управление

```sh
aquatune market search "seek song"
aquatune market show Tetrax-10/Spicetify-Extensions
aquatune install Tetrax-10/Spicetify-Extensions --name "Seek Song"
aquatune list
aquatune enable seek-song
aquatune theme lagoon
aquatune apply spotify
```

Для импорта локальных файлов подходит `aquatune import ~/.config/spicetify`. Импорт не включает JavaScript автоматически. `aquatune open` просит Spotifast показать встроенную страницу. `aquatune web ID` открывает отдельный модуль WebKit. `aquatune run` запускает экспериментальную браузерную панель для разработки отдельно от штатной навигации.

Данные и исходные резервные копии находятся в `~/.config/aquatune` или в `$XDG_CONFIG_HOME/aquatune`. `aquatune restore spotify` восстанавливает исходный интерфейс из сохранённого архива. `aquatune restore spotifast` восстанавливает палитру и выбранную тему. Нативная страница входит в исполняемый файл Spotifast. После обновления Spotify используйте `aquatune backup spotify --refresh` только для проверенной чистой копии клиента.

## Сайт

Публичные файлы находятся в [site](site/). Откройте `site/index.html` для локального просмотра. Демоплеер работает без звука, учётной записи и подключения к музыке пользователя.

## Документы и лицензия

- [Проверка совместимости и ограничения](docs/compatibility.md)
- [Первый плагин для двух плееров](docs/plugin-tutorial.md)
- [Разработка расширений и тем](docs/development.md)
- [Метод независимой реализации и источники](docs/clean-room.md)
- [План следующих клиентов](docs/roadmap.md)

Код AquaTune распространяется по [GNU GPL версии 3](LICENSE), `GPL-3.0-only`. Логотип выбран владельцем проекта. Внешние пакеты, Spotify и Spotifast сохраняют свои лицензии. Исходники Spotify, реализация Spicetify, сторонние расширения и пользовательские профили в исходный архив AquaTune не входят.
