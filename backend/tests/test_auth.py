from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, db


def _session():
    engine = create_engine("sqlite:///:memory:")
    db.Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_password_hash_and_verify():
    h = auth.hash_password("correct-horse-battery")
    assert h != "correct-horse-battery"
    assert auth.verify_password(h, "correct-horse-battery")
    assert not auth.verify_password(h, "wrong")


def test_short_password_rejected():
    try:
        auth.hash_password("short")
    except ValueError:
        pass
    else:
        raise AssertionError("短口令应被拒绝")


def test_create_and_authenticate_user():
    s = _session()
    u = auth.create_user(s, "alice", "password123", "operator")
    assert u.role == "operator"
    assert auth.authenticate(s, "alice", "password123").id == u.id
    assert auth.authenticate(s, "alice", "bad-password") is None
    assert auth.authenticate(s, "nobody", "password123") is None


def test_duplicate_user_rejected():
    s = _session()
    auth.create_user(s, "bob", "password123")
    try:
        auth.create_user(s, "bob", "password123")
    except ValueError:
        pass
    else:
        raise AssertionError("重复用户应被拒绝")


def test_role_hierarchy():
    s = _session()
    v = auth.create_user(s, "v", "password123", "viewer")
    o = auth.create_user(s, "o", "password123", "operator")
    a = auth.create_user(s, "a", "password123", "admin")
    assert auth.has_role(v, "viewer") and not auth.has_role(v, "operator")
    assert auth.has_role(o, "operator") and not auth.has_role(o, "admin")
    assert auth.has_role(a, "admin")
