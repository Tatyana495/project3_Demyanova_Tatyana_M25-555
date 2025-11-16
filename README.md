# ValutaTrade Hub

Учебный консольный сервис для регистрации пользователей, ведения портфеля валют и работы с курсами.  
Проект разбит на два сервиса:

- **Core Service** — пользователи, портфели, операции `buy/sell`, чтение курсов из локального кэша.
- **Parser Service** — отдельный модуль, который ходит во внешние API (CoinGecko, ExchangeRate-API), приводит данные к единому формату и обновляет локальные файлы `data/rates.json` и `data/exchange_rates.json`.

Проект оформлен как пакет с CLI-утилитой `valutatrade` / `project`.

---

## Возможности

### Core Service

- Регистрация и вход пользователей (`register`, `login`).
- Хранение пользователей в `data/users.json`:
  - соль + SHA-256 для пароля,
  - дата регистрации в ISO-формате.
- Модель портфеля (`Portfolio`):
  - несколько кошельков (`Wallet`) по валютам,
  - валидации балансов, защита от ухода в минус,
  - операции `buy` / `sell` с учётом курса к базовой валюте.
- Работа с курсами:
  - чтение из локального кэша `data/rates.json`,
  - поддержка прямой пары, обратной пары и пересчёта через базовую валюту (обычно `USD`).

### Parser Service

- Обращение к:
  - **CoinGecko** — криптовалюты (BTC, ETH, SOL),
  - **ExchangeRate-API** — фиатные валюты (EUR, GBP, RUB и т.д.).
- Приведение ответов к единому виду:
  - история измерений в `data/exchange_rates.json`,
  - актуальный срез в `data/rates.json`.
- Атомарная запись файлов (через временный файл + `os.replace`).
- Учёт `updated_at`, `last_refresh` и TTL (из `SettingsLoader`).

### Логирование и исключения

- Центральная настройка логов в `logging_config.py`:
  - формат: `%(asctime)s [%(levelname)s] %(name)s: %(message)s`,
  - вывод в консоль и файл `logs/valutatrade.log`,
  - ротация логов через `RotatingFileHandler`.
- Декоратор `@log_action`:
  - логирует доменные операции `REGISTER`, `LOGIN`, `BUY`, `SELL`, `GET_RATE`,
  - фиксирует результат (`OK` / `ERROR`), тип ошибки и сообщение,
  - не глотает исключения — пробрасывает их дальше.
- Доменные исключения: `InsufficientFundsError`, `CurrencyNotFoundError`, `ApiRequestError` и др.

---

## Установка и запуск

### 1. Клонировать репозиторий

```bash
git clone git@github.com:USERNAME/project3_Demyanova_Tatyana_M25-555.git
cd project3_Demyanova_Tatyana_M25-555
```

### 2. Установить зависимости (Poetry)

```bash
poetry install
```

Либо через `make`:

```bash
make install
```

### 3. Активировать окружение и настроить логирование

CLI-скрипт уже настроен в `pyproject.toml`:

```toml
[tool.poetry.scripts]
project = "valutatrade_hub.cli.interface:main"
valutatrade = "valutatrade_hub.cli.interface:main"
```

Запуск:

```bash
poetry run project --help
# или
poetry run valutatrade --help
```

При запуске через `python main.py` дополнительно вызывается `setup_logging()`.

---

## Основные команды CLI

Ниже приведён краткий обзор команд CLI (модуль `valutatrade_hub/cli/interface.py`).

### Регистрация

```bash
poetry run project register --username alice --password secret
```

- При успехе создаётся пользователь и пустой портфель.
- При попытке зарегистрировать существующее имя — понятное сообщение об ошибке.

### Вход

```bash
poetry run project login --username alice --password secret
```

- При успехе создаётся сессия (`data/session.json` через `DatabaseManager`).
- При неверном логине/пароле выдаётся ясное сообщение.

### Список поддерживаемых валют

```bash
poetry run project list-currencies
```

- Использует реестр из `core/currencies.py`.
- Показывает фиатные и криптовалюты с пометками `[FIAT]` / `[CRYPTO]`.

### Портфель

```bash
poetry run project show-portfolio --base USD
```

- Показывает кошельки пользователя и их оценочную стоимость в базовой валюте.
- Для каждой валюты запрашивает курс через `usecases.get_rate`.
- При ошибках курсов (нет пары, устаревший кэш, проблемы API) — дружелюбные сообщения.

### Покупка / продажа

```bash
# покупка
poetry run project buy --currency EUR --amount 10

# продажа
poetry run project sell --currency EUR --amount 5
```

- Валидация:
  - `amount > 0`,
  - код валюты через `get_currency()` (в противном случае `CurrencyNotFoundError`),
  - считывание курса из кэша (при устаревшем кэше — попытка обновить / ошибка `ApiRequestError`),
  - при нехватке средств — `InsufficientFundsError` с понятным текстом.
- CLI перехватывает доменные исключения и печатает советы: пополнить баланс, проверить код валюты и т.п.

### Получение курса

```bash
poetry run project get-rate --from EUR --to USD
```

- Источник данных — `data/rates.json`.
- Поддерживаемые варианты:
  - прямая пара (EUR_USD),
  - обратная пара (USD_EUR) через `1 / rate`,
  - пересчёт через базовую валюту (например, EUR→RUB через USD).
- При неподдерживаемой валюте: подсказка использовать `list-currencies`.

---

## Parser Service

Parser Service находится в `valutatrade_hub/parser_service` и состоит из нескольких модулей:

- `config.py` — конфигурация:
  - API-ключ ExchangeRate-API из переменной окружения `EXCHANGE_RATE_API_KEY`,
  - URL-адреса для CoinGecko и ExchangeRate-API,
  - словарь соответствий `CRYPTO_ID_MAP`,
  - базовая валюта (`DEFAULT_FIAT_BASE = "USD"`).
- `api_clients.py`:
  - `BaseApiClient` — абстрактный базовый класс `fetch_rates()`,
  - `ExchangeRateApiClient` — чтение фиатных курсов, обработка варианта с `conversion_rates`,
  - `CoinGeckoClient` — чтение крипто-курсов по `CRYPTO_ID_MAP`,
  - обёртки над `requests` с перехватом сетевых/HTTP/JSON ошибок и выбросом `ApiRequestError`.
- `storage.py`:
  - атомарная запись `exchange_rates.json` и `rates.json`,
  - безопасное чтение с защитой от повреждённого JSON.
- `updater.py`:
  - `RatesUpdater` — координация опроса всех клиентов,
  - формирование записей истории для `exchange_rates.json`,
  - формирование снимка для `rates.json` с учётом `updated_at` и `last_refresh`,
  - логирование шагов и отказоустойчивость: падение одного клиента не ломает обновление в целом.
- `scheduler.py` — простой планировщик периодического обновления (опционально).

### Команда `update-rates`

```bash
poetry run project update-rates
```

- Инициирует опрос внешних API.
- По завершении пишет в консоль краткую сводку:

```text
Update successful.
Fiat rates: 165, crypto rates: 3, total pairs in cache: 167.
Last refresh: 2025-11-16T13:16:21Z
```

При ошибках одного из источников лог остаётся подробным, а вывод в консоль информирует о частичном успехе.

### Команда `show-rates`

```bash
# все пары
poetry run project show-rates

# только для одной валюты
poetry run project show-rates --currency EUR

# топ-N криптовалют по стоимости
poetry run project show-rates --top 3
```

- Читает `data/rates.json`.
- Поддерживает фильтр по валюте (`--currency`) и рейтинг (`--top`).
- При пустом/отсутствующем кэше подсказывает вызвать `update-rates`.

---

## Логирование

Логи пишутся в файл `logs/valutatrade.log`. Примеры записей:

```text
2025-11-16 16:16:21 [INFO] parser_service.updater: Starting rates update
2025-11-16 16:16:21 [INFO] parser_service.updater: Fiat rates fetched successfully: 165 symbols
2025-11-16 16:16:21 [INFO] parser_service.updater: Updated rates cache (rates.json): 167 pairs, last_refresh=2025-11-16T13:16:21Z
2025-11-16 17:25:50 [INFO] actions: BUY user_id=1 currency='EUR' amount=10.0000 base='USD' result='ERROR' error_type='InsufficientFundsError' error_message='Недостаточно средств: доступно 0.0000 USD, требуется 8.6050 USD' timestamp='2025-11-16T14:25:50'
```

Это помогает отлаживать как Core Service, так и Parser Service.

---

## Структура проекта

```text
project3_demyanova/
│
├── data/
│   ├── users.json
│   ├── portfolios.json
│   ├── rates.json
│   └── exchange_rates.json
│
├── valutatrade_hub/
│   ├── __init__.py
│   ├── logging_config.py
│   ├── decorators.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── currencies.py
│   │   ├── exceptions.py
│   │   ├── models.py
│   │   ├── usecases.py
│   │   └── utils.py
│   ├── infra/
│   │   ├── __init__.py
│   │   ├── settings.py
│   │   └── database.py
│   ├── parser_service/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── api_clients.py
│   │   ├── updater.py
│   │   ├── storage.py
│   │   └── scheduler.py
│   └── cli/
│       ├── __init__.py
│       └── interface.py
│
├── main.py
├── Makefile
├── pyproject.toml
├── README.md
└── .gitignore
```

---

## Линтинг и разработка

Для проверки стиля кода используется `ruff`:

```bash
make lint
```

## Демо (asciinema / GIF)

https://asciinema.org/a/eUWfkq4VKrCYMv2Z3KM0oX2yg
---

## Дополнительно

Проект создан как учебный и не претендует на продакшн-качество в части безопасности и производительности.  
Основные цели:

- отработка архитектуры (слои core/infra/parser_service/cli),
- практика работы с файлами и JSON,
- практика логирования, обработки ошибок и конфигурации,
- написание CLI-интерфейса и интеграция с внешними API.
