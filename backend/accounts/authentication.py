import uuid
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from django.utils.translation import gettext_lazy as _
from .models import UserActivityLog

class SingleSessionTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        # Authenticate user first
        data = super().validate(attrs)
        
        # After successful authentication, rotate the jwt_version
        # This invalidates all previous tokens for this user
        self.user.jwt_version = uuid.uuid4()
        self.user.save()

        # Log login activity
        try:
            request = self.context.get('request')
            ip = request.META.get('REMOTE_ADDR') if request else None
            UserActivityLog.objects.create(
                user=self.user,
                action='Login',
                details='User logged in successfully',
                ip_address=ip
            )
        except Exception as e:
            # Don't fail login if logging fails
            print(f"Failed to log login activity: {e}")
        
        # Add the new jwt_version to the token payload
        # Note: The refresh token created by super().validate() might not have the new claim yet
        # if we don't override get_token properly.
        # However, `validate` returns the tokens. SimpleJWT creates tokens in `validate`.
        # Wait, `super().validate(attrs)` calls `cls.get_token(self.user)`.
        # So we should save the user BEFORE calling super if we want the token to have the new version?
        # No, `authenticate` happens inside `super().validate`. We can't save before auth.
        
        # So we must refresh the token returned by super().validate, or just manually add the claim?
        # Actually, let's override `get_token` as well.
        
        # But `get_token` is a class method. It receives `user`.
        # If we update user in `validate` (which is an instance method called after auth),
        # we need to make sure the token generation uses the *new* version.
        
        # Strategy:
        # 1. Authenticate (check password) - done by super().validate, but that generates tokens too.
        # 2. Update user.
        # 3. Regenerate tokens?
        
        # Let's look at SimpleJWT source logic conceptually.
        # validate() -> authenticate() -> get_token(user) -> return {access, refresh}
        
        # If we call super().validate(), we get tokens with the OLD jwt_version (or whatever was in DB).
        # Then we update the DB. The tokens returned to user are now "invalid" by our logic?
        # Yes, if our authentication class checks DB.
        
        # So we MUST update the user BEFORE generating the final tokens.
        
        # Implementation:
        # We can't easily inject logic between authenticate and get_token in `validate` without copying code.
        # But we can update the user, then *re-generate* the tokens.
        
        refresh = self.get_token(self.user)
        data['refresh'] = str(refresh)
        data['access'] = str(refresh.access_token)
        
        # Add password change requirement flag
        data['must_change_password'] = self.user.must_change_password
        
        return data

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['jwt_version'] = str(user.jwt_version)
        return token


class SingleSessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        
        # Check if the token's version matches the user's current version
        token_version = validated_token.get('jwt_version')
        
        # If token has no version (legacy tokens), strictly fail or allow?
        # For security/strict single session, we should fail if mismatch or missing.
        if not token_version or token_version != str(user.jwt_version):
             raise AuthenticationFailed({
                 'detail': _('User is logged in on another device.'),
                 'code': 'token_not_valid_single_session'
             })
             
        return user
