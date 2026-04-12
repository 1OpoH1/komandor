import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from rest_framework.authtoken.models import Token


class GitHubOAuthError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class GitHubOAuthService:
    AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
    TOKEN_URL = "https://github.com/login/oauth/access_token"
    USER_URL = "https://api.github.com/user"
    EMAILS_URL = "https://api.github.com/user/emails"
    STATE_SALT = "github-oauth"
    STATE_MAX_AGE = 600
    USER_AGENT = "komandor-blog-api"

    @classmethod
    def get_authorization_url(cls) -> tuple[str, str]:
        cls._ensure_configured()
        state = signing.dumps({"provider": "github"}, salt=cls.STATE_SALT)
        query = urlencode(
            {
                "client_id": settings.GITHUB_CLIENT_ID,
                "redirect_uri": settings.GITHUB_REDIRECT_URI,
                "scope": "read:user user:email",
                "state": state,
                "allow_signup": "true",
            }
        )
        return f"{cls.AUTHORIZE_URL}?{query}", state

    @classmethod
    def complete_login(cls, code: str, state: str):
        cls._ensure_configured()
        if not code:
            raise GitHubOAuthError("Missing OAuth code.")
        if not state:
            raise GitHubOAuthError("Missing OAuth state.")

        cls._validate_state(state)
        access_token = cls._exchange_code_for_token(code)
        profile = cls._fetch_profile(access_token)
        user = cls._get_or_create_user(profile)
        token, _ = Token.objects.get_or_create(user=user)
        return user, token

    @classmethod
    def _ensure_configured(cls) -> None:
        missing = [
            key
            for key, value in {
                "GITHUB_CLIENT_ID": settings.GITHUB_CLIENT_ID,
                "GITHUB_CLIENT_SECRET": settings.GITHUB_CLIENT_SECRET,
                "GITHUB_REDIRECT_URI": settings.GITHUB_REDIRECT_URI,
            }.items()
            if not value
        ]
        if missing:
            raise GitHubOAuthError(
                "GitHub OAuth is not configured. Set: " + ", ".join(missing),
                status_code=503,
            )

    @classmethod
    def _validate_state(cls, state: str) -> None:
        try:
            payload = signing.loads(
                state,
                salt=cls.STATE_SALT,
                max_age=cls.STATE_MAX_AGE,
            )
        except signing.BadSignature as exc:
            raise GitHubOAuthError("Invalid or expired OAuth state.") from exc

        if payload.get("provider") != "github":
            raise GitHubOAuthError("Invalid OAuth provider state.")

    @classmethod
    def _exchange_code_for_token(cls, code: str) -> str:
        payload = urlencode(
            {
                "client_id": settings.GITHUB_CLIENT_ID,
                "client_secret": settings.GITHUB_CLIENT_SECRET,
                "code": code,
                "redirect_uri": settings.GITHUB_REDIRECT_URI,
            }
        ).encode("utf-8")
        data = cls._request_json(
            cls.TOKEN_URL,
            data=payload,
            headers={"Accept": "application/json"},
        )
        access_token = data.get("access_token")
        if not access_token:
            raise GitHubOAuthError("GitHub did not return an access token.", 502)
        return access_token

    @classmethod
    def _fetch_profile(cls, access_token: str) -> dict:
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {access_token}",
        }
        profile = cls._request_json(cls.USER_URL, headers=headers)
        emails = cls._request_json(cls.EMAILS_URL, headers=headers)

        username = profile.get("login")
        if not username:
            raise GitHubOAuthError("GitHub profile response is missing login.", 502)

        email = profile.get("email") or cls._pick_primary_email(emails)
        return {
            "username": username,
            "email": email or "",
            "name": profile.get("name") or "",
        }

    @classmethod
    def _request_json(cls, url: str, data: bytes | None = None, headers=None):
        request_headers = {
            "User-Agent": cls.USER_AGENT,
            "Accept": "application/json",
        }
        if headers:
            request_headers.update(headers)

        request = Request(url, data=data, headers=request_headers)
        try:
            with urlopen(request, timeout=10) as response:
                charset = response.headers.get_content_charset("utf-8")
                body = response.read().decode(charset)
        except HTTPError as exc:
            message = exc.read().decode("utf-8", "ignore") or exc.reason
            raise GitHubOAuthError(
                f"GitHub OAuth request failed: {message}",
                status_code=502,
            ) from exc
        except URLError as exc:
            raise GitHubOAuthError(
                "GitHub OAuth service is unavailable.",
                status_code=503,
            ) from exc

        return json.loads(body)

    @staticmethod
    def _pick_primary_email(emails: list[dict]) -> str:
        for email_data in emails:
            if email_data.get("primary") and email_data.get("verified"):
                return email_data.get("email", "")
        for email_data in emails:
            if email_data.get("verified"):
                return email_data.get("email", "")
        return ""

    @classmethod
    def _get_or_create_user(cls, profile: dict):
        User = get_user_model()
        email = profile.get("email", "")
        username = cls._normalize_username(profile.get("username", ""))

        user = None
        if email:
            user = User.objects.filter(email__iexact=email).first()
        if user is None:
            user = User.objects.filter(username=username).first()

        if user is None:
            user = User(
                username=cls._make_unique_username(username),
                email=email,
            )
            user.set_unusable_password()

        if email and user.email != email:
            user.email = email

        full_name = profile.get("name", "").strip()
        if full_name and not user.first_name and not user.last_name:
            first_name, _, last_name = full_name.partition(" ")
            user.first_name = first_name
            user.last_name = last_name

        user.save()
        return user

    @staticmethod
    def _normalize_username(raw_username: str) -> str:
        cleaned = re.sub(r"[^A-Za-z0-9.@+_-]", "", raw_username or "")
        return (cleaned or "github-user")[:150]

    @classmethod
    def _make_unique_username(cls, base_username: str) -> str:
        User = get_user_model()
        username = base_username or "github-user"
        if not User.objects.filter(username=username).exists():
            return username

        suffix = 1
        while True:
            candidate = f"{username[:145]}-{suffix}"
            if not User.objects.filter(username=candidate).exists():
                return candidate
            suffix += 1
