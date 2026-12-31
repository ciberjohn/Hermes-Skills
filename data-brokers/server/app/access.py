"""Cloudflare Access: the signed header is checked here, not trusted because it arrived."""
import jwt


class Denied(Exception):
    pass


class Verifier:
    def __init__(self, cfg, key_for=None):
        self.cfg, self._key_for, self._jwks = cfg, key_for, None

    def key(self, token: str):
        if self._key_for:
            return self._key_for(token)
        if self._jwks is None:
            self._jwks = jwt.PyJWKClient(self.cfg.issuer + "/cdn-cgi/access/certs", cache_keys=True, lifespan=3600, timeout=10)
        return self._jwks.get_signing_key_from_jwt(token).key

    def email(self, token: str) -> str:
        if not self.cfg.access_ready:
            raise Denied("Access is not configured")
        if not token:
            raise Denied("no Access token")
        try:
            claims = jwt.decode(token, self.key(token), algorithms=["RS256"], audience=self.cfg.aud, issuer=self.cfg.issuer,
                                options={"require": ["exp", "iat", "aud", "iss"]}, leeway=30)
        except Exception as problem:  # bad signature, wrong aud/iss, expired, keys unreachable: all closed
            raise Denied(type(problem).__name__) from None
        email = str(claims.get("email", "")).strip().lower()
        if email != self.cfg.allowed_email:
            raise Denied("email is not allowed")
        return email
