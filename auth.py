from fastapi import Request, HTTPException, status
from database import get_supabase


async def get_current_user(request: Request) -> dict:
    """
    Validate Supabase access token from Authorization header.
    Returns user dict if valid, raises 401 otherwise.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authorization header"
        )

    token = auth_header.split(" ", 1)[1]
    sb = get_supabase()

    try:
        result = sb.auth.get_user(token)
        if result.user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token"
            )
        return {
            "id": str(result.user.id),
            "email": result.user.email
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token verification failed: {str(e)}"
        )