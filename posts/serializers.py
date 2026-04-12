from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from .models import Like, Post

class PostSerializer(serializers.ModelSerializer):
    author = serializers.ReadOnlyField(source="author.username")
    likes_count = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            "id",
            "author",
            "title",
            "content",
            "created_at",
            "updated_at",
            "likes_count",
        ]

    @extend_schema_field(int)
    def get_likes_count(self, obj) -> int:
        return getattr(obj, "likes_count", obj.likes.count())


class LikeSerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source="user.username")

    class Meta:
        model = Like
        fields = ["id", "user", "post", "created_at"]
        read_only_fields = ["user"]

    def validate(self, attrs):
        request = self.context.get("request")
        post = attrs["post"]
        if (
            self.instance is None
            and request is not None
            and request.user.is_authenticated
            and Like.objects.filter(user=request.user, post=post).exists()
        ):
            raise serializers.ValidationError(
                {"post": "You have already liked this post."}
            )
        return attrs


class GitHubLoginSerializer(serializers.Serializer):
    authorization_url = serializers.URLField()
    state = serializers.CharField()


class GitHubCallbackRequestSerializer(serializers.Serializer):
    code = serializers.CharField()
    state = serializers.CharField()


class GitHubUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    email = serializers.EmailField(allow_blank=True)


class GitHubCallbackResponseSerializer(serializers.Serializer):
    token = serializers.CharField()
    user = GitHubUserSerializer()
