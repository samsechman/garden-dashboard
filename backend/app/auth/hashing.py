import bcrypt

# Generated once at startup. Used by dummy_verify() to normalize response
# time when a username doesn't exist, preventing timing-based enumeration.
_DUMMY_HASH: str = bcrypt.hashpw(b"__dummy__", bcrypt.gensalt()).decode("utf-8")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def dummy_verify(plain: str) -> None:
    """Run a bcrypt comparison against a dummy hash to normalize timing.

    Call this on the unknown-username path so that both the found and
    not-found branches spend ~equal time in bcrypt, preventing an attacker
    from enumerating valid usernames by measuring response latency.
    """
    bcrypt.checkpw(plain.encode("utf-8"), _DUMMY_HASH.encode("utf-8"))
