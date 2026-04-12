from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Like, Post
from .serializers import LikeSerializer, PostSerializer


class ModelAndSerializerTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="author", password="password123")
        self.reader = User.objects.create_user(username="reader", password="password123")
        self.post = Post.objects.create(
            author=self.author,
            title="Test Post",
            content="Test content",
        )

    def test_post_serializer_includes_like_count(self):
        Like.objects.create(user=self.reader, post=self.post)

        serializer = PostSerializer(self.post)

        self.assertEqual(serializer.data["author"], "author")
        self.assertEqual(serializer.data["likes_count"], 1)

    def test_like_serializer_rejects_duplicate_like(self):
        Like.objects.create(user=self.reader, post=self.post)
        request = type("Request", (), {"user": self.reader, "authenticated": True})()

        serializer = LikeSerializer(
            data={"post": self.post.id},
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("post", serializer.errors)

    def test_like_model_is_unique_per_user_and_post(self):
        Like.objects.create(user=self.reader, post=self.post)

        with self.assertRaises(IntegrityError):
            Like.objects.create(user=self.reader, post=self.post)


class PostApiTests(APITestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="author", password="password123")
        self.reader = User.objects.create_user(username="reader", password="password123")
        self.third_user = User.objects.create_user(username="third", password="password123")
        self.post = Post.objects.create(
            author=self.author,
            title="Author post",
            content="Initial content",
        )

    def test_unauthenticated_user_can_list_and_retrieve_posts(self):
        list_response = self.client.get(reverse("post-list"))
        detail_response = self.client.get(reverse("post-detail", args=[self.post.id]))

        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)

    def test_authenticated_user_can_create_post(self):
        self.client.force_authenticate(user=self.reader)

        response = self.client.post(
            reverse("post-list"),
            {"title": "New Post", "content": "New content"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Post.objects.filter(author=self.reader).count(), 1)

    def test_only_author_can_update_and_delete_post(self):
        self.client.force_authenticate(user=self.reader)
        forbidden_update = self.client.patch(
            reverse("post-detail", args=[self.post.id]),
            {"title": "Hacked"},
            format="json",
        )
        forbidden_delete = self.client.delete(reverse("post-detail", args=[self.post.id]))

        self.assertEqual(forbidden_update.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(forbidden_delete.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.author)
        allowed_update = self.client.patch(
            reverse("post-detail", args=[self.post.id]),
            {"title": "Updated by author"},
            format="json",
        )
        allowed_delete = self.client.delete(reverse("post-detail", args=[self.post.id]))

        self.assertEqual(allowed_update.status_code, status.HTTP_200_OK)
        self.assertEqual(allowed_delete.status_code, status.HTTP_204_NO_CONTENT)

    def test_posts_can_be_filtered_by_author_and_creation_date(self):
        other_post = Post.objects.create(
            author=self.reader,
            title="Reader post",
            content="Reader content",
        )
        today = timezone.localdate()

        author_response = self.client.get(reverse("post-list"), {"author": "reader"})
        date_response = self.client.get(reverse("post-list"), {"created_on": today.isoformat()})

        self.assertEqual(author_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(author_response.data), 1)
        self.assertEqual(author_response.data[0]["id"], other_post.id)
        self.assertEqual(date_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(date_response.data), 2)

    def test_posts_can_be_sorted_by_likes_title_and_date(self):
        alpha = Post.objects.create(author=self.author, title="Alpha", content="A")
        beta = Post.objects.create(author=self.author, title="Beta", content="B")
        gamma = Post.objects.create(author=self.author, title="Gamma", content="C")

        now = timezone.now()
        Post.objects.filter(pk=alpha.pk).update(created_at=now - timedelta(days=2))
        Post.objects.filter(pk=beta.pk).update(created_at=now - timedelta(days=1))
        Post.objects.filter(pk=gamma.pk).update(created_at=now)

        Like.objects.create(user=self.reader, post=beta)
        Like.objects.create(user=self.third_user, post=beta)
        Like.objects.create(user=self.reader, post=gamma)

        likes_response = self.client.get(reverse("post-list"), {"ordering": "-likes_count"})
        title_response = self.client.get(reverse("post-list"), {"ordering": "title"})
        date_response = self.client.get(reverse("post-list"), {"ordering": "created_at"})

        self.assertEqual(likes_response.data[0]["title"], "Beta")
        self.assertEqual(title_response.data[0]["title"], "Alpha")
        self.assertEqual(date_response.data[0]["title"], "Alpha")

    def test_authenticated_user_can_like_and_unlike_any_post(self):
        self.client.force_authenticate(user=self.reader)

        like_response = self.client.post(reverse("post-like", args=[self.post.id]))
        unlike_response = self.client.delete(reverse("post-unlike", args=[self.post.id]))

        self.assertEqual(like_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(like_response.data["likes_count"], 1)
        self.assertEqual(unlike_response.status_code, status.HTTP_200_OK)
        self.assertEqual(unlike_response.data["likes_count"], 0)

    def test_unauthenticated_user_cannot_like_post(self):
        response = self.client.post(reverse("post-like", args=[self.post.id]))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class LikeApiTests(APITestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="author", password="password123")
        self.reader = User.objects.create_user(username="reader", password="password123")
        self.post = Post.objects.create(author=self.author, title="Post", content="Content")

    def test_likes_endpoint_supports_create_list_and_owner_delete(self):
        self.client.force_authenticate(user=self.reader)
        create_response = self.client.post(
            reverse("like-list"),
            {"post": self.post.id},
            format="json",
        )

        like_id = create_response.data["id"]
        self.client.force_authenticate(user=self.author)
        forbidden_delete = self.client.delete(reverse("like-detail", args=[like_id]))

        self.client.force_authenticate(user=self.reader)
        allowed_delete = self.client.delete(reverse("like-detail", args=[like_id]))
        list_response = self.client.get(reverse("like-list"))

        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(forbidden_delete.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(allowed_delete.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)

    def test_duplicate_like_returns_validation_error(self):
        Like.objects.create(user=self.reader, post=self.post)
        self.client.force_authenticate(user=self.reader)

        response = self.client.post(
            reverse("like-list"),
            {"post": self.post.id},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("post", response.data)


@override_settings(
    GITHUB_CLIENT_ID="github-client-id",
    GITHUB_CLIENT_SECRET="github-client-secret",
    GITHUB_REDIRECT_URI="http://localhost:8000/api/auth/github/callback/",
)
class OAuthAndDocsTests(APITestCase):
    @patch("posts.views.GitHubOAuthService.get_authorization_url")
    def test_github_login_endpoint_returns_authorization_url(self, mocked_get_url):
        mocked_get_url.return_value = ("https://github.com/login/oauth/authorize?mock=1", "state")

        response = self.client.get(reverse("github-login"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["authorization_url"],
            "https://github.com/login/oauth/authorize?mock=1",
        )
        self.assertEqual(response.data["state"], "state")

    @patch("posts.views.GitHubOAuthService.complete_login")
    def test_github_callback_returns_token_and_user(self, mocked_complete_login):
        user = User.objects.create_user(username="octocat", email="octocat@example.com")
        token = Token.objects.create(user=user)
        mocked_complete_login.return_value = (user, token)

        response = self.client.post(
            reverse("github-callback"),
            {"code": "oauth-code", "state": "signed-state"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["token"], token.key)
        self.assertEqual(response.data["user"]["username"], "octocat")

    def test_schema_endpoint_is_available(self):
        response = self.client.get(reverse("schema"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("/api/posts/", response.content.decode("utf-8"))
