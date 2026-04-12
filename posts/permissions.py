from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsOwnerOrReadOnly(BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True

        for owner_field in ("author", "user"):
            if hasattr(obj, owner_field):
                return getattr(obj, owner_field) == request.user

        return False


class IsAuthorOrReadOnly(IsOwnerOrReadOnly):
    pass
