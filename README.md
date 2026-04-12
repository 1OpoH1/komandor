# Komandor Blog API

REST API для блог-платформы на Django REST Framework. Проект реализует OAuth-авторизацию через GitHub, CRUD для постов, лайки, фильтрацию, сортировку и Swagger/OpenAPI документацию.

## Возможности

- OAuth-авторизация через GitHub с выдачей DRF token
- создание, редактирование, удаление и просмотр постов
- лайки постов через отдельный endpoint и через actions у поста
- фильтрация постов по автору и дате создания
- сортировка постов по дате создания, количеству лайков и названию
- permissions:
  - неавторизованный пользователь может читать посты
  - авторизованный пользователь может создавать посты и лайки
  - редактирование и удаление доступны только владельцу объекта
- Django Admin для всех моделей
- Swagger/OpenAPI по адресу `/api/docs/`

## Технологии

- Python 3.11+
- Django 6
- Django REST Framework
- PostgreSQL
- django-filter
- drf-spectacular
- psycopg2-binary
- Docker / docker-compose

## Структура API

- `GET /api/posts/` - список постов
- `POST /api/posts/` - создать пост
- `GET /api/posts/{id}/` - получить пост
- `PATCH /api/posts/{id}/` - изменить свой пост
- `DELETE /api/posts/{id}/` - удалить свой пост
- `POST /api/posts/{id}/like/` - поставить лайк
- `DELETE /api/posts/{id}/unlike/` - убрать лайк
- `GET /api/likes/` - список лайков
- `POST /api/likes/` - поставить лайк отдельным endpoint
- `DELETE /api/likes/{id}/` - удалить свой лайк
- `GET /api/auth/github/login/` - получить GitHub OAuth URL и state
- `GET|POST /api/auth/github/callback/` - завершить OAuth и получить API token

## Фильтрация и сортировка

Параметры `GET /api/posts/`:

- `author` - username автора
- `created_on` - точная дата создания в формате `YYYY-MM-DD`
- `created_after` - дата создания от
- `created_before` - дата создания до
- `ordering` - `created_at`, `likes_count`, `title`

Для обратной сортировки используйте префикс `-`, например `?ordering=-likes_count`.

## Установка и запуск локально

1. Создайте и активируйте виртуальное окружение.
2. Установите зависимости:

```bash
pip install -r requirements.txt
```

3. Скопируйте `.env.example` в `.env` и заполните значения.
4. Создайте базу PostgreSQL `komandor`.
5. Примените миграции:

```bash
python manage.py migrate
```

6. Запустите сервер:

```bash
python manage.py runserver
```

## Запуск через Docker

```bash
docker compose up --build
```

Приложение будет доступно на [http://localhost:8000/api/docs/](http://localhost:8000/api/docs/).

## Переменные окружения

Пример:

```env
SECRET_KEY=change-me
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/komandor
GITHUB_CLIENT_ID=your-github-client-id
GITHUB_CLIENT_SECRET=your-github-client-secret
GITHUB_REDIRECT_URI=http://localhost:8000/api/auth/github/callback/
```

## OAuth flow

1. Вызвать `GET /api/auth/github/login/`.
2. Перейти по `authorization_url`.
3. После редиректа GitHub отправить `code` и `state` на `GET` или `POST /api/auth/github/callback/`.
4. Получить `token` и использовать его в заголовке:

```http
Authorization: Token <your-token>
```

## Swagger

- Swagger UI: [http://localhost:8000/api/docs/](http://localhost:8000/api/docs/)
- OpenAPI schema: [http://localhost:8000/api/schema/](http://localhost:8000/api/schema/)

## Тесты

Быстрый локальный прогон можно сделать на SQLite:

```bash
DATABASE_URL=sqlite:///test_db.sqlite3 python manage.py test posts
```
