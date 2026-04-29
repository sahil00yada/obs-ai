from fastapi import HTTPException, status
from app.models.org import User, UserRole


def require_role(*roles: UserRole):
    """Returns a dependency that checks the current user has one of the given roles."""
    def checker(current_user: User) -> User:
        if current_user.is_super_admin:
            return current_user
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of: {[r.value for r in roles]}",
            )
        return current_user
    return checker


def require_admin(current_user: User) -> User:
    return require_role(UserRole.OWNER, UserRole.ADMIN)(current_user)


def require_owner(current_user: User) -> User:
    return require_role(UserRole.OWNER)(current_user)
