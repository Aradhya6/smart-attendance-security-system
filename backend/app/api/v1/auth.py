"""
Authentication router: login, logout, and current user profile.
"""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.deps import get_current_user, get_db
from backend.app.core.rate_limit import limiter
from backend.app.core.security import create_access_token, hash_password, verify_password
from backend.app.models.password_reset_otp import PasswordResetOTP
from backend.app.models.revoked_token import RevokedToken
from backend.app.models.student import Student
from backend.app.models.user import User
from backend.app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutResponse,
    ResetPasswordRequest,
    SignupRequest,
    TokenResponse,
    UserResponse,
    VerifyOtpRequest,
)
from backend.app.services.audit_service import create_audit_log
from backend.app.services.email_service import EmailDeliveryError, send_password_reset_otp_email

router = APIRouter(prefix="/auth", tags=["auth"])

USERNAME_REGEX = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
OTP_REGEX = re.compile(r"^\d{6}$")
SIGNUP_ROLES = {"ADMIN", "SECURITY"}


def _hash_otp(otp: str, salt: str) -> str:
    settings = get_settings()
    return hmac.new(
        settings.token_secret.encode("utf-8"),
        f"{otp}:{salt}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _normalize_email(raw_email: str) -> str:
    email = (raw_email or "").strip().lower()
    if not email or len(email) > 255 or not EMAIL_REGEX.match(email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid email address.",
        )
    return email


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
async def signup(
    request: Request,
    payload: SignupRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    Create a new user account for ADMIN, SECURITY, or STUDENT and return a JWT token.
    Email is mandatory and unique across all roles.
    STUDENT accounts must link to an already-registered ACTIVE student record via student_id.
    """
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    username = (payload.username or "").strip()
    role = (payload.role or "").strip().upper()
    email = _normalize_email(payload.email)

    if not USERNAME_REGEX.match(username):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username must be 3-64 characters using letters, digits, ., _, or -.",
        )

    if len(payload.password or "") < 8 or len(payload.password or "") > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be between 8 and 128 characters.",
        )

    if role == "STUDENT":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public student registration is disabled. Contact an administrator for your Student Login ID.",
        )

    if role not in SIGNUP_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Role must be ADMIN or SECURITY.",
        )

    if role == "ADMIN" and settings.admin_signup_code:
        provided_code = (payload.admin_invite_code or "").strip()
        if not provided_code or not hmac.compare_digest(provided_code, settings.admin_signup_code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Valid administrator provisioning code is required for Admin registration.",
            )

    existing_username = db.execute(
        select(User).where(User.username == username)
    ).scalar_one_or_none()
    if existing_username is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{username}' is already taken.",
        )

    existing_email = db.execute(
        select(User).where(func.lower(User.email) == email)
    ).scalar_one_or_none()
    if existing_email is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    linked_student_uuid = None
    if role == "STUDENT":
        stu_code = (payload.student_id or "").strip()
        if not stu_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Student ID is required when signing up as STUDENT.",
            )
        student = db.execute(
            select(Student).where(Student.student_id == stu_code)
        ).scalar_one_or_none()
        if student is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Student '{stu_code}' not found. Ask an administrator to register your student profile first.",
            )
        if student.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Student record is inactive and cannot register an account.",
            )
        already_linked = db.execute(
            select(User).where(User.student_id == student.id)
        ).scalar_one_or_none()
        if already_linked is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A user account is already registered for Student ID '{stu_code}'.",
            )
        linked_student_uuid = student.id

    new_user = User(
        username=username,
        email=email,
        password_hash=hash_password(payload.password),
        role=role,
        student_id=linked_student_uuid,
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    token, _jti, expire = create_access_token(
        data={"sub": str(new_user.id), "username": new_user.username, "role": new_user.role}
    )

    create_audit_log(
        db=db,
        action="USER_SIGNUP",
        entity_type="USER",
        actor_user_id=new_user.id,
        entity_id=str(new_user.id),
        ip=client_ip,
        details={"role": role, "student_id": str(linked_student_uuid) if linked_student_uuid else None},
    )

    expires_in_seconds = int((expire - datetime.now(timezone.utc)).total_seconds())
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in_seconds,
        must_change_password=bool(new_user.must_change_password),
    )


@router.post("/login", response_model=TokenResponse)
@limiter.limit("5/minute")
async def login(
    request: Request,
    credentials: LoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    Authenticate user with username and password.
    Enforces Argon2id verification, equalized timing on non-existent users,
    login rate-limiting, and security audit logging.
    """
    client_ip = request.client.host if request.client else "unknown"
    identifier = (credentials.username or "").strip()

    # Query user by username first, then fall back to Student.student_id (e.g., UUID26001)
    user = db.execute(
        select(User).where(User.username == identifier)
    ).scalar_one_or_none()
    if user is None and identifier:
        user = db.execute(
            select(User)
            .join(Student, User.student_id == Student.id)
            .where(func.upper(Student.student_id) == identifier.upper())
        ).scalar_one_or_none()

    # Verify password (timing equalized via dummy hash if user is None)
    password_valid = verify_password(
        credentials.password,
        user.password_hash if user else None,
    )

    if not user or not password_valid:
        # Audit log failed attempt without recording password
        create_audit_log(
            db=db,
            action="LOGIN_FAILED",
            entity_type="USER",
            actor_user_id=user.id if user else None,
            entity_id=credentials.username,
            ip=client_ip,
            details={"reason": "Invalid credentials", "attempted_username": credentials.username},
        )
        # Uniform 401 error message regardless of whether username or password was wrong
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        create_audit_log(
            db=db,
            action="LOGIN_BLOCKED",
            entity_type="USER",
            actor_user_id=user.id,
            entity_id=str(user.id),
            ip=client_ip,
            details={"reason": "Account is deactivated"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is deactivated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Issue access token
    token, jti, expire = create_access_token(
        data={"sub": str(user.id), "username": user.username, "role": user.role}
    )

    # Update last login timestamp
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    # Audit log success
    create_audit_log(
        db=db,
        action="LOGIN_SUCCESS",
        entity_type="USER",
        actor_user_id=user.id,
        entity_id=str(user.id),
        ip=client_ip,
    )

    expires_in_seconds = int((expire - datetime.now(timezone.utc)).total_seconds())
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in_seconds,
        must_change_password=bool(user.must_change_password),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """
    Log out the current user by placing the JWT jti into the revoked_tokens deny-list.
    """
    client_ip = request.client.host if request.client else "unknown"
    jti = getattr(current_user, "_current_jti", None)
    exp_timestamp = getattr(current_user, "_current_exp", None)

    if jti and exp_timestamp:
        expires_at = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
        revoked_token = RevokedToken(
            jti=jti,
            user_id=current_user.id,
            expires_at=expires_at,
        )
        db.add(revoked_token)
        db.commit()

    create_audit_log(
        db=db,
        action="LOGOUT",
        entity_type="USER",
        actor_user_id=current_user.id,
        entity_id=str(current_user.id),
        ip=client_ip,
    )
    return LogoutResponse(message="Successfully logged out")


@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: User = Depends(get_current_user),
) -> UserResponse:
    """Return the profile of the currently authenticated user."""
    return UserResponse.model_validate(current_user)


@router.post("/change-password")
async def change_password(
    request: Request,
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Change the authenticated user's password and clear must_change_password."""
    if not verify_password(payload.current_password or "", current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    new_password = payload.new_password or ""
    if len(new_password) < 8 or len(new_password) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be between 8 and 128 characters.",
        )

    if new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from your current password.",
        )

    current_user.password_hash = hash_password(new_password)
    current_user.must_change_password = False
    db.commit()

    client_ip = request.client.host if request.client else "unknown"
    create_audit_log(
        db=db,
        action="PASSWORD_CHANGE",
        entity_type="USER",
        actor_user_id=current_user.id,
        entity_id=str(current_user.id),
        ip=client_ip,
    )

    return {
        "message": "Password changed successfully.",
        "must_change_password": False,
    }


@router.post("/forgot-password")
@limiter.limit("5/minute")
async def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> dict:
    """
    Generate a 6-digit HMAC-hashed OTP (5-minute expiry, 60s resend cooldown)
    and send it via SMTP to the user's registered email address.
    """
    settings = get_settings()
    email = _normalize_email(payload.email)
    now = datetime.now(timezone.utc)

    latest_for_email = db.execute(
        select(PasswordResetOTP)
        .where(func.lower(PasswordResetOTP.email) == email)
        .order_by(PasswordResetOTP.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest_for_email is not None and latest_for_email.used_at is None:
        created_at = latest_for_email.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        elapsed = (now - created_at).total_seconds()
        if elapsed < settings.otp_resend_cooldown_seconds:
            wait_sec = max(1, int(settings.otp_resend_cooldown_seconds - elapsed))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait_sec}s before requesting another verification code.",
            )

    user = db.execute(
        select(User).where(func.lower(User.email) == email)
    ).scalar_one_or_none()

    if user is not None and user.is_active:
        # Invalidate any previously issued unused OTPs for this user
        prior_otps = db.execute(
            select(PasswordResetOTP).where(
                PasswordResetOTP.user_id == user.id,
                PasswordResetOTP.used_at.is_(None),
            )
        ).scalars().all()
        for p in prior_otps:
            p.used_at = now

        otp_code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(16)
        otp_record = PasswordResetOTP(
            user_id=user.id,
            email=email,
            otp_hash=_hash_otp(otp_code, salt),
            otp_salt=salt,
            expires_at=now + timedelta(seconds=settings.otp_expiry_seconds),
        )
        db.add(otp_record)
        db.flush()

        try:
            send_password_reset_otp_email(
                to_email=email,
                otp=otp_code,
                username=user.username,
            )
        except EmailDeliveryError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            )

        db.commit()
        client_ip = request.client.host if request.client else "unknown"
        create_audit_log(
            db=db,
            action="PASSWORD_RESET_OTP_SENT",
            entity_type="USER",
            actor_user_id=user.id,
            entity_id=str(user.id),
            ip=client_ip,
        )

    return {
        "message": "If an account with that email exists, a 6-digit verification code has been sent.",
        "cooldown_seconds": settings.otp_resend_cooldown_seconds,
        "expires_in_seconds": settings.otp_expiry_seconds,
    }


@router.post("/verify-reset-otp")
@limiter.limit("10/minute")
async def verify_reset_otp(
    request: Request,
    payload: VerifyOtpRequest,
    db: Session = Depends(get_db),
) -> dict:
    """
    Verify a 6-digit password reset OTP and return a single-use reset token.
    Enforces expiration (5 min) and max incorrect attempts.
    """
    settings = get_settings()
    email = _normalize_email(payload.email)
    otp = (payload.otp or "").strip()

    if not OTP_REGEX.match(otp):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification code must be a 6-digit number.",
        )

    now = datetime.now(timezone.utc)
    record = db.execute(
        select(PasswordResetOTP)
        .where(
            func.lower(PasswordResetOTP.email) == email,
            PasswordResetOTP.used_at.is_(None),
        )
        .order_by(PasswordResetOTP.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code.",
        )

    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < now:
        record.used_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification code has expired. Please request a new one.",
        )

    if record.attempts >= settings.otp_max_attempts:
        record.used_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum verification attempts exceeded. Please request a new code.",
        )

    expected_hash = _hash_otp(otp, record.otp_salt)
    if not hmac.compare_digest(expected_hash, record.otp_hash):
        record.attempts += 1
        remaining = max(0, settings.otp_max_attempts - record.attempts)
        if remaining == 0:
            record.used_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid verification code. {remaining} attempt(s) remaining.",
        )

    reset_token = secrets.token_urlsafe(32)
    record.reset_token_hash = hashlib.sha256(reset_token.encode("utf-8")).hexdigest()
    record.verified_at = now
    db.commit()

    return {
        "verified": True,
        "reset_token": reset_token,
        "message": "Verification code confirmed. You may now set a new password.",
    }


@router.post("/reset-password")
@limiter.limit("5/minute")
async def reset_password(
    request: Request,
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
) -> dict:
    """
    Complete password reset using a verified single-use reset_token.
    """
    email = _normalize_email(payload.email)
    reset_token = (payload.reset_token or "").strip()
    new_password = payload.new_password or ""

    if len(new_password) < 8 or len(new_password) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be between 8 and 128 characters.",
        )

    if not reset_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset token is required.",
        )

    now = datetime.now(timezone.utc)
    record = db.execute(
        select(PasswordResetOTP)
        .where(
            func.lower(PasswordResetOTP.email) == email,
            PasswordResetOTP.used_at.is_(None),
            PasswordResetOTP.verified_at.is_not(None),
        )
        .order_by(PasswordResetOTP.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    if record is None or not record.reset_token_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset session.",
        )

    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < now:
        record.used_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset session expired. Please request a new code.",
        )

    provided_hash = hashlib.sha256(reset_token.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(provided_hash, record.reset_token_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid password reset token.",
        )

    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User account is unavailable.",
        )

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    record.used_at = now
    db.commit()

    client_ip = request.client.host if request.client else "unknown"
    create_audit_log(
        db=db,
        action="PASSWORD_RESET_SUCCESS",
        entity_type="USER",
        actor_user_id=user.id,
        entity_id=str(user.id),
        ip=client_ip,
    )

    return {"message": "Password reset successfully. You can now sign in with your new password."}
