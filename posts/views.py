from django.contrib.auth import login
from django.db.models import Count
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .filters import PostFilter
from .models import Like, Post
from .oauth import GitHubOAuthError, GitHubOAuthService
from .permissions import IsOwnerOrReadOnly
from .serializers import (
    GitHubCallbackRequestSerializer,
    GitHubCallbackResponseSerializer,
    GitHubLoginSerializer,
    LikeSerializer,
    PostSerializer,
)

POST_EXAMPLE = {
    "id": 1,
    "author": "octocat",
    "title": "My first post",
    "content": "This is a post body.",
    "created_at": "2026-04-12T10:00:00+07:00",
    "updated_at": "2026-04-12T10:00:00+07:00",
    "likes_count": 2,
}

LIKE_EXAMPLE = {
    "id": 1,
    "user": "reader",
    "post": 1,
    "created_at": "2026-04-12T10:05:00+07:00",
}


def annotated_posts_queryset():
    return Post.objects.select_related("author").annotate(
        likes_count=Count("likes", distinct=True),
    )


@extend_schema_view(
    list=extend_schema(
        summary="List posts",
        description="Returns all posts with filtering by author/date and sorting by supported fields.",
        parameters=[
            OpenApiParameter(
                name="author",
                type=str,
                location=OpenApiParameter.QUERY,
                description="Filter by author username.",
            ),
            OpenApiParameter(
                name="created_on",
                type=str,
                location=OpenApiParameter.QUERY,
                description="Filter by exact creation date in YYYY-MM-DD format.",
            ),
            OpenApiParameter(
                name="created_after",
                type=str,
                location=OpenApiParameter.QUERY,
                description="Filter by creation date from YYYY-MM-DD.",
            ),
            OpenApiParameter(
                name="created_before",
                type=str,
                location=OpenApiParameter.QUERY,
                description="Filter by creation date until YYYY-MM-DD.",
            ),
            OpenApiParameter(
                name="ordering",
                type=str,
                location=OpenApiParameter.QUERY,
                description=(
                    "Sort by `created_at`, `likes_count`, or `title`. "
                    "Prefix with `-` for descending order."
                ),
            ),
        ],
        examples=[
            OpenApiExample("Posts response", value=[POST_EXAMPLE], response_only=True),
        ],
    ),
    retrieve=extend_schema(
        summary="Retrieve post",
        examples=[
            OpenApiExample("Post response", value=POST_EXAMPLE, response_only=True),
        ],
    ),
    create=extend_schema(
        summary="Create post",
        examples=[
            OpenApiExample(
                "Create post request",
                value={"title": "My first post", "content": "This is a post body."},
                request_only=True,
            ),
            OpenApiExample("Create post response", value=POST_EXAMPLE, response_only=True),
        ],
    ),
    update=extend_schema(summary="Update post"),
    partial_update=extend_schema(summary="Partially update post"),
    destroy=extend_schema(summary="Delete post"),
)
class PostViewSet(viewsets.ModelViewSet):
    serializer_class = PostSerializer
    filterset_class = PostFilter
    ordering_fields = ["created_at", "likes_count", "title"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return annotated_posts_queryset()

    def get_permissions(self):
        if self.action in {"list", "retrieve"}:
            permission_classes = [AllowAny]
        elif self.action in {"create", "like", "unlike"}:
            permission_classes = [IsAuthenticated]
        else:
            permission_classes = [IsAuthenticated, IsOwnerOrReadOnly]
        return [permission() for permission in permission_classes]

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)

    @extend_schema(
        summary="Like a post",
        examples=[
            OpenApiExample(
                "Like response",
                value={"status": "liked", "likes_count": 3},
                response_only=True,
            ),
        ],
    )
    @action(detail=True, methods=["post"])
    def like(self, request, pk=None):
        post = self.get_object()
        _, created = Like.objects.get_or_create(user=request.user, post=post)
        payload = {"status": "liked", "likes_count": post.likes.count()}
        return Response(
            payload,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @extend_schema(
        summary="Remove like from a post",
        examples=[
            OpenApiExample(
                "Unlike response",
                value={"status": "unliked", "likes_count": 2},
                response_only=True,
            ),
        ],
    )
    @action(detail=True, methods=["delete"])
    def unlike(self, request, pk=None):
        post = self.get_object()
        Like.objects.filter(user=request.user, post=post).delete()
        return Response(
            {"status": "unliked", "likes_count": post.likes.count()},
            status=status.HTTP_200_OK,
        )


@extend_schema_view(
    list=extend_schema(
        summary="List likes",
        examples=[OpenApiExample("Likes response", value=[LIKE_EXAMPLE], response_only=True)],
    ),
    retrieve=extend_schema(
        summary="Retrieve like",
        examples=[OpenApiExample("Like response", value=LIKE_EXAMPLE, response_only=True)],
    ),
    create=extend_schema(
        summary="Create like",
        examples=[
            OpenApiExample("Create like request", value={"post": 1}, request_only=True),
            OpenApiExample("Create like response", value=LIKE_EXAMPLE, response_only=True),
        ],
    ),
    destroy=extend_schema(summary="Delete like"),
)
class LikeViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Like.objects.select_related("user", "post", "post__author")
    serializer_class = LikeSerializer

    def get_permissions(self):
        if self.action in {"list", "retrieve"}:
            permission_classes = [AllowAny]
        elif self.action == "create":
            permission_classes = [IsAuthenticated]
        else:
            permission_classes = [IsAuthenticated, IsOwnerOrReadOnly]
        return [permission() for permission in permission_classes]

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class GitHubLoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Start GitHub OAuth login",
        description="Returns the GitHub authorization URL and signed state value.",
        responses={200: GitHubLoginSerializer},
        examples=[
            OpenApiExample(
                "GitHub login response",
                value={
                    "authorization_url": "https://github.com/login/oauth/authorize?...",
                    "state": "signed-state-token",
                },
                response_only=True,
            ),
        ],
    )
    def get(self, request):
        try:
            authorization_url, state = GitHubOAuthService.get_authorization_url()
        except GitHubOAuthError as exc:
            return Response({"detail": str(exc)}, status=exc.status_code)

        return Response(
            {
                "authorization_url": authorization_url,
                "state": state,
            }
        )


class GitHubCallbackView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Complete GitHub OAuth login",
        description="Exchanges GitHub OAuth code for an API token and logs the user in.",
        request=GitHubCallbackRequestSerializer,
        responses={200: GitHubCallbackResponseSerializer},
        examples=[
            OpenApiExample(
                "GitHub callback request",
                value={"code": "oauth-code", "state": "signed-state-token"},
                request_only=True,
            ),
            OpenApiExample(
                "GitHub callback response",
                value={
                    "token": "0123456789abcdef0123456789abcdef01234567",
                    "user": {
                        "id": 1,
                        "username": "octocat",
                        "email": "octocat@example.com",
                    },
                },
                response_only=True,
            ),
        ],
    )
    def post(self, request):
        return self._complete_login(
            request.data.get("code"),
            request.data.get("state"),
            request,
        )

    @extend_schema(
        summary="Complete GitHub OAuth login via redirect callback",
        parameters=[
            OpenApiParameter(
                name="code",
                type=str,
                location=OpenApiParameter.QUERY,
                description="OAuth authorization code returned by GitHub.",
            ),
            OpenApiParameter(
                name="state",
                type=str,
                location=OpenApiParameter.QUERY,
                description="Signed state value returned by the login endpoint.",
            ),
        ],
        responses={200: GitHubCallbackResponseSerializer},
        examples=[
            OpenApiExample(
                "GitHub callback GET response",
                value={
                    "token": "0123456789abcdef0123456789abcdef01234567",
                    "user": {
                        "id": 1,
                        "username": "octocat",
                        "email": "octocat@example.com",
                    },
                },
                response_only=True,
            ),
        ],
    )
    def get(self, request):
        return self._complete_login(
            request.query_params.get("code"),
            request.query_params.get("state"),
            request,
        )

    def _complete_login(self, code, state_value, request):
        try:
            user, token = GitHubOAuthService.complete_login(code, state_value)
        except GitHubOAuthError as exc:
            return Response({"detail": str(exc)}, status=exc.status_code)

        user.backend = "django.contrib.auth.backends.ModelBackend"
        login(request, user)
        return Response(
            {
                "token": token.key,
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                },
            },
            status=status.HTTP_200_OK,
        )
